"""Regression tests for raw-data failures, anomaly isolation and reproducibility."""

import copy
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

from scripts import generate_data as generator


class GeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw_path = generator.PROJECT_ROOT / "data/raw/energydata_complete.csv"
        cls.tables = generator.generate_bundle(cls.raw_path)
        _, cls.original = generator.generate_sensor_data(cls.raw_path)

    def test_anomalies_preserve_source_and_unaffected_values(self):
        before = self.original.copy(deep=True)
        readings, issues = generator.inject_anomalies(self.original, np.random.default_rng(42))
        pd.testing.assert_frame_equal(self.original, before)
        original = self.original.set_index(generator.SENSOR_KEY)["value"]
        observed = readings.set_index(generator.SENSOR_KEY)["value"]
        offsets = observed - original.reindex(observed.index)
        changed_keys = {
            row["record_key"] for row in issues
            if row["issue_type"] in {"sensor_spike", "sensor_temperature_drift"}
        }
        actual_changed = {
            generator.sensor_record_key(*key) for key in offsets[offsets.ne(0)].index
        }
        self.assertEqual(actual_changed, changed_keys)
        drift = offsets.loc[("R104", "Temperature")].loc[generator.DRIFT_START:]
        np.testing.assert_allclose(drift.to_numpy(), np.linspace(3 / 432, 3, 432), atol=1e-12)
        self.assertTrue((np.diff(drift.to_numpy()) > 0).all())
        spike_keys = [row["record_key"] for row in issues if row["issue_type"] == "sensor_spike"]
        for record_key in spike_keys:
            room_id, kind, timestamp_text = record_key.split("|")
            timestamp = pd.Timestamp(timestamp_text)
            self.assertAlmostEqual(abs(offsets.at[(room_id, kind, timestamp)]),
                                   8 if kind == "Temperature" else 18)
            for adjacent in (timestamp - pd.Timedelta(minutes=10), timestamp + pd.Timedelta(minutes=10)):
                key = (room_id, kind, adjacent)
                if key in offsets.index:
                    self.assertEqual(offsets.at[key], 0)

    def test_manual_fallback_uses_exact_original_baselines(self):
        args = (self.tables["expected_checks"], self.tables["shifts"])
        # Identical RNG draws must yield identical observations if every sensor
        # is removed but the exact original source measurements remain available.
        present, present_issues = generator.generate_manual_readings(
            *args, self.original, self.original, np.random.default_rng(42)
        )
        fallback, fallback_issues = generator.generate_manual_readings(
            *args, self.original.iloc[:0], self.original, np.random.default_rng(42)
        )
        pd.testing.assert_frame_equal(present, fallback)
        self.assertEqual(present_issues, fallback_issues)

        # Available perturbed measurements take precedence over fallback source.
        baseline = self.original.copy()
        baseline["value"] = np.where(baseline["measurement_type"].eq("Temperature"), 20.0, 50.0)
        shifted = baseline.copy()
        shifted["value"] += 1
        first, _ = generator.generate_manual_readings(*args, baseline, baseline, np.random.default_rng(42))
        second, _ = generator.generate_manual_readings(*args, shifted, baseline, np.random.default_rng(42))
        np.testing.assert_allclose(second["reading_value"] - first["reading_value"], 1.0)

    def test_incomplete_duplicate_and_nonfinite_raw_input_are_rejected(self):
        raw = pd.read_csv(self.raw_path)
        raw = raw.loc[raw["date"].between("2016-01-12 00:00:00", "2016-01-25 23:50:00")].copy()
        invalid_value = raw.copy()
        invalid_value.iloc[0, invalid_value.columns.get_loc("T1")] = np.nan
        cases = {
            "missing timestamp": raw.iloc[1:],
            "duplicate timestamp": pd.concat([raw, raw.iloc[:1]], ignore_index=True),
            "missing baseline": invalid_value,
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad_source.csv"
            for name, data in cases.items():
                with self.subTest(name=name):
                    data.to_csv(path, index=False)
                    with self.assertRaises(ValueError):
                        generator.generate_sensor_data(path)

    def test_validation_rejects_broken_relationships_and_issue_semantics(self):
        mutations = {
            "dangling check": lambda tables: tables["manual_readings"].loc.__setitem__((0, "check_id"), "INVALID"),
            "double assignment": lambda tables: tables["shifts"].loc.__setitem__((1, "worker_id"), tables["shifts"].at[0, "worker_id"]),
            "outside shift": lambda tables: tables["manual_readings"].loc.__setitem__((0, "recorded_at"), generator.START),
            "wrong issue": lambda tables: tables["injected_issues"].loc.__setitem__((0, "issue_type"), "INVALID"),
        }
        generator.validate_outputs(self.tables)
        for name, mutate in mutations.items():
            with self.subTest(name=name):
                broken = copy.deepcopy(self.tables)
                mutate(broken)
                with self.assertRaises(AssertionError):
                    generator.validate_outputs(broken)

    def test_separate_cli_runs_from_another_directory_are_byte_identical(self):
        script = generator.PROJECT_ROOT / "scripts/generate_data.py"
        raw_before = hashlib.sha256(self.raw_path.read_bytes()).digest()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "generated"
            command = [sys.executable, str(script), "--output-dir", str(output)]
            first = subprocess.run(command, cwd=directory, capture_output=True, text=True, check=True)
            self.assertIn("Validation passed", first.stdout)
            first_bytes = {path.name: path.read_bytes() for path in output.iterdir()}
            self.assertEqual(len(first_bytes), 9)
            subprocess.run(command, cwd=directory, capture_output=True, text=True, check=True)
            second_bytes = {path.name: path.read_bytes() for path in output.iterdir()}
            self.assertEqual(first_bytes, second_bytes)
            self.assertEqual(first_bytes, generator.serialize_outputs(self.tables))
        self.assertEqual(raw_before, hashlib.sha256(self.raw_path.read_bytes()).digest())

    def test_cli_rejects_optimized_mode_and_raw_output_directory(self):
        script = str(generator.PROJECT_ROOT / "scripts/generate_data.py")
        cases = [
            ([sys.executable, "-O", script], "Run without -O"),
            ([sys.executable, script, "--output-dir", "data/raw"], "outside data/raw"),
        ]
        for command, expected_error in cases:
            with self.subTest(command=command):
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected_error, result.stderr)


if __name__ == "__main__":
    unittest.main()
