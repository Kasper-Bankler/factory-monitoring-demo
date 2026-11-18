"""Build the FactInsights table from the columns passed in by Power Query."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pandas as pd


CACHE_PATH = Path(__file__).resolve().parents[1] / "data/generated/.ai_insights_cache.json"
MODEL = "gpt-5.4-mini"
INSTRUCTIONS = """
Summarize a fictional factory monitoring demo for a human reviewer. Return one
insight for every supplied room and date, ordered by strength of the evidence.
Use only the supplied facts and numbers. Null means unavailable, never zero.
Use percentage points for humidity changes. A missing check means it was not
recorded, with no implication about what a worker did. Never infer a cause,
invent a threshold, judge safety or compliance, declare a reading invalid, or
suggest changing data. Give a concise summary, one or two specific pieces of
numerical evidence, and a concrete question for a human to investigate. If the
data shows no clear issue, say so. Use high, medium, or low as relative demo
review priorities. Set requires_human_review to true for every room.
Write a headline of at most 7 words, on one line.
State the most important observed finding. Omit the room ID and date.
Example headlines: "2 checks not recorded" and "1 manual check deviation".
Keep summary, evidence, and recommended_review as separate fields.
""".strip()

FIELDS = {
    "room_id": {"type": "string"},
    "date": {"type": "string"},
    "priority": {"type": "string", "enum": ["high", "medium", "low"]},
    "summary": {"type": "string"},
    "evidence": {"type": "array", "items": {"type": "string"}},
    "recommended_review": {"type": "string"},
    "headline": {"type": "string"},
    "requires_human_review": {"type": "boolean", "enum": [True]},
}


def collect_metrics(dataset):
    """Summarize the latest date, using the previous calendar day for trends."""
    latest_date = dataset["date"].max()
    if pd.isna(latest_date):
        raise ValueError("The Power Query input has no dated rows.")
    previous_date = (pd.Timestamp(latest_date) - pd.Timedelta(days=1)).date().isoformat()
    latest = dataset.loc[dataset["date"].eq(latest_date)]
    previous_sensors = dataset.loc[
        dataset["date"].eq(previous_date) & dataset["source"].eq("sensor")
    ]
    rows = []
    for room_id, room in latest.groupby("room_id", sort=True):
        checks = room.loc[room["source"].eq("check")]
        sensors = room.loc[room["source"].eq("sensor")]
        previous_room = previous_sensors.loc[previous_sensors["room_id"].eq(room_id)]
        row = {
            "room_id": room_id,
            "date": latest_date,
            "expected_checks": len(checks),
            "missing_checks": int(checks["is_missing"].sum()),
            "deviation_checks": int(checks["is_deviation"].sum()),
            "sensor_missing_rate_pct": (
                round(100 * float(sensors["sensor_value"].isna().mean()), 2)
                if len(sensors) else None
            ),
        }
        for kind, unit in (("Temperature", "c"), ("Humidity", "rh_pct")):
            current = sensors.loc[sensors["measurement_type"].eq(kind), "sensor_value"].mean()
            previous = previous_room.loc[
                previous_room["measurement_type"].eq(kind), "sensor_value"
            ].mean()
            row[f"avg_{kind.lower()}_{unit}"] = None if pd.isna(current) else round(float(current), 2)
            change_unit = "c" if kind == "Temperature" else "pp"
            row[f"{kind.lower()}_change_vs_previous_day_{change_unit}"] = (
                round(float(current - previous), 2)
                if pd.notna(current) and pd.notna(previous) else None
            )
        rows.append(row)
    if not rows:
        raise ValueError("No rooms were found on the latest date.")
    return rows


def make_payload(metrics):
    return {
        "model": MODEL,
        "instructions": INSTRUCTIONS,
        "input": json.dumps(metrics, allow_nan=False),
        "store": False,
        "max_output_tokens": 2400,
        "text": {"format": {
            "type": "json_schema",
            "name": "room_insights",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {"insights": {
                    "type": "array",
                    "items": {
                        "type": "object", "properties": FIELDS,
                        "required": list(FIELDS), "additionalProperties": False,
                    },
                }},
                "required": ["insights"],
                "additionalProperties": False,
            },
        }},
    }


def request_insights(body, api_key):
    request = Request(
        "https://api.openai.com/v1/responses",
        data=body,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=90) as response:
            result = json.load(response)
    except HTTPError as error:
        if error.code == 401:
            message = "Check the OpenAI API key used by Power BI Desktop."
        elif error.code == 429:
            message = "Check your OpenAI API billing, quota, and rate limits."
        else:
            message = "Check API availability and model access for your OpenAI project."
        raise RuntimeError(f"OpenAI returned HTTP {error.code}. {message}") from None
    except (URLError, TimeoutError):
        raise RuntimeError("Power BI's Python process could not reach the OpenAI API.") from None
    if result.get("status") != "completed":
        raise RuntimeError(f"OpenAI did not complete the summary (status: {result.get('status')}).")
    text = "".join(
        part["text"] for item in result.get("output", []) if item["type"] == "message"
        for part in item.get("content", []) if part["type"] == "output_text"
    )
    if not text:
        raise RuntimeError("OpenAI returned no summary text.")
    return json.loads(text)["insights"]


def to_fact_table(insights, metrics):
    expected = {(row["room_id"], row["date"]) for row in metrics}
    actual = {(row["room_id"], row["date"]) for row in insights}
    if actual != expected or len(insights) != len(expected):
        raise ValueError("The API response must contain exactly one insight for each supplied room and date.")
    return pd.DataFrame([
        {**row, "evidence": " | ".join(row["evidence"]), "review_rank": rank}
        for rank, row in enumerate(insights, start=1)
    ], columns=[*FIELDS, "review_rank"])


def build_insights(dataset):
    """Return a Power BI import table. Reuse successful results for identical inputs."""
    metrics = collect_metrics(dataset)
    body = json.dumps(make_payload(metrics), sort_keys=True).encode("utf-8")
    fingerprint = hashlib.sha256(body).hexdigest()
    if CACHE_PATH.exists():
        cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        if cache["fingerprint"] == fingerprint:
            return to_fact_table(cache["insights"], metrics)

    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Set the OPENAI_API_KEY Windows user environment variable and restart Power BI Desktop.")
    insights = request_insights(body, api_key)
    table = to_fact_table(insights, metrics)
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=CACHE_PATH.parent, mode="w", encoding="utf-8", delete=False) as output:
        json.dump({"fingerprint": fingerprint, "insights": insights}, output)
    Path(output.name).replace(CACHE_PATH)
    return table
