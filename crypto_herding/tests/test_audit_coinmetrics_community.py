import sys
import unittest
from pathlib import Path


CRYPTO_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CRYPTO_DIR))

from audit_coinmetrics_community import (  # noqa: E402
    build_monthly_coverage,
    flatten_daily_catalog,
    summarize_assets,
    validate_observations,
)


class CatalogTests(unittest.TestCase):
    def test_flatten_daily_catalog_keeps_only_community_daily_frequencies(self):
        payload = {
            "data": [
                {
                    "asset": "abc",
                    "metrics": [
                        {
                            "metric": "PriceUSD",
                            "frequencies": [
                                {
                                    "frequency": "1d",
                                    "min_time": "2020-01-01T00:00:00Z",
                                    "max_time": "2020-01-03T00:00:00Z",
                                    "community": True,
                                },
                                {
                                    "frequency": "1h",
                                    "min_time": "2020-01-01T00:00:00Z",
                                    "max_time": "2020-01-03T00:00:00Z",
                                    "community": True,
                                },
                            ],
                        },
                        {
                            "metric": "RestrictedMetric",
                            "frequencies": [
                                {
                                    "frequency": "1d",
                                    "min_time": "2020-01-01T00:00:00Z",
                                    "max_time": "2020-01-03T00:00:00Z",
                                    "community": False,
                                }
                            ],
                        },
                    ],
                }
            ]
        }

        self.assertEqual(
            flatten_daily_catalog(payload),
            [
                {
                    "asset": "abc",
                    "metric": "PriceUSD",
                    "frequency": "1d",
                    "min_time": "2020-01-01T00:00:00Z",
                    "max_time": "2020-01-03T00:00:00Z",
                    "community": True,
                }
            ],
        )


class AssetSummaryTests(unittest.TestCase):
    def test_completeness_uses_calendar_span_and_positive_values(self):
        observations = [
            {
                "asset": "abc",
                "time": "2020-01-01T00:00:00Z",
                "PriceUSD": "10",
                "CapMrktCurUSD": "100",
            },
            {
                "asset": "abc",
                "time": "2020-01-02T00:00:00Z",
                "PriceUSD": None,
                "CapMrktCurUSD": "110",
            },
            {
                "asset": "abc",
                "time": "2020-01-03T00:00:00Z",
                "PriceUSD": "12",
                "CapMrktCurUSD": "120",
            },
        ]

        summary = summarize_assets(observations, ["abc"])[0]

        self.assertEqual(summary["first_usable_date"], "2020-01-01")
        self.assertEqual(summary["last_usable_date"], "2020-01-03")
        self.assertEqual(summary["usable_observation_count"], 2)
        self.assertEqual(summary["calendar_days_observed_span"], 3)
        self.assertEqual(summary["price_observation_count"], 2)
        self.assertEqual(summary["market_cap_observation_count"], 3)
        self.assertEqual(summary["price_completeness_rate"], 2 / 3)
        self.assertEqual(summary["market_cap_completeness_rate"], 1.0)


class MonthlyCoverageTests(unittest.TestCase):
    def test_month_end_coverage_uses_exact_date_for_next_month(self):
        observations = [
            {
                "asset": "abc",
                "time": "2020-01-30T00:00:00Z",
                "PriceUSD": "10",
                "CapMrktCurUSD": "100",
            },
            {
                "asset": "abc",
                "time": "2020-01-31T00:00:00Z",
                "PriceUSD": "11",
                "CapMrktCurUSD": "110",
            },
            {
                "asset": "def",
                "time": "2020-01-31T00:00:00Z",
                "PriceUSD": "5",
                "CapMrktCurUSD": None,
            },
            {
                "asset": "abc",
                "time": "2020-02-28T00:00:00Z",
                "PriceUSD": "12",
                "CapMrktCurUSD": None,
            },
            {
                "asset": "def",
                "time": "2020-02-29T00:00:00Z",
                "PriceUSD": "6",
                "CapMrktCurUSD": "60",
            },
        ]

        rows = build_monthly_coverage(
            observations,
            start_date="2020-01-01",
            latest_date="2020-03-15",
            target_asset_count=2,
        )

        self.assertEqual(
            [(row["formation_month_end"], row["next_sample_month"], row["eligible_asset_count"]) for row in rows],
            [
                ("2020-01-31", "2020-02", 1),
                ("2020-02-29", "2020-03", 1),
            ],
        )
        self.assertFalse(rows[0]["supports_at_least_30"])
        self.assertFalse(rows[0]["supports_at_least_50"])


class ValidationTests(unittest.TestCase):
    def test_validation_counts_duplicate_out_of_order_null_and_nonpositive_values(self):
        observations = [
            {
                "asset": "abc",
                "time": "2020-01-02T00:00:00Z",
                "PriceUSD": None,
                "CapMrktCurUSD": "100",
            },
            {
                "asset": "abc",
                "time": "2020-01-01T00:00:00Z",
                "PriceUSD": "10",
                "CapMrktCurUSD": "0",
            },
            {
                "asset": "abc",
                "time": "2020-01-01T00:00:00Z",
                "PriceUSD": "10",
                "CapMrktCurUSD": "0",
            },
        ]

        checks = validate_observations(observations)

        self.assertEqual(checks["row_count"], 3)
        self.assertEqual(checks["duplicate_asset_date_key_count"], 1)
        self.assertEqual(checks["out_of_order_within_asset_count"], 1)
        self.assertEqual(checks["null_price_count"], 1)
        self.assertEqual(checks["null_market_cap_count"], 0)
        self.assertEqual(checks["nonpositive_price_count"], 0)
        self.assertEqual(checks["nonpositive_market_cap_count"], 2)


if __name__ == "__main__":
    unittest.main()
