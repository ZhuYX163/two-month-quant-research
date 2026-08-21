import sys
import unittest
from decimal import Decimal
from pathlib import Path


CRYPTO_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CRYPTO_DIR))

from audit_coinmetrics_universe import (  # noqa: E402
    build_identifier_decisions,
    build_monthly_universe_audit,
    canonical_summary,
    canonical_market_caps_for_date,
    pair_relationship_evidence,
)


def asset_row(asset, full_name):
    return {
        "asset": asset,
        "full_name": full_name,
        "catalog_has_price_1d": "True",
        "catalog_has_market_cap_1d": "True",
        "first_usable_date": "2018-01-01",
        "last_usable_date": "2026-07-28",
    }


class IdentifierDecisionTests(unittest.TestCase):
    def test_rules_distinguish_parent_components_policy_exclusions_and_legacy_fragments(self):
        rows = [
            asset_row("btc", "Bitcoin"),
            asset_row("usdc", "USDC (USD Coin)"),
            asset_row("wbtc", "Wrapped Bitcoin"),
            asset_row("avaxc", "Avalanche C-Chain"),
            asset_row("avaxp", "Avalanche P-Chain"),
            asset_row("avaxx", "Avalanche X-Chain"),
            asset_row("aave", "Aave"),
            asset_row("lend", "Aave (lend)"),
            asset_row("ae_eth", "Aeternity on Ethereum"),
            asset_row("flow", "Flow"),
            asset_row("flow_native", "Flow Native"),
            asset_row("lrc_eth", "Loopring on Ethereum"),
        ]

        decisions = {row["identifier"]: row for row in build_identifier_decisions(rows)}

        self.assertEqual(
            (decisions["btc"]["recommended_action"], decisions["btc"]["canonical_asset"]),
            ("KEEP", "btc"),
        )
        self.assertEqual(decisions["usdc"]["reason_code"], "exclude_stablecoin")
        self.assertEqual(decisions["usdc"]["decision_status"], "frozen_policy")
        self.assertEqual(decisions["wbtc"]["reason_code"], "exclude_wrapped_claim")
        self.assertEqual(
            (
                decisions["avaxc"]["recommended_action"],
                decisions["avaxc"]["canonical_asset"],
                decisions["avaxc"]["canonical_method"],
            ),
            ("MERGE", "avax", "sum_components"),
        )
        self.assertEqual(
            (
                decisions["lend"]["canonical_asset"],
                decisions["lend"]["canonical_method"],
            ),
            ("aave", "switch_predecessor_successor"),
        )
        self.assertEqual(decisions["ae_eth"]["decision_status"], "review_required")
        self.assertEqual(decisions["ae_eth"]["confirmed_rank_eligible"], False)
        self.assertEqual(decisions["flow_native"]["reason_code"], "exclude_exact_duplicate_component")
        self.assertEqual(decisions["lrc_eth"]["recommended_action"], "KEEP")

    def test_canonical_summary_flags_price_coverage_continuing_after_market_cap_stops(self):
        source = asset_row("dot", "Polkadot")
        source.update(
            {
                "catalog_price_max_date": "2026-07-28",
                "catalog_market_cap_max_date": "2022-06-03",
            }
        )

        summary = canonical_summary(build_identifier_decisions([source]))[0]

        self.assertEqual(summary["catalog_price_max_date"], "2026-07-28")
        self.assertEqual(summary["catalog_market_cap_max_date"], "2022-06-03")
        self.assertTrue(summary["price_continues_after_market_cap"])


class CanonicalizationTests(unittest.TestCase):
    def setUp(self):
        self.asset_rows = [
            asset_row("btc", "Bitcoin"),
            asset_row("usdc", "USDC (USD Coin)"),
            asset_row("avaxc", "Avalanche C-Chain"),
            asset_row("avaxp", "Avalanche P-Chain"),
            asset_row("avaxx", "Avalanche X-Chain"),
            asset_row("leo_eos", "UNUS SED LEO on EOS"),
            asset_row("leo_eth", "UNUS SED LEO on Ethereum"),
            asset_row("aave", "Aave"),
            asset_row("lend", "Aave (lend)"),
            asset_row("matic_eth", "Matic on Ethereum"),
            asset_row("pol_eth", "Polygon Ecosystem Token on Ethereum"),
            asset_row("ae_eth", "Aeternity on Ethereum"),
            asset_row("flow", "Flow"),
            asset_row("flow_native", "Flow Native"),
        ]
        self.decisions = build_identifier_decisions(self.asset_rows)

    def test_components_are_summed_but_parent_component_duplicates_are_not(self):
        rows = [
            {"asset": "btc", "date": "2025-01-31", "PriceUSD": "100", "CapMrktCurUSD": "1000"},
            {"asset": "usdc", "date": "2025-01-31", "PriceUSD": "1", "CapMrktCurUSD": "5000"},
            {"asset": "avaxc", "date": "2025-01-31", "PriceUSD": "10", "CapMrktCurUSD": "10"},
            {"asset": "avaxp", "date": "2025-01-31", "PriceUSD": "10", "CapMrktCurUSD": "20"},
            {"asset": "avaxx", "date": "2025-01-31", "PriceUSD": "10", "CapMrktCurUSD": "30"},
            {"asset": "leo_eos", "date": "2025-01-31", "PriceUSD": "5", "CapMrktCurUSD": "5"},
            {"asset": "leo_eth", "date": "2025-01-31", "PriceUSD": "5", "CapMrktCurUSD": "7"},
            {"asset": "flow", "date": "2025-01-31", "PriceUSD": "2", "CapMrktCurUSD": "40"},
            {"asset": "flow_native", "date": "2025-01-31", "PriceUSD": "2", "CapMrktCurUSD": "40"},
        ]

        caps = canonical_market_caps_for_date(
            rows, self.decisions, "2025-01-31", include_review=False
        )

        self.assertEqual(caps["btc"]["market_cap_usd"], 1000.0)
        self.assertEqual(caps["avax"]["market_cap_usd"], 60.0)
        self.assertEqual(caps["leo"]["market_cap_usd"], 12.0)
        self.assertEqual(caps["flow"]["market_cap_usd"], 40.0)
        self.assertNotIn("usdc", caps)

    def test_component_market_caps_preserve_source_decimal_precision(self):
        rows = [
            {"asset": "avaxc", "date": "2025-01-31", "PriceUSD": "10", "CapMrktCurUSD": "0.1"},
            {"asset": "avaxp", "date": "2025-01-31", "PriceUSD": "10", "CapMrktCurUSD": "0.2"},
            {"asset": "avaxx", "date": "2025-01-31", "PriceUSD": "10", "CapMrktCurUSD": "0.3"},
        ]

        caps = canonical_market_caps_for_date(
            rows, self.decisions, "2025-01-31", include_review=False
        )

        self.assertEqual(caps["avax"]["market_cap_usd"], Decimal("0.6"))

    def test_migrations_switch_instead_of_adding_overlapping_tokens(self):
        rows = [
            {"asset": "lend", "date": "2020-10-09", "PriceUSD": "0.5", "CapMrktCurUSD": "40"},
            {"asset": "lend", "date": "2020-10-10", "PriceUSD": "0.5", "CapMrktCurUSD": "41"},
            {"asset": "aave", "date": "2020-10-10", "PriceUSD": "50", "CapMrktCurUSD": "50"},
            {"asset": "matic_eth", "date": "2024-09-03", "PriceUSD": "1", "CapMrktCurUSD": "100"},
            {"asset": "pol_eth", "date": "2024-09-03", "PriceUSD": "1", "CapMrktCurUSD": "110"},
            {"asset": "matic_eth", "date": "2024-09-04", "PriceUSD": "1", "CapMrktCurUSD": "101"},
            {"asset": "pol_eth", "date": "2024-09-04", "PriceUSD": "1", "CapMrktCurUSD": "120"},
        ]

        before_aave = canonical_market_caps_for_date(
            rows, self.decisions, "2020-10-09", include_review=False
        )
        after_aave = canonical_market_caps_for_date(
            rows, self.decisions, "2020-10-10", include_review=False
        )
        before_pol = canonical_market_caps_for_date(
            rows, self.decisions, "2024-09-03", include_review=False
        )
        after_pol = canonical_market_caps_for_date(
            rows, self.decisions, "2024-09-04", include_review=False
        )

        self.assertEqual(before_aave["aave"]["market_cap_usd"], 40.0)
        self.assertEqual(after_aave["aave"]["market_cap_usd"], 50.0)
        self.assertEqual(before_pol["polygon"]["market_cap_usd"], 100.0)
        self.assertEqual(after_pol["polygon"]["market_cap_usd"], 120.0)

    def test_review_required_fragments_are_only_in_review_inclusive_scenario(self):
        rows = [
            {"asset": "ae_eth", "date": "2018-01-31", "PriceUSD": "1", "CapMrktCurUSD": "25"}
        ]

        confirmed = canonical_market_caps_for_date(
            rows, self.decisions, "2018-01-31", include_review=False
        )
        inclusive = canonical_market_caps_for_date(
            rows, self.decisions, "2018-01-31", include_review=True
        )

        self.assertNotIn("ae", confirmed)
        self.assertEqual(inclusive["ae"]["market_cap_usd"], 25.0)


class EvidenceAndMonthlyTests(unittest.TestCase):
    def test_pair_evidence_reports_overlap_and_value_relationships(self):
        rows = [
            {"asset": "left", "date": "2020-01-01", "PriceUSD": "10", "CapMrktCurUSD": "200"},
            {"asset": "right", "date": "2020-01-01", "PriceUSD": "10", "CapMrktCurUSD": "100"},
            {"asset": "left", "date": "2020-01-02", "PriceUSD": "11", "CapMrktCurUSD": "220"},
            {"asset": "right", "date": "2020-01-02", "PriceUSD": "11", "CapMrktCurUSD": "110"},
        ]

        evidence = pair_relationship_evidence(rows, "test_group", "left", "right")

        self.assertEqual(evidence["overlap_observation_count"], 2)
        self.assertEqual(evidence["first_overlap_date"], "2020-01-01")
        self.assertEqual(evidence["last_overlap_date"], "2020-01-02")
        self.assertEqual(evidence["price_exact_match_rate"], 1.0)
        self.assertEqual(evidence["market_cap_median_ratio_a_to_b"], 2.0)

    def test_month_end_market_cap_selects_next_month_without_calculating_returns(self):
        asset_rows = [
            asset_row("btc", "Bitcoin"),
            asset_row("eth", "Ethereum"),
            asset_row("ltc", "Litecoin"),
        ]
        decisions = build_identifier_decisions(asset_rows)
        rows = [
            {"asset": "btc", "date": "2020-01-31", "PriceUSD": "10", "CapMrktCurUSD": "300"},
            {"asset": "eth", "date": "2020-01-31", "PriceUSD": "5", "CapMrktCurUSD": "200"},
            {"asset": "ltc", "date": "2020-01-31", "PriceUSD": "2", "CapMrktCurUSD": "100"},
            {"asset": "btc", "date": "2020-02-29", "PriceUSD": "11", "CapMrktCurUSD": "330"},
            {"asset": "eth", "date": "2020-02-29", "PriceUSD": "6", "CapMrktCurUSD": "220"},
        ]

        coverage, membership, _ = build_monthly_universe_audit(
            rows,
            decisions,
            start_date="2020-01-01",
            latest_date="2020-03-15",
            universe_sizes=(2, 3),
        )

        self.assertEqual(
            [
                (
                    row["formation_month_end"],
                    row["next_sample_month"],
                    row["confirmed_rank_eligible_count"],
                )
                for row in coverage
            ],
            [
                ("2020-01-31", "2020-02", 3),
                ("2020-02-29", "2020-03", 2),
            ],
        )
        january_top_two = [
            row["canonical_asset"]
            for row in membership
            if row["formation_month_end"] == "2020-01-31"
            and row["universe_size"] == 2
        ]
        self.assertEqual(january_top_two, ["btc", "eth"])
        self.assertFalse(coverage[1]["supports_confirmed_top_3"])
        self.assertTrue(coverage[0]["top_2_membership_stable_to_review"])

    def test_review_asset_that_would_enter_top_n_is_reported_as_membership_sensitivity(self):
        asset_rows = [
            asset_row("btc", "Bitcoin"),
            asset_row("eth", "Ethereum"),
            asset_row("ltc", "Litecoin"),
            asset_row("ae_eth", "Aeternity on Ethereum"),
        ]
        decisions = build_identifier_decisions(asset_rows)
        rows = [
            {"asset": "btc", "date": "2020-01-31", "PriceUSD": "10", "CapMrktCurUSD": "300"},
            {"asset": "eth", "date": "2020-01-31", "PriceUSD": "5", "CapMrktCurUSD": "200"},
            {"asset": "ltc", "date": "2020-01-31", "PriceUSD": "2", "CapMrktCurUSD": "100"},
            {"asset": "ae_eth", "date": "2020-01-31", "PriceUSD": "1", "CapMrktCurUSD": "1000"},
        ]

        coverage, _, _ = build_monthly_universe_audit(
            rows,
            decisions,
            start_date="2020-01-01",
            latest_date="2020-01-31",
            universe_sizes=(2,),
        )

        self.assertEqual(coverage[0]["review_assets_in_inclusive_top_2"], 1)
        self.assertEqual(coverage[0]["confirmed_vs_review_inclusive_top_2_overlap"], 1)
        self.assertFalse(coverage[0]["top_2_membership_stable_to_review"])


if __name__ == "__main__":
    unittest.main()
