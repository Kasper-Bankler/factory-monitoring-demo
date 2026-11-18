# Factory Environmental Monitoring Demo

This Power BI portfolio project combines sensor observations, shift assignments, and manual readings into one view of a fictional factory. It answers three questions: which checks were missed, where do manual and sensor readings disagree, and which rooms need review?

Open [FactoryMonitoring.pbix](reports/FactoryMonitoring.pbix) in Power BI Desktop on Windows. The report includes a master overview, a manual check review page, an [interactive factory floor map](maps/factory_floor.topojson) with room tooltips, and an AI insights page.

## Data provenance

The temperature and humidity baselines come from indoor sensors in a residential house. The demo uses five sensor locations from January 12–25, 2016, at ten minute intervals. The factory, room labels, workers, shifts, manual readings, and injected faults are fictional. The generator preserves the original timestamps and raw CSV, then relabels the selected locations and adds controlled faults to the derived data.

Source: Luis Candanedo (2017), [Appliances Energy Prediction](https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction), UCI Machine Learning Repository. [DOI 10.24432/C5VC8G](https://doi.org/10.24432/C5VC8G). UCI distributes the dataset under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Business rules

- Each worker shift requires **four manual checks**: temperature and relative humidity at two and six hours after the shift starts. A required check with no matching manual reading is flagged as missing. Multiple readings for one check are flagged as duplicates and count as one recorded check.
- A check is late when its recorded time is **more than 30 minutes** after the scheduled check time.
- A check with one correctly matched manual reading is compared with the sensor reading for the same room, measurement type, and scheduled timestamp. Absolute differences **above 1.5 °C** or **above 6 relative humidity percentage points** are flagged. A missing sensor baseline leaves the comparison unavailable.
- Sensor completeness is the share of expected slots with a reading. The room priority score weights the manual missing rate (50%), the deviation rate among recorded checks (30%), and the sensor gap rate (20%).

## Architecture

```text
Python data generator → CSV files → Power Query → semantic model → DAX → Power BI report
                                       └→ optional OpenAI request → FactInsights → report
```

[The generator](scripts/generate_data.py) uses seed 42. Power Query preserves one row per required check in `FactChecks` and one row per expected sensor slot in `FactSensorSlots`. The semantic model uses shared room, date, and measurement dimensions. DAX measures drive the KPIs, room rankings, and map colors.

For the optional AI batch, [FactInsights](reports/FactInsights.pq) calls a [local Python script](scripts/powerbi_ai_insights.py) during Power Query refresh. It sends the latest day's room aggregates to the OpenAI API in one request and caches the result for identical inputs. The overview displays short headlines. The AI insights page shows the full summary, evidence, and a question for human review. [AI setup details](documentation/powerbi_ai_insights.md)

### Manual check workflow

- **AS-IS (illustrative):** Review the shift schedule, find the manual record and the corresponding sensor reading, then decide whether to investigate.
- **TO-BE (demo):** Generate the expected checks from shifts, match manual records and sensor readings, flag exceptions, and present the evidence for human review.

## Validation

The generated dataset contains **560 expected checks** across **140 shifts** and **20,160 expected sensor slots**. A Python check rebuilt the matching rules from the CSVs and compared the flagged record IDs with the [injection ledger](data/generated/injected_issues.csv). The ledger serves as test evidence and is excluded from the report model.

| Injected issue | Verified result |
|---|---|
| 67 missing manual checks | All 67 matched the missing check flags. |
| 28 late manual readings | All 28 exceeded the 30 minute tolerance. |
| 11 duplicate manual readings | All 11 affected checks were detected without inflating the 560 expected checks. |
| 22 large manual deviations | All 22 exceeded the applicable temperature or humidity tolerance. |
| 202 isolated sensor omissions and a three hour R103 outage | All 238 gaps matched the expected grid, leaving **98.82% sensor completeness**. The outage affected both channels. |
| 10 isolated sensor spikes and gradual R104 temperature drift | Python regression tests verified the spike offsets and the increasing bias over 432 slots. The report's sensor completeness rule covers missing readings. |

## Run locally

The [raw CSV](data/raw/energydata_complete.csv) and [generated files](data/generated/README.md) are included. Use Python 3.12 and PowerShell from the repository root to regenerate and test the data:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/generate_data.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The `.pbix` includes saved report data. To refresh after cloning, update the CSV paths under **Transform data → Data source settings** or in the source queries. For a live AI refresh, update `ScriptPath` in the `FactInsights` query to your local checkout, configure Python in Power BI Desktop, and set `OPENAI_API_KEY` in your environment. The reporting data generator runs offline.

## Limitations and future work

This portfolio demo has no connection to production systems and has not been GMP validated. The tolerances and priority score are demonstration heuristics. The report makes no automated quality decisions, and AI suggestions require human review.

Future work includes moving ingestion to SQL or Amazon Redshift, adding incremental loads and source freshness metrics, defining approved anomaly rules, orchestrating refresh and retries, and documenting exception handling, data ownership, and governance.
