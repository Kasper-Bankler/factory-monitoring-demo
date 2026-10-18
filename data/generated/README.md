# Factory Environmental Monitoring Demo — generated data

This is a **fictional industrial portfolio demo**. The environmental readings
come from a residential building, not a factory. Room names, workers, shifts,
manual observations and injected faults are synthetic. They must not be
presented as actual factory operations or worker performance.

## Source and attribution

Source: Luis M. Candanedo, UCI Machine Learning Repository,
[Appliances Energy Prediction](https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction),
2017, [dataset DOI: 10.24432/C5VC8G](https://doi.org/10.24432/C5VC8G).
The associated research is Candanedo, Feldheim and Deramaix (2017),
“Data driven prediction models of energy use of appliances in a low-energy house.”
Only the locally supplied `data/raw/energydata_complete.csv` is read.
The generator never downloads data, calls an API, or modifies the raw CSV.

The original T/RH channel pairs are relabeled as follows. These labels do not
describe the original building or establish suitability for industrial use.

| room_id | Fictional room_name | Temperature source | Humidity source |
|---|---|---|---|
| R101 | Preparation | T1 | RH_1 |
| R102 | Washing | T3 | RH_3 |
| R103 | Inspection | T4 | RH_4 |
| R104 | Utilities | T5 | RH_5 |
| R105 | Equipment | T7 | RH_7 |

## Time, units and serialization

The inclusive period is `2016-01-12T00:00:00` to `2016-01-25T23:50:00`:
14 days, 144 slots per day, 2,016 timestamps per channel. Original timestamps
are retained as naive local time. There is no UTC conversion, timezone suffix,
or inferred timezone. All output timestamps use ISO `YYYY-MM-DDTHH:MM:SS`.
Shift membership uses the half-open interval `[start_at, end_at)`.

`measurement_type` is exactly `Temperature` or `Humidity` throughout.
Temperature is in degrees Celsius, encoded as unit `C`; humidity is relative
humidity, encoded as `%RH`. Humidity offsets are percentage points, not a
percentage change in the baseline. CSVs are UTF-8, comma-separated, with headers,
LF line endings, no index, and numeric readings written to six decimal places.

## Data model and expected row counts

Rooms and workers are dimensions. Shifts connect each assignment to one room
and one worker. Expected checks preserve the full obligation even when no
manual observation exists. A check may have zero, one or two manual records.
Sensor expectations preserve the complete time grid independently of observed
sensor data. Never infer expected coverage from an observations table.

| File | Rows |
|---|---:|
| rooms.csv | 5 |
| workers.csv | 12 |
| shifts.csv | 140 |
| expected_checks.csv | 560 |
| manual_readings.csv | 504 |
| sensor_expected.csv | 20,160 |
| sensor_readings.csv | 19,922 |
| injected_issues.csv | 808 |

There are 140 shifts (14 days × 5 rooms × 2 shifts), 560 checks (4 per shift),
493 observed checks, 67 unobserved checks, and 504 manual rows (493 + 11 extra
duplicates). There are 20,160 sensor expectations (2,016 × 5 × 2) and 19,922
sensor readings after 202 random removals and 36 outage removals. The issue
ledger contains 808 rows, one per missing check, affected manual record, or
affected sensor slot; the 432 drift slots are logged individually.

## Column definitions

### rooms.csv

- `room_id`: unique fictional room identifier, R101–R105; primary key.
- `room_name`: fictional display name from the mapping above.
- `map_key`: exactly equal to `room_id`, for matching the room map.

### workers.csv

- `worker_id`: unique fictional worker identifier, W001–W012; primary key.
- `initials`: unique fictional two-letter display label, never an identity key.

### shifts.csv

- `shift_id`: unique stable sequential assignment ID, SH0001–SH0140; primary key.
- `worker_id`: foreign key to workers.
- `room_id`: foreign key to rooms.
- `shift_type`: `Morning` (06:00–14:00) or `Evening` (14:00–22:00).
- `start_at`: inclusive shift start in naive local time.
- `end_at`: exclusive shift end, exactly eight hours after the start.

### expected_checks.csv

- `check_id`: unique required-observation ID, CHK0001–CHK0560; primary key.
- `shift_id`: foreign key to the assigned shift (and hence worker and room).
- `check_slot`: `Early` (start + 2 hours) or `Late` (start + 6 hours).
- `measurement_type`: `Temperature` or `Humidity`.
- `scheduled_at`: exact required observation timestamp on the 10-minute grid.

There is exactly one check per `(shift_id, check_slot, measurement_type)`.
The `Late` slot means the second scheduled round; it does not mean a delayed
reading. Delays are measured using `recorded_at - scheduled_at`.

### manual_readings.csv

- `manual_id`: unique sequential manual-record identifier; primary key.
- `check_id`: foreign key to expected_checks; deliberately nonunique for duplicates.
- `worker_id`: assigned worker, matching the referenced check's shift.
- `room_id`: assigned room, matching the referenced check's shift.
- `measurement_type`: same type as the referenced expected check.
- `recorded_at`: simulated actual recording timestamp, within the assigned shift.
- `reading_value`: numeric manual observation including noise and any injected bias.
- `unit`: `C` or `%RH`, consistent with measurement_type.

### sensor_expected.csv

- `room_id`: foreign key to rooms.
- `measurement_type`: expected channel type.
- `timestamp`: expected 10-minute observation timestamp.

The three columns jointly form a unique composite key.

### sensor_readings.csv

- `room_id`: foreign key to rooms.
- `sensor_id`: stable device/channel ID, `S_R101_T` or `S_R101_RH` pattern;
  exactly one ID per room and measurement type.
- `timestamp`: original 10-minute observation timestamp.
- `measurement_type`: `Temperature` or `Humidity`.
- `value`: source channel value after any deliberate sensor perturbation.
- `unit`: `C` or `%RH`.

`(room_id, measurement_type, timestamp)` is unique and references sensor_expected.

### injected_issues.csv — test use only

- `issue_type`: one of the eight issue types listed below.
- `record_key`: check_id for missing manual checks; manual_id for late,
  deviating or extra duplicate records; `room_id|measurement_type|timestamp`
  for sensor issues, using the ISO timestamp format above.
- `description`: human-readable injection details, including offsets or delays.

This ledger is **only for testing**. Do not load it as a feature, lookup,
ground-truth label, or other source in the final Power BI report.

## Generation logic and synthetic assumptions

The script verifies that all 2,016 selected raw timestamps occur exactly once
and that all ten channels are finite, numeric and within broad physical demo
bounds. It fails clearly on missing raw baselines instead of interpolating.
Expected checks are generated before any manual observations. Source channels
are unpivoted using pandas melt, and the expected sensor grid is constructed
independently. Sensor faults are applied to a copy of the normalized source.

For each day, five morning room assignments are followed by five evening
assignments. Position p on day d uses worker `(p + d) mod 12`. Ten distinct
workers work each day and two are off. This rotates both room and shift
assignments. It is a demo roster, not a staffing optimization or labor-policy model.

Manual baselines are looked up at the **scheduled** timestamp, assigned room
and measurement type, never rounded from recorded_at. An available sensor
observation is used; if that observation was removed, the original unmodified
source observation at the same key is used. Consequently an available sensor
fault can also influence the manual baseline. This is not a fully independent
sensor-versus-human error model. There is no measurement at recorded_at implied
by timestamp jitter or a late record.

Independent normal measurement noise has SD 0.25 C or 1 humidity percentage
point. Ordinary timestamps have an integer-minute jitter uniformly sampled
from -5 to +5 inclusive. Duplicates have independent noise and jitter. All
manual values are clipped to broad demo bounds of [-10, 60] C or [0, 100] %RH;
these are plausibility guards, not industrial safety or compliance thresholds.

All manual issue rates use the **560 expected checks** as their denominator,
rounded to the nearest whole check. One seeded permutation partitions mutually
exclusive issue groups; no missing check is also late, deviating or duplicated.
Duplicated checks have exactly two manual rows. Manual records never extend
outside their assigned shift.

## Deliberate issue types

| issue_type | Count | Injection |
|---|---:|---|
| manual_missing | 67 | 11.96% of expected checks have no manual row. |
| manual_late | 28 | 5% of checks are recorded 45–60 minutes late, inclusive. |
| manual_large_deviation | 22 | 3.93% of checks receive a random sign and uniform magnitude of 2.8–3.2 C or 9–11 humidity percentage points, on top of ordinary noise. |
| manual_duplicate | 11 | 1.96% of checks receive a second manual record; only the extra record is logged. |
| sensor_missing | 202 | 1.002% of the full expected sensor grid is randomly removed. |
| sensor_outage | 36 | R103, both channels, 2016-01-19 10:00 inclusive to 13:00 exclusive: 18 timestamps × 2 types. |
| sensor_spike | 10 | One isolated slot per room/channel, January 14–18 at 11:00 for temperature and 11:20 for humidity; offsets ±8 C or +18 humidity points (−18 if the baseline exceeds 80). |
| sensor_temperature_drift | 432 | R104 temperature, January 23–25; positive bias increases linearly from 3/432 C to +3 C. |

Sensor issue selections are disjoint. Random removals exclude reserved outage,
spike and drift slots so the full intended patterns survive. The 36 outage
removals are **in addition to** the 202 random removals. Drift refers to the
added bias; the observed temperature can still decrease as the source varies.
These choices deliberately make anomaly demonstration easy and are not a
statistical model of real fault incidence.

## Power BI relationships and limitations

Use worker_id, never initials, for identity. Typical relationships are rooms
and workers to shifts, shifts to expected_checks, and expected_checks to
manual_readings. Avoid adding redundant active relationship paths through
the copied room/worker columns in manual_readings.

Power BI relationships use a single column, whereas the sensor CSV schema
uses a three-column key. Preserve the requested CSV schemas and derive an
identical composite key in Power Query on both sensor tables if a direct
relationship is needed. Match manual checks to sensors through their shift's
room, measurement_type and scheduled_at, not recorded_at. Separate time/room
dimensions or Power Query joins can also be used. A direct check_id join to
sensor data is not available in the requested schema.

Count distinct observed check_id values for completion; count manual rows
separately for duplicates. Completion denominator is always expected_checks.
Sensor completeness denominator is always sensor_expected. The issue ledger
must never drive either metric in the final report.

The selected residential temperatures and humidity do not represent factory
process physics, calibrated industrial instruments, worker productivity or
safety limits. Only five room/channel pairs and two weeks are used. There are
no overnight staff, real identities, holidays, absences beyond injected checks,
timezone conversions, or real compliance thresholds. Anomaly distributions,
roster and sensor identifiers are fictional. Export rounds readings to six
decimal places; the raw source remains unmodified.

## Reproduction and validation

Use Python 3.12 with the pinned packages in requirements.txt. From the project
root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/generate_data.py
```

Paths are resolved against the project root regardless of the working
directory. Optional `--raw-path` and `--output-dir` accept absolute paths or
paths relative to the project root. The default output is data/generated.
Re-running replaces the eight named CSVs and README.md; unrelated files remain.

The fixed seed is 42, with separate NumPy RNG streams for sensor and manual
simulation. Every execution performs two fresh complete builds and asserts
byte-for-byte equality for all nine serialized files before writing them.
CSV bytes on disk are verified, and the raw file's SHA-256 is checked before
and after generation. No execution timestamp is embedded in generated files.
Byte reproducibility assumes the same raw input, script, documentation template,
and Python/dependency versions. Run without Python's -O option, which disables
assertions; the CLI explicitly rejects optimized mode.

Assertions cover schemas, nonempty CSVs, counts, unique keys, foreign keys,
four checks per shift, daily distinct workers, no overlapping assignments,
scheduled and recorded times within shifts, measurement types and units,
physical bounds, missingness, duplicate counts, issue disjointness and sensor
coverage. A validation summary and raw SHA-256 are printed after generation.
