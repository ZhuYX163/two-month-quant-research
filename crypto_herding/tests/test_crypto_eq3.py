import csv
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

import numpy as np


CRYPTO_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CRYPTO_DIR))

from run_crypto_eq3 import (  # noqa: E402
    automatic_hac_lag,
    calendar_hac_covariance,
    classify_herding,
    fit_eq3,
    json_default,
    run_pipeline,
    validate_stage06_rows,
    write_documents,
)


def fixture_rows(universe_size):
    rows = []
    for day, rm in enumerate((-3.0, -2.0, -1.0, -0.5, 0.5, 1.0, 2.0, 3.0), 1):
        rows.append(
            {
                "date": f"2020-01-{day:02d}",
                "sample_month": "2020-01",
                "formation_month_end": "2019-12-31",
                "universe_size": str(universe_size),
                "asset_count": str(universe_size),
                "Rm": str(rm),
                "abs_Rm": str(abs(rm)),
                "Rm_squared": str(rm * rm),
                "CSAD": str(2.0 + 0.1 * rm + 0.4 * abs(rm) - 0.03 * rm * rm),
            }
        )
    return rows


class FrozenHacRuleTests(unittest.TestCase):
    def test_automatic_hac_lag_is_frozen_before_results(self):
        self.assertEqual(automatic_hac_lag(2952), 8)
        self.assertEqual(automatic_hac_lag(2589), 8)

    def test_calendar_hac_does_not_bridge_a_missing_day(self):
        dates = [date(2020, 1, 1), date(2020, 1, 2), date(2020, 1, 4)]
        design = np.ones((3, 1), dtype=float)
        residuals = np.array([1.0, 2.0, 3.0])

        covariance = calendar_hac_covariance(dates, design, residuals, max_lag=1)

        np.testing.assert_allclose(covariance, np.array([[8.0 / 3.0]]), rtol=0, atol=1e-14)

    def test_console_json_serializes_dates_as_iso_strings(self):
        payload = json.dumps({"first_date": date(2020, 1, 2)}, default=json_default)
        self.assertEqual(payload, '{"first_date": "2020-01-02"}')


class Eq3FitTests(unittest.TestCase):
    def test_fit_recovers_hand_constructed_coefficients(self):
        rows = []
        for day, rm in enumerate((-3.0, -2.0, -1.0, -0.5, 0.5, 1.0, 2.0, 3.0), 1):
            rows.append(
                {
                    "date": f"2020-01-{day:02d}",
                    "Rm": rm,
                    "abs_Rm": abs(rm),
                    "Rm_squared": rm * rm,
                    "CSAD": 2.0 + 0.1 * rm + 0.4 * abs(rm) - 0.03 * rm * rm,
                }
            )

        result = fit_eq3(rows)

        expected = {"const": 2.0, "Rm": 0.1, "abs_Rm": 0.4, "Rm_squared": -0.03}
        for term, value in expected.items():
            self.assertAlmostEqual(result["coefficients"][term], value, places=12)

    def test_verdict_requires_negative_and_strictly_significant_c3(self):
        self.assertEqual(classify_herding(-0.01, 0.049), "herding_evidence")
        self.assertEqual(classify_herding(-0.01, 0.05), "insufficient_evidence")
        self.assertEqual(classify_herding(-0.01, 0.20), "insufficient_evidence")
        self.assertEqual(
            classify_herding(0.01, 0.01), "nonlinear_dispersion_expansion"
        )
        self.assertEqual(classify_herding(0.01, 0.20), "insufficient_evidence")


class Stage07PipelineTests(unittest.TestCase):
    def test_pipeline_writes_only_the_three_role_specific_csvs(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            input_path = root / "stage06.csv"
            output_dir = root / "stage07"
            rows = fixture_rows(30) + fixture_rows(50)
            with input_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)

            result = run_pipeline(
                input_path, output_dir, enforce_official_sample=False
            )

            expected_names = {
                "crypto_eq3_coefficients.csv",
                "crypto_eq3_daily_diagnostics.csv",
                "crypto_eq3_summary.csv",
            }
            self.assertEqual({path.name for path in output_dir.iterdir()}, expected_names)
            self.assertEqual(result["coefficient_rows"], 8)
            self.assertEqual(result["diagnostic_rows"], 16)
            self.assertEqual(result["summary_rows"], 2)
            with (output_dir / "crypto_eq3_summary.csv").open(
                newline="", encoding="utf-8"
            ) as handle:
                summary = list(csv.DictReader(handle))
            self.assertEqual({row["universe_size"] for row in summary}, {"30", "50"})
            self.assertEqual(
                set(summary[0]),
                {
                    "universe_size",
                    "role",
                    "n_observations",
                    "first_date",
                    "last_date",
                    "hac_lag",
                    "hac_degrees_of_freedom",
                    "c3_coefficient",
                    "c3_hac_standard_error",
                    "c3_hac_t_stat",
                    "c3_hac_p_value",
                    "c3_hac_ci95_low",
                    "c3_hac_ci95_high",
                    "r_squared",
                    "adjusted_r_squared",
                    "verdict",
                    "herding_supported",
                },
            )

            write_documents(root, result)
            self.assertTrue(
                (root / "docs/audits/crypto_eq3_audit.md").is_file()
            )
            self.assertTrue(
                (root / "docs/reproduce/EQ3_REPRODUCE.md").is_file()
            )
            self.assertFalse((root / "crypto_eq3_audit.md").exists())
            self.assertFalse((root / "EQ3_REPRODUCE.md").exists())

    def test_validation_rejects_duplicate_key_and_broken_identity(self):
        rows = fixture_rows(30)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_stage06_rows(rows + [dict(rows[-1])], enforce_official_sample=False)

        broken = [dict(row) for row in rows]
        broken[0]["Rm_squared"] = "99"
        with self.assertRaisesRegex(ValueError, "Rm_squared"):
            validate_stage06_rows(broken, enforce_official_sample=False)

    def test_validation_rejects_wrong_member_count_and_official_count(self):
        rows = fixture_rows(30)
        broken = [dict(row) for row in rows]
        broken[0]["asset_count"] = "29"
        with self.assertRaisesRegex(ValueError, "asset_count"):
            validate_stage06_rows(broken, enforce_official_sample=False)

        with self.assertRaisesRegex(ValueError, "expected 2952"):
            validate_stage06_rows(rows, enforce_official_sample=True)


if __name__ == "__main__":
    unittest.main()
