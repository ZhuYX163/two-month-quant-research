import math
import csv
import sys
import tempfile
import unittest
from pathlib import Path


CRYPTO_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CRYPTO_DIR))

from build_crypto_returns_dispersion import (  # noqa: E402
    build_returns_dispersion,
    log_return_pct,
    run_pipeline,
    validate_outputs,
)


def member(
    asset,
    rank,
    current,
    prior,
    *,
    day="2020-02-01",
    size=2,
    usable=True,
    complete=True,
):
    return {
        "date": day,
        "sample_month": day[:7],
        "formation_month_end": "2020-01-31",
        "universe_size": str(size),
        "rank": str(rank),
        "canonical_asset": asset,
        "PriceUSD": str(current),
        "prior_date": "2020-01-31",
        "prior_PriceUSD": str(prior),
        "price_usable": str(usable),
        "prior_price_usable": str(usable),
        "transition_day": "False",
        "return_usable": str(usable),
        "unusable_reason": "" if usable else "missing_current_price",
        "source_identifiers": asset,
        "canonical_method": "direct",
        "sample_month_complete": str(complete),
    }


class LogReturnTests(unittest.TestCase):
    def test_log_return_is_percentage_points(self):
        self.assertAlmostEqual(log_return_pct("110", "100"), 9.531017980432493, places=14)

    def test_log_return_rejects_nonpositive_or_nonfinite_prices(self):
        for current, prior in [
            ("", "100"),
            ("0", "100"),
            ("-1", "100"),
            ("NaN", "100"),
            ("Infinity", "100"),
            ("100", "0"),
        ]:
            with self.subTest(current=current, prior=prior):
                with self.assertRaises(ValueError):
                    log_return_pct(current, prior)


class ReturnsDispersionTests(unittest.TestCase):
    def test_complete_cross_section_uses_equal_weighted_rm_and_csad(self):
        rows = [
            member("up", 1, "110", "100"),
            member("down", 2, "90", "100"),
        ]

        member_returns, daily, audit = build_returns_dispersion(rows)

        self.assertEqual(len(member_returns), 2)
        self.assertEqual(len(daily), 1)
        self.assertEqual(len(audit), 1)
        self.assertAlmostEqual(daily[0]["Rm"], -0.5025167926750678, places=14)
        self.assertAlmostEqual(daily[0]["CSAD"], 10.033534773107561, places=14)
        self.assertAlmostEqual(daily[0]["abs_Rm"], 0.5025167926750678, places=14)
        self.assertAlmostEqual(
            daily[0]["Rm_squared"], (-0.5025167926750678) ** 2, places=14
        )
        self.assertTrue(audit[0]["included"])

    def test_incomplete_cross_section_is_audited_and_omitted(self):
        rows = [
            member("up", 1, "110", "100"),
            member("down", 2, "", "100", usable=False),
        ]

        member_returns, daily, audit = build_returns_dispersion(rows)

        self.assertEqual(member_returns, [])
        self.assertEqual(daily, [])
        self.assertFalse(audit[0]["included"])
        self.assertEqual(audit[0]["exclusion_reason"], "incomplete_return_inputs")

    def test_partial_month_is_audited_and_omitted(self):
        rows = [
            member("up", 1, "110", "100", complete=False),
            member("down", 2, "90", "100", complete=False),
        ]

        member_returns, daily, audit = build_returns_dispersion(rows)

        self.assertEqual(member_returns, [])
        self.assertEqual(daily, [])
        self.assertFalse(audit[0]["included"])
        self.assertEqual(audit[0]["exclusion_reason"], "partial_month")

    def test_duplicate_asset_date_key_is_rejected(self):
        rows = [member("up", 1, "110", "100"), member("up", 2, "90", "100")]

        with self.assertRaisesRegex(ValueError, "duplicate"):
            build_returns_dispersion(rows)

    def test_complete_group_must_contain_exact_rank_sequence(self):
        rows = [member("up", 1, "110", "100"), member("down", 1, "90", "100")]

        with self.assertRaisesRegex(ValueError, "ranks"):
            build_returns_dispersion(rows)

    def test_member_output_preserves_point_in_time_lineage(self):
        rows = [member("up", 1, "110", "100"), member("down", 2, "90", "100")]

        member_returns, _, _ = build_returns_dispersion(rows)
        first = member_returns[0]

        self.assertEqual(first["date"], "2020-02-01")
        self.assertEqual(first["sample_month"], "2020-02")
        self.assertEqual(first["formation_month_end"], "2020-01-31")
        self.assertEqual(first["rank"], 1)
        self.assertEqual(first["canonical_asset"], "up")
        self.assertTrue(math.isfinite(first["log_return_pct"]))


class PipelineOutputTests(unittest.TestCase):
    def test_validation_recomputes_formulas_and_rejects_changed_rm(self):
        rows = [member("up", 1, "110", "100"), member("down", 2, "90", "100")]
        member_returns, daily, audit = build_returns_dispersion(rows)

        quality = validate_outputs(member_returns, daily, audit)

        self.assertEqual(quality["member_duplicate_keys"], 0)
        self.assertEqual(quality["daily_duplicate_keys"], 0)
        self.assertLessEqual(quality["max_member_return_recalculation_difference"], 1e-12)
        self.assertLessEqual(quality["max_rm_recalculation_difference"], 1e-12)
        daily[0]["Rm"] += 1
        with self.assertRaisesRegex(ValueError, "Rm recalculation"):
            validate_outputs(member_returns, daily, audit)

    def test_pipeline_writes_four_reconciled_csv_outputs(self):
        input_rows = [member("up", 1, "110", "100"), member("down", 2, "90", "100")]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "members.csv"
            output_dir = root / "outputs"
            with input_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(input_rows[0]))
                writer.writeheader()
                writer.writerows(input_rows)

            result = run_pipeline(input_path, output_dir)

            self.assertEqual(result["member_return_rows"], 2)
            self.assertEqual(result["daily_rows"], 1)
            expected = {
                "daily_top30_top50_log_returns_2018_2026.csv",
                "daily_top30_top50_rm_csad_2018_2026.csv",
                "daily_return_sample_audit_2018_2026.csv",
                "returns_dispersion_summary.csv",
            }
            self.assertEqual({path.name for path in output_dir.iterdir()}, expected)
            with (output_dir / "daily_top30_top50_rm_csad_2018_2026.csv").open(
                newline="", encoding="utf-8"
            ) as handle:
                daily = list(csv.DictReader(handle))
            self.assertEqual(daily[0]["asset_count"], "2")
            self.assertAlmostEqual(float(daily[0]["Rm"]), -0.502516792675, places=12)

    def test_summary_names_a_completed_month_with_no_included_days(self):
        input_rows = [
            member("up", 1, "110", "100"),
            member("down", 2, "90", "100"),
            member("up", 1, "", "100", day="2020-03-01", usable=False),
            member("down", 2, "90", "100", day="2020-03-01"),
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "members.csv"
            output_dir = root / "outputs"
            with input_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(input_rows[0]))
                writer.writeheader()
                writer.writerows(input_rows)

            run_pipeline(input_path, output_dir)

            with (output_dir / "returns_dispersion_summary.csv").open(
                newline="", encoding="utf-8"
            ) as handle:
                summary = list(csv.DictReader(handle))
            row = next(
                row
                for row in summary
                if row["universe_size"] == "2"
                and row["metric"] == "fully_excluded_completed_months"
            )
            self.assertEqual(row["value"], "2020-03")


if __name__ == "__main__":
    unittest.main()
