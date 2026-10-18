# Factory Environmental Monitoring Demo

A fictional Power BI portfolio dataset built from the **residential** UCI
Appliances Energy Prediction dataset. The industrial room labels, workers,
shifts, manual observations and injected faults are synthetic; the source is
not factory data.

Source: Luis M. Candanedo (2017), UCI Machine Learning Repository,
[Appliances Energy Prediction](https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction),
[DOI: 10.24432/C5VC8G](https://doi.org/10.24432/C5VC8G).
Place the existing downloaded CSV at `data/raw/energydata_complete.csv`.
The generator reads it locally and never modifies it or accesses an API.

From this directory, using Python 3.12 and PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/generate_data.py
```

The script creates eight CSVs and a detailed README in `data/generated/`.
It uses seed 42, validates all relationships and anomaly counts, verifies
two complete builds produce identical bytes, and checks that the raw file
remains unchanged. Relative CLI paths resolve against this project root.

Run the regression tests with the local source CSV in place:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The period is January 12–25, 2016, with original naive local timestamps.
Expected results: 5 rooms, 12 workers, 140 shifts, 560 expected checks,
504 manual readings, 20,160 expected sensor observations, 19,922 sensor
readings, and 808 test-only injected issue records.

See [the generated data dictionary](data/generated/README.md) for every column,
unit, assumption, anomaly, relationship and limitation. Its versioned source
is [documentation/generated_readme.md](documentation/generated_readme.md).
Keep `injected_issues.csv` out of the final Power BI report: it is only a
validation ledger. Missing observations never remove expected obligations.

Power BI requires a single relationship key, while the requested sensor CSVs
have a composite key. If linking them directly, derive the same composite key
from room_id, measurement_type and timestamp in Power Query; the CSV schemas
remain as requested.
