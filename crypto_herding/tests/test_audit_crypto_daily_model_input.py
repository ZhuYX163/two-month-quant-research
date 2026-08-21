import sys
import unittest
from pathlib import Path


CRYPTO_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CRYPTO_DIR))

from audit_crypto_daily_model_input import (  # noqa: E402
    build_canonical_daily_prices,
    build_member_availability,
)


def decision(identifier, action="KEEP", canonical=None, method="direct", status="confirmed"):
    return {
        "identifier": identifier,
        "recommended_action": action,
        "canonical_asset": canonical or identifier,
        "canonical_method": method,
        "decision_status": status,
    }


def observation(asset, day, price):
    return {"asset": asset, "date": day, "PriceUSD": price}


class CanonicalDailyPriceTests(unittest.TestCase):
    def test_direct_assets_are_kept_but_exclusions_and_review_fragments_are_not(self):
        decisions = [
            decision("btc"),
            decision("usdc", action="EXCLUDE", status="frozen_policy"),
            decision(
                "ae_eth",
                action="MERGE",
                canonical="ae",
                method="migration_fragment_pending_cutoff",
                status="review_required",
            ),
        ]
        rows = [
            observation("btc", "2020-01-01", "100"),
            observation("usdc", "2020-01-01", "1"),
            observation("ae_eth", "2020-01-01", "2"),
        ]

        prices = build_canonical_daily_prices(rows, decisions)

        self.assertEqual([(row["canonical_asset"], row["PriceUSD"]) for row in prices], [("btc", "100")])

    def test_equal_component_prices_collapse_without_summing_or_averaging(self):
        decisions = [
            decision("avaxc", action="MERGE", canonical="avax", method="sum_components"),
            decision("avaxp", action="MERGE", canonical="avax", method="sum_components"),
            decision("avaxx", action="MERGE", canonical="avax", method="sum_components"),
        ]
        rows = [observation(asset, "2022-01-01", "10") for asset in ("avaxc", "avaxp", "avaxx")]

        price = build_canonical_daily_prices(rows, decisions)[0]

        self.assertEqual(price["PriceUSD"], "10")
        self.assertTrue(price["price_usable"])
        self.assertEqual(price["source_identifiers"], "avaxc|avaxp|avaxx")

    def test_conflicting_component_prices_are_unusable_not_synthesized(self):
        decisions = [
            decision("leo_eos", action="MERGE", canonical="leo", method="sum_components"),
            decision("leo_eth", action="MERGE", canonical="leo", method="sum_components"),
        ]
        rows = [
            observation("leo_eos", "2020-01-01", "1.00"),
            observation("leo_eth", "2020-01-01", "1.01"),
        ]

        price = build_canonical_daily_prices(rows, decisions)[0]

        self.assertEqual(price["PriceUSD"], "")
        self.assertFalse(price["price_usable"])
        self.assertEqual(price["price_issue"], "component_price_conflict")

    def test_known_provider_anomaly_is_unusable_even_when_components_match(self):
        decisions = [
            decision("leo_eos", action="MERGE", canonical="leo", method="sum_components"),
            decision("leo_eth", action="MERGE", canonical="leo", method="sum_components"),
        ]
        bad_price = "541885860778788000000000000000000000000000"
        rows = [
            observation("leo_eos", "2026-06-25", bad_price),
            observation("leo_eth", "2026-06-25", bad_price),
        ]

        price = build_canonical_daily_prices(rows, decisions)[0]

        self.assertEqual(price["PriceUSD"], "")
        self.assertFalse(price["price_usable"])
        self.assertEqual(price["price_issue"], "known_source_anomaly")

    def test_migration_uses_one_side_and_marks_switch_date(self):
        decisions = [
            decision("lend", action="MERGE", canonical="aave", method="switch_predecessor_successor"),
            decision("aave", action="MERGE", canonical="aave", method="switch_predecessor_successor"),
        ]
        rows = [
            observation("lend", "2020-10-09", "0.5"),
            observation("lend", "2020-10-10", "0.6"),
            observation("aave", "2020-10-10", "50"),
        ]

        prices = {row["date"]: row for row in build_canonical_daily_prices(rows, decisions)}

        self.assertEqual(prices["2020-10-09"]["source_identifiers"], "lend")
        self.assertEqual(prices["2020-10-10"]["source_identifiers"], "aave")
        self.assertTrue(prices["2020-10-10"]["transition_day"])


class MemberAvailabilityTests(unittest.TestCase):
    def test_membership_preserves_rank_and_requires_current_and_prior_price(self):
        prices = [
            {"canonical_asset": "btc", "date": "2020-01-31", "PriceUSD": "9", "price_usable": True, "price_issue": "", "source_identifiers": "btc", "canonical_method": "direct", "transition_day": False},
            {"canonical_asset": "btc", "date": "2020-02-01", "PriceUSD": "10", "price_usable": True, "price_issue": "", "source_identifiers": "btc", "canonical_method": "direct", "transition_day": False},
            {"canonical_asset": "btc", "date": "2020-02-02", "PriceUSD": "", "price_usable": False, "price_issue": "missing_or_nonpositive_price", "source_identifiers": "", "canonical_method": "direct", "transition_day": False},
        ]
        membership = [{"formation_month_end": "2020-01-31", "next_sample_month": "2020-02", "universe_size": "30", "rank": "1", "canonical_asset": "btc"}]

        rows = build_member_availability(prices, membership, latest_date="2020-02-02")

        self.assertEqual([row["rank"] for row in rows], [1, 1])
        self.assertTrue(rows[0]["return_usable"])
        self.assertFalse(rows[1]["return_usable"])
        self.assertEqual(rows[1]["unusable_reason"], "missing_current_price")

    def test_transition_day_blocks_return_even_with_both_prices(self):
        prices = [
            {"canonical_asset": "aave", "date": "2020-10-09", "PriceUSD": "0.5", "price_usable": True, "price_issue": "", "source_identifiers": "lend", "canonical_method": "switch_predecessor_successor", "transition_day": False},
            {"canonical_asset": "aave", "date": "2020-10-10", "PriceUSD": "50", "price_usable": True, "price_issue": "", "source_identifiers": "aave", "canonical_method": "switch_predecessor_successor", "transition_day": True},
        ]
        membership = [{"formation_month_end": "2020-09-30", "next_sample_month": "2020-10", "universe_size": "30", "rank": "1", "canonical_asset": "aave"}]

        rows = build_member_availability(prices, membership, latest_date="2020-10-10")

        transition = next(row for row in rows if row["date"] == "2020-10-10")
        self.assertFalse(transition["return_usable"])
        self.assertEqual(transition["unusable_reason"], "migration_transition_day")

    def test_partial_latest_month_is_marked_incomplete(self):
        prices = [
            {"canonical_asset": "btc", "date": "2026-06-30", "PriceUSD": "1", "price_usable": True, "price_issue": "", "source_identifiers": "btc", "canonical_method": "direct", "transition_day": False},
            {"canonical_asset": "btc", "date": "2026-07-01", "PriceUSD": "1", "price_usable": True, "price_issue": "", "source_identifiers": "btc", "canonical_method": "direct", "transition_day": False},
        ]
        membership = [{"formation_month_end": "2026-06-30", "next_sample_month": "2026-07", "universe_size": "30", "rank": "1", "canonical_asset": "btc"}]

        row = build_member_availability(prices, membership, latest_date="2026-07-28")[0]

        self.assertFalse(row["sample_month_complete"])


if __name__ == "__main__":
    unittest.main()
