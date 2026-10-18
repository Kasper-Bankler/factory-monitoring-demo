"""Build a reproducible, fictional factory demo from local UCI residential data.

Run from any directory: python /path/to/project/scripts/generate_data.py
Only pandas and NumPy are required beyond the Python standard library.
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SEED = 42
START = pd.Timestamp("2016-01-12T00:00:00")
END = pd.Timestamp("2016-01-25T23:50:00")
OUTAGE_START = pd.Timestamp("2016-01-19T10:00:00")
OUTAGE_END = OUTAGE_START + pd.Timedelta(hours=3)
DRIFT_START = pd.Timestamp("2016-01-23T00:00:00")
ISO_FORMAT = "%Y-%m-%dT%H:%M:%S"
ROOM_SPECS = (
    ("R101", "Preparation", "T1", "RH_1"),
    ("R102", "Washing", "T3", "RH_3"),
    ("R103", "Inspection", "T4", "RH_4"),
    ("R104", "Utilities", "T5", "RH_5"),
    ("R105", "Equipment", "T7", "RH_7"),
)
UNITS = {"Temperature": "C", "Humidity": "%RH"}
BOUNDS = {"Temperature": (-10.0, 60.0), "Humidity": (0.0, 100.0)}
SENSOR_KEY = ["room_id", "measurement_type", "timestamp"]
SCHEMAS = {
    "rooms": ["room_id", "room_name", "map_key"],
    "workers": ["worker_id", "initials"],
    "shifts": ["shift_id", "worker_id", "room_id", "shift_type", "start_at", "end_at"],
    "expected_checks": ["check_id", "shift_id", "check_slot", "measurement_type", "scheduled_at"],
    "manual_readings": ["manual_id", "check_id", "worker_id", "room_id", "measurement_type", "recorded_at", "reading_value", "unit"],
    "sensor_expected": SENSOR_KEY,
    "sensor_readings": ["room_id", "sensor_id", "timestamp", "measurement_type", "value", "unit"],
    "injected_issues": ["issue_type", "record_key", "description"],
}
ISSUE_COUNTS = {
    "manual_missing": 67,
    "manual_late": 28,
    "manual_large_deviation": 22,
    "manual_duplicate": 11,
    "sensor_missing": 202,
    "sensor_outage": 36,
    "sensor_spike": 10,
    "sensor_temperature_drift": 432,
}


def generate_rooms() -> pd.DataFrame:
    return pd.DataFrame(
        [(room_id, name, room_id) for room_id, name, _, _ in ROOM_SPECS],
        columns=SCHEMAS["rooms"],
    )


def generate_workers() -> pd.DataFrame:
    initials = ["AB", "CD", "EF", "GH", "IJ", "KL", "MN", "OP", "QR", "ST", "UV", "WX"]
    return pd.DataFrame(
        [(f"W{i:03d}", name) for i, name in enumerate(initials, start=1)],
        columns=SCHEMAS["workers"],
    )


def generate_shifts(rooms: pd.DataFrame, workers: pd.DataFrame) -> pd.DataFrame:
    """Rotate a 10-position daily roster through 12 workers, leaving two off."""
    rows = []
    for day_number, day in enumerate(pd.date_range(START.normalize(), END.normalize(), freq="D")):
        for shift_number, (shift_type, hour) in enumerate((("Morning", 6), ("Evening", 14))):
            for room_number, room_id in enumerate(rooms["room_id"]):
                position = shift_number * len(rooms) + room_number
                worker_id = workers.iloc[(position + day_number) % len(workers)]["worker_id"]
                start = day + pd.Timedelta(hours=hour)
                rows.append((f"SH{len(rows) + 1:04d}", worker_id, room_id, shift_type,
                             start, start + pd.Timedelta(hours=8)))
    return pd.DataFrame(rows, columns=SCHEMAS["shifts"])


def generate_expected_checks(shifts: pd.DataFrame) -> pd.DataFrame:
    """Create the full obligation table before simulating any manual readings."""
    rows = []
    for shift in shifts.itertuples(index=False):
        for check_slot, offset in (("Early", 2), ("Late", 6)):
            for measurement_type in UNITS:
                rows.append((f"CHK{len(rows) + 1:04d}", shift.shift_id, check_slot,
                             measurement_type, shift.start_at + pd.Timedelta(hours=offset)))
    return pd.DataFrame(rows, columns=SCHEMAS["expected_checks"])


def generate_sensor_data(raw_path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validate the exact source grid and unpivot the ten selected channels.

    Fail on incomplete raw data: the fallback for removed observations requires
    a real source observation. Do not interpolate or invent a missing baseline.
    """
    source_columns = [column for spec in ROOM_SPECS for column in spec[2:]]
    raw = pd.read_csv(raw_path, usecols=["date", *source_columns])
    raw["date"] = pd.to_datetime(raw["date"], format="%Y-%m-%d %H:%M:%S", errors="raise")
    selected = raw.loc[raw["date"].between(START, END)].sort_values("date").copy()
    grid = pd.date_range(START, END, freq="10min")
    if not pd.DatetimeIndex(selected["date"]).equals(grid):
        raise ValueError("Raw data must contain exactly one row per 10-minute slot in the requested period.")
    for column in source_columns:
        selected[column] = pd.to_numeric(selected[column], errors="raise")
        if not np.isfinite(selected[column]).all():
            raise ValueError(f"Raw channel {column} contains missing or non-finite values.")
        bounds = BOUNDS["Humidity" if column.startswith("RH_") else "Temperature"]
        if not selected[column].between(*bounds).all():
            raise ValueError(f"Raw channel {column} exceeds the documented demo bounds {bounds}.")

    mapping = pd.DataFrame([
        (column, room_id, measurement_type, f"S_{room_id}_{suffix}", UNITS[measurement_type])
        for room_id, _, temperature, humidity in ROOM_SPECS
        for column, measurement_type, suffix in ((temperature, "Temperature", "T"), (humidity, "Humidity", "RH"))
    ], columns=["source_column", "room_id", "measurement_type", "sensor_id", "unit"])
    readings = selected.melt(id_vars="date", var_name="source_column", value_name="value")
    readings = readings.merge(mapping, on="source_column", validate="many_to_one")
    readings = readings.rename(columns={"date": "timestamp"})[SCHEMAS["sensor_readings"]]
    readings = readings.sort_values(SENSOR_KEY).reset_index(drop=True)
    # Build expectations independently so removed readings can never erase slots.
    expected = pd.MultiIndex.from_product(
        [[spec[0] for spec in ROOM_SPECS], sorted(UNITS), grid], names=SENSOR_KEY
    ).to_frame(index=False)
    return expected, readings


def sensor_record_key(room_id: str, measurement_type: str, timestamp: pd.Timestamp) -> str:
    return f"{room_id}|{measurement_type}|{timestamp.strftime(ISO_FORMAT)}"


def inject_anomalies(source: pd.DataFrame, rng: np.random.Generator) -> tuple[pd.DataFrame, list[dict]]:
    """Return a modified copy; reserve outage, spike and drift slots separately."""
    readings = source.copy(deep=True)
    issues = []

    def log(index: int, issue_type: str, description: str) -> None:
        row = source.loc[index]
        issues.append({"issue_type": issue_type,
                       "record_key": sensor_record_key(row.room_id, row.measurement_type, row.timestamp),
                       "description": description})

    outage = source.index[
        source["room_id"].eq("R103") & source["timestamp"].ge(OUTAGE_START)
        & source["timestamp"].lt(OUTAGE_END)
    ]
    drift = source.index[
        source["room_id"].eq("R104") & source["measurement_type"].eq("Temperature")
        & source["timestamp"].ge(DRIFT_START)
    ]
    spikes = []
    for room_number, (room_id, _, _, _) in enumerate(ROOM_SPECS):
        for type_number, measurement_type in enumerate(UNITS):
            timestamp = START + pd.Timedelta(days=2 + room_number, hours=11, minutes=20 * type_number)
            index = source.index[source["room_id"].eq(room_id)
                                 & source["measurement_type"].eq(measurement_type)
                                 & source["timestamp"].eq(timestamp)][0]
            spikes.append(index)
            original = source.at[index, "value"]
            if measurement_type == "Temperature":
                offset = 8.0 if room_number % 2 == 0 else -8.0
            else:
                offset = 18.0 if original <= 80 else -18.0
            readings.at[index, "value"] = original + offset
            log(index, "sensor_spike", f"Single 10-minute slot; added {offset:+.6f} to source {original:.6f}.")

    # Positive bias ramps from near zero to +3 C. Baseline temperatures may vary.
    for index, offset in zip(drift, np.linspace(3.0 / len(drift), 3.0, len(drift))):
        readings.at[index, "value"] += offset
        log(index, "sensor_temperature_drift", f"R104 temperature bias {offset:+.6f} C; linear ramp over the final 432 slots.")

    reserved = set(outage) | set(drift) | set(spikes)
    candidates = np.array([index for index in source.index if index not in reserved])
    missing = np.sort(rng.choice(candidates, size=round(0.01 * len(source)), replace=False))
    for index in missing:
        log(index, "sensor_missing", "Observation removed by the 1% random missingness selection.")
    for index in outage:
        log(index, "sensor_outage", "R103 outage on both channels, 2016-01-19T10:00:00 <= timestamp < 2016-01-19T13:00:00.")
    readings = readings.drop(index=list(missing) + list(outage)).reset_index(drop=True)
    return readings, issues


def generate_manual_readings(
    expected_checks: pd.DataFrame,
    shifts: pd.DataFrame,
    sensor_readings: pd.DataFrame,
    original_sensor: pd.DataFrame,
    rng: np.random.Generator,
) -> tuple[pd.DataFrame, list[dict]]:
    """Simulate scheduled observations, with mutually exclusive issue groups."""
    order = rng.permutation(expected_checks["check_id"].to_numpy())
    groups = {}
    cursor = 0
    for issue_type, rate in (("manual_missing", 0.12), ("manual_late", 0.05),
                             ("manual_large_deviation", 0.04), ("manual_duplicate", 0.02)):
        count = round(rate * len(expected_checks))
        groups[issue_type] = set(order[cursor:cursor + count])
        cursor += count
    available = sensor_readings.set_index(SENSOR_KEY)["value"]
    original = original_sensor.set_index(SENSOR_KEY)["value"]
    schedule = expected_checks.merge(shifts, on="shift_id", validate="many_to_one")
    rows, issues = [], []
    for check in schedule.itertuples(index=False):
        check_id = check.check_id
        if check_id in groups["manual_missing"]:
            issues.append({"issue_type": "manual_missing", "record_key": check_id,
                           "description": "Expected check retained; no manual record generated."})
            continue
        key = (check.room_id, check.measurement_type, check.scheduled_at)
        baseline = available.at[key] if key in available.index else original.at[key]
        copies = 2 if check_id in groups["manual_duplicate"] else 1
        for copy_number in range(copies):
            manual_id = f"MAN{len(rows) + 1:04d}"
            late = check_id in groups["manual_late"]
            delay = int(rng.integers(45, 61) if late else rng.integers(-5, 6))
            recorded_at = check.scheduled_at + pd.Timedelta(minutes=delay)
            sd = 0.25 if check.measurement_type == "Temperature" else 1.0
            value = float(baseline + rng.normal(0.0, sd))
            if check_id in groups["manual_large_deviation"]:
                magnitude = rng.uniform(2.8, 3.2) if check.measurement_type == "Temperature" else rng.uniform(9.0, 11.0)
                offset = float(rng.choice([-1, 1]) * magnitude)
                value += offset
                issues.append({"issue_type": "manual_large_deviation", "record_key": manual_id,
                               "description": f"Check {check_id}; added {offset:+.6f} {UNITS[check.measurement_type]} on top of ordinary measurement noise."})
            value = float(np.clip(value, *BOUNDS[check.measurement_type]))
            rows.append((manual_id, check_id, check.worker_id, check.room_id, check.measurement_type,
                         recorded_at, value, UNITS[check.measurement_type]))
            if late:
                issues.append({"issue_type": "manual_late", "record_key": manual_id,
                               "description": f"Check {check_id}; recorded {delay} minutes after scheduled time."})
            if copy_number:
                issues.append({"issue_type": "manual_duplicate", "record_key": manual_id,
                               "description": f"Additional observation for check {check_id}; two manual records share this check_id."})
    return pd.DataFrame(rows, columns=SCHEMAS["manual_readings"]), issues


def generate_bundle(raw_path: Path) -> dict[str, pd.DataFrame]:
    """Each call starts fresh RNG streams, independent of global random state."""
    sensor_seed, manual_seed = np.random.SeedSequence(SEED).spawn(2)
    rooms = generate_rooms()
    workers = generate_workers()
    shifts = generate_shifts(rooms, workers)
    checks = generate_expected_checks(shifts)
    sensor_expected, original = generate_sensor_data(raw_path)
    sensor, sensor_issues = inject_anomalies(original, np.random.default_rng(sensor_seed))
    manual, manual_issues = generate_manual_readings(checks, shifts, sensor, original, np.random.default_rng(manual_seed))
    issues = pd.DataFrame(sensor_issues + manual_issues, columns=SCHEMAS["injected_issues"])
    issues = issues.sort_values(["issue_type", "record_key"]).reset_index(drop=True)
    return {"rooms": rooms, "workers": workers, "shifts": shifts, "expected_checks": checks,
            "manual_readings": manual, "sensor_expected": sensor_expected,
            "sensor_readings": sensor, "injected_issues": issues}


def validate_outputs(tables: dict[str, pd.DataFrame], output_dir: Path | None = None) -> None:
    """Assert relational integrity, time coverage and deliberate issue semantics."""
    for name, columns in SCHEMAS.items():
        frame = tables[name]
        assert list(frame.columns) == columns, f"Unexpected schema: {name}"
        assert not frame.empty and not frame.isna().any().any(), f"Empty or null data: {name}"
        if output_dir is not None:
            path = output_dir / f"{name}.csv"
            assert path.is_file() and path.stat().st_size > 0, f"Missing/empty CSV: {path}"
            assert len(pd.read_csv(path)) == len(frame), f"CSV row count mismatch: {name}"
    rooms, workers, shifts = (tables[name] for name in ("rooms", "workers", "shifts"))
    checks, manual = tables["expected_checks"], tables["manual_readings"]
    expected, sensor, issues = (tables[name] for name in ("sensor_expected", "sensor_readings", "injected_issues"))
    for name, count in {"rooms": 5, "workers": 12, "shifts": 140, "expected_checks": 560,
                        "manual_readings": 504, "sensor_expected": 20160, "sensor_readings": 19922}.items():
        assert len(tables[name]) == count, f"Wrong row count: {name}"
    assert rooms["room_id"].is_unique and rooms["map_key"].equals(rooms["room_id"])
    assert workers["worker_id"].is_unique and workers["initials"].is_unique
    assert set(workers["worker_id"]) == {f"W{i:03d}" for i in range(1, 13)}
    assert shifts["shift_id"].is_unique and checks["check_id"].is_unique
    assert manual["manual_id"].is_unique
    assert set(shifts["worker_id"]) <= set(workers["worker_id"])
    assert set(shifts["room_id"]) <= set(rooms["room_id"])
    assert set(checks["shift_id"]) == set(shifts["shift_id"])
    assert checks.groupby("shift_id").size().eq(4).all()
    assert not checks.duplicated(["shift_id", "check_slot", "measurement_type"]).any()
    assert set(checks["check_slot"]) == {"Early", "Late"}
    assert set(checks["measurement_type"]) == set(UNITS)
    assert (shifts["end_at"] - shifts["start_at"]).eq(pd.Timedelta(hours=8)).all()
    assert shifts["start_at"].dt.hour.eq(shifts["shift_type"].map({"Morning": 6, "Evening": 14})).all()
    daily = shifts.assign(day=shifts["start_at"].dt.normalize())
    assert daily.groupby("day").size().eq(10).all()
    assert daily.groupby("day")["worker_id"].nunique().eq(10).all()
    assert daily.groupby(["day", "room_id", "shift_type"]).size().eq(1).all()
    for _, worker_shifts in shifts.groupby("worker_id"):
        ordered = worker_shifts.sort_values("start_at")
        previous_end = ordered["end_at"].cummax().shift()
        assert (previous_end.isna() | ordered["start_at"].ge(previous_end)).all(), "Worker overlap"

    schedule = checks.merge(shifts, on="shift_id", validate="many_to_one")
    assert schedule["scheduled_at"].ge(schedule["start_at"]).all()
    assert schedule["scheduled_at"].lt(schedule["end_at"]).all()
    assert (schedule["scheduled_at"] - schedule["start_at"]).eq(
        pd.to_timedelta(schedule["check_slot"].map({"Early": 2, "Late": 6}), unit="h")).all()
    assert set(manual["check_id"]) <= set(checks["check_id"])
    observed = manual.merge(schedule, on="check_id", suffixes=("", "_expected"), validate="many_to_one")
    for column in ("worker_id", "room_id", "measurement_type"):
        assert observed[column].equals(observed[f"{column}_expected"]), f"Manual assignment mismatch: {column}"
    assert observed["recorded_at"].ge(observed["start_at"]).all()
    assert observed["recorded_at"].lt(observed["end_at"]).all()

    assert not expected.duplicated(SENSOR_KEY).any()
    assert not sensor.duplicated(SENSOR_KEY).any()
    expected_keys = pd.MultiIndex.from_frame(expected[SENSOR_KEY])
    sensor_keys = pd.MultiIndex.from_frame(sensor[SENSOR_KEY])
    grid = pd.MultiIndex.from_product([rooms["room_id"], sorted(UNITS), pd.date_range(START, END, freq="10min")], names=SENSOR_KEY)
    assert expected_keys.equals(grid), "Sensor expected grid is incomplete or unordered"
    assert sensor_keys.isin(expected_keys).all()
    assert sensor.groupby(["room_id", "measurement_type"])["sensor_id"].nunique().eq(1).all()
    assert sensor["sensor_id"].nunique() == 10
    for frame, value_column in ((manual, "reading_value"), (sensor, "value")):
        assert set(frame["measurement_type"]) == set(UNITS)
        assert frame["unit"].equals(frame["measurement_type"].map(UNITS))
        assert np.isfinite(frame[value_column]).all()
        for measurement_type, bounds in BOUNDS.items():
            assert frame.loc[frame["measurement_type"].eq(measurement_type), value_column].between(*bounds).all()
    for frame in tables.values():
        for column in frame.select_dtypes(include=["datetime"]):
            assert frame[column].dt.tz is None, "All timestamps must be naive local time"

    assert issues.groupby("issue_type").size().to_dict() == ISSUE_COUNTS
    assert not issues.duplicated(["issue_type", "record_key"]).any()
    issue_keys = {kind: set(group["record_key"]) for kind, group in issues.groupby("issue_type")}
    missing_checks = set(checks["check_id"]) - set(manual["check_id"])
    assert missing_checks == issue_keys["manual_missing"], "Missing checks must have no manual rows"
    late_mask = observed["manual_id"].isin(issue_keys["manual_late"])
    delay = (observed["recorded_at"] - observed["scheduled_at"]).dt.total_seconds() / 60
    assert delay[late_mask].between(45, 60).all()
    assert delay[~late_mask].between(-5, 5).all()
    manual_index = manual.set_index("manual_id")
    affected_checks = set(missing_checks)
    for kind in ("manual_late", "manual_large_deviation", "manual_duplicate"):
        assert issue_keys[kind] <= set(manual_index.index)
        group_checks = set(manual_index.loc[sorted(issue_keys[kind]), "check_id"])
        assert not affected_checks & group_checks, "Manual issue selections must be disjoint"
        affected_checks.update(group_checks)
    duplicates = manual.groupby("check_id").size()
    assert duplicates.isin([1, 2]).all()
    assert set(duplicates[duplicates.eq(2)].index) == set(manual_index.loc[sorted(issue_keys["manual_duplicate"]), "check_id"])
    missing_sensor = {sensor_record_key(*key) for key in expected_keys.difference(sensor_keys)}
    assert missing_sensor == issue_keys["sensor_missing"] | issue_keys["sensor_outage"]
    outage_keys = {sensor_record_key("R103", kind, timestamp) for kind in UNITS
                   for timestamp in pd.date_range(OUTAGE_START, OUTAGE_END, freq="10min", inclusive="left")}
    assert issue_keys["sensor_outage"] == outage_keys
    present_keys = {sensor_record_key(*key) for key in sensor_keys}
    assert issue_keys["sensor_spike"] | issue_keys["sensor_temperature_drift"] <= present_keys
    seen_sensor_issues = set()
    for kind in ("sensor_missing", "sensor_outage", "sensor_spike", "sensor_temperature_drift"):
        assert not seen_sensor_issues & issue_keys[kind], "Sensor issue selections must be disjoint"
        seen_sensor_issues.update(issue_keys[kind])


def render_readme(tables: dict[str, pd.DataFrame]) -> str:
    """Use a versioned documentation template, with deterministic row counts."""
    template = (PROJECT_ROOT / "documentation" / "generated_readme.md").read_text(encoding="utf-8")
    counts = "\n".join(f"| {name}.csv | {len(tables[name]):,} |" for name in SCHEMAS)
    return template.replace("{{ROW_COUNTS}}", counts)


def serialize_outputs(tables: dict[str, pd.DataFrame]) -> dict[str, bytes]:
    """Fix encoding, line endings, date and numeric formatting for stable files."""
    artifacts = {
        f"{name}.csv": tables[name].to_csv(index=False, date_format=ISO_FORMAT,
                                         float_format="%.6f", lineterminator="\n").encode("utf-8")
        for name in SCHEMAS
    }
    artifacts["README.md"] = render_readme(tables).encode("utf-8")
    return artifacts


def project_path(argument: str) -> Path:
    path = Path(argument).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-path", default="data/raw/energydata_complete.csv", help="Source CSV; relative paths resolve against the project root.")
    parser.add_argument("--output-dir", default="data/generated", help="Destination; relative paths resolve against the project root.")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run without -O: this generator requires its validation assertions.")
    raw_path = project_path(args.raw_path).resolve()
    output_dir = project_path(args.output_dir).resolve()
    if not raw_path.is_file():
        parser.error(f"Source CSV not found: {raw_path}. Provide the local UCI dataset; no download is performed.")
    # Guard both the standard raw directory and a custom input's directory.
    raw_dir = (PROJECT_ROOT / "data" / "raw").resolve()
    if output_dir == raw_path.parent or output_dir == raw_dir or raw_dir in output_dir.parents:
        parser.error("Choose an output directory outside data/raw and the source CSV directory.")
    source_hash = hashlib.sha256(raw_path.read_bytes()).hexdigest()
    try:
        tables = generate_bundle(raw_path)
        validate_outputs(tables)
        artifacts = serialize_outputs(tables)
        # A fresh end-to-end build catches accidental use of uncontrolled RNGs.
        repeated = generate_bundle(raw_path)
        validate_outputs(repeated)
        assert artifacts == serialize_outputs(repeated), "Seed 42 did not reproduce identical output bytes"
        output_dir.mkdir(parents=True, exist_ok=True)
        for filename, content in artifacts.items():
            (output_dir / filename).write_bytes(content)
        validate_outputs(tables, output_dir)
        assert all((output_dir / name).read_bytes() == content for name, content in artifacts.items())
        assert source_hash == hashlib.sha256(raw_path.read_bytes()).hexdigest(), "Raw source changed"
    except (OSError, ValueError, AssertionError) as error:
        parser.exit(1, f"Generation failed: {error}\n")
    print(f"Validation passed. Seed: {SEED}. Output: {output_dir}")
    for name in SCHEMAS:
        print(f"  {name}.csv: {len(tables[name]):,} rows")
    print("  Manual checks: 493 observed, 67 missing; 11 extra duplicate records.")
    print("  Sensor slots: 20,160 expected; 202 random removals + 36 outage removals.")
    print("  All schema, key, assignment, timing, issue and physical-bound checks passed.")
    print("  Reproducibility: two fresh builds produced identical bytes for all 9 files.")
    print(f"  Raw source unchanged (SHA-256): {source_hash}")


if __name__ == "__main__":
    main()
