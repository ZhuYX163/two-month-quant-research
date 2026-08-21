#!/usr/bin/env python3
"""Audit Coin Metrics identifiers into a non-duplicated research universe."""

from __future__ import annotations

import argparse
import calendar
import csv
import json
import statistics
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


COIN_METRICS_NAMING_URL = "https://docs.coinmetrics.io/resources/faqs"
AVALANCHE_URL = "https://docs.avax.network/docs/primary-network"
AAVE_MIGRATION_URL = (
    "https://governance.aave.com/t/bgd-rescue-of-tokens-locked-on-aave-overview-and-phase-1/8150"
)
POLYGON_MIGRATION_URL = (
    "https://polygon.technology/blog/"
    "save-the-date-matic-pol-migration-coming-september-4th-everything-you-need-to-know"
)
FLOW_URL = "https://flow.com/upgrade/crescendo/evm"
LEO_URL = "https://support.bitfinex.com/hc/en-us/articles/360023617554-Unus-Sed-LEO-Token-Conversion"


STABLECOIN_IDENTIFIERS = {
    "busd",
    "crvusd_eth",
    "dai",
    "eurc_eth",
    "fdusd_eth",
    "frax_eth",
    "gusd",
    "husd",
    "lusd_eth",
    "pax",
    "pyusd_eth",
    "sai",
    "sdai_eth",
    "susde_eth",
    "tusd",
    "tusd_eth",
    "tusd_trx",
    "usdc",
    "usdc_avaxc",
    "usdc_eth",
    "usdc_trx",
    "usdd_eth",
    "usde_eth",
    "usdk",
    "usdm_eth",
    "usdt",
    "usdt_avaxc",
    "usdt_eth",
    "usdt_omni",
    "usdt_trx",
}

COMMODITY_BACKED_IDENTIFIERS = {"paxg", "xaut"}
TOKENIZED_FUND_IDENTIFIERS = {"buidl_eth"}
WRAPPED_CLAIM_IDENTIFIERS = {"hbtc", "renbtc", "wbtc", "weth", "wnxm"}

SUM_COMPONENT_GROUPS = {
    "avax": {"avaxc", "avaxp", "avaxx"},
    "leo": {"leo_eos", "leo_eth"},
}

SWITCH_GROUPS = {
    "aave": {
        "identifiers": {"lend", "aave"},
        "switch_date": "2020-10-10",
        "predecessor": "lend",
        "successor": "aave",
    },
    "polygon": {
        "identifiers": {"matic_eth", "pol_eth"},
        "switch_date": "2024-09-04",
        "predecessor": "matic_eth",
        "successor": "pol_eth",
    },
}

REVIEW_MIGRATION_FRAGMENTS = {
    "ae_eth": "ae",
    "aion_eth": "aion",
    "btm_eth": "btm",
    "eos_eth": "eos",
    "icx_eth": "icx",
    "nas_eth": "nas",
    "qtum_eth": "qtum",
    "trx_eth": "trx",
    "vet_eth": "vet",
    "zil_eth": "zil",
}

EXACT_DUPLICATE_COMPONENTS = {
    "bnb_eth": "bnb",
    "flow_native": "flow",
}

RELATIONSHIP_GROUPS = {
    "avalanche_components": ["avaxc", "avaxp", "avaxx"],
    "bnb_parent_component": ["bnb", "bnb_eth"],
    "flow_parent_component": ["flow", "flow_native"],
    "leo_components": ["leo_eos", "leo_eth"],
    "aave_migration": ["lend", "aave"],
    "polygon_migration": ["matic_eth", "pol_eth"],
    "bitcoin_wrappers": ["btc", "wbtc", "hbtc", "renbtc"],
    "ether_wrapper": ["eth", "weth"],
    "nxm_wrapper": ["nxm", "wnxm"],
    "usdc_parent_components": ["usdc", "usdc_eth", "usdc_trx", "usdc_avaxc"],
    "usdt_parent_components": ["usdt", "usdt_eth", "usdt_trx", "usdt_omni", "usdt_avaxc"],
}


def positive_number(value: object) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    if not number.is_finite() or number <= 0:
        return None
    return number


def decision(
    source: dict,
    action: str,
    canonical_asset: str,
    method: str,
    eligible: bool,
    status: str,
    reason_code: str,
    rationale: str,
    evidence_url: str,
) -> dict:
    return {
        "identifier": source["asset"],
        "full_name": source.get("full_name", ""),
        "recommended_action": action,
        "canonical_asset": canonical_asset,
        "canonical_method": method,
        "confirmed_rank_eligible": eligible,
        "decision_status": status,
        "reason_code": reason_code,
        "rationale": rationale,
        "evidence_url": evidence_url,
        "first_usable_date": source.get("first_usable_date", ""),
        "last_usable_date": source.get("last_usable_date", ""),
        "catalog_price_max_date": source.get("catalog_price_max_date", ""),
        "catalog_market_cap_max_date": source.get("catalog_market_cap_max_date", ""),
        "coverage_freshness_class": source.get("coverage_freshness_class", ""),
    }


def build_identifier_decisions(asset_rows: list[dict]) -> list[dict]:
    sum_member_to_parent = {
        identifier: canonical
        for canonical, identifiers in SUM_COMPONENT_GROUPS.items()
        for identifier in identifiers
    }
    switch_member_to_parent = {
        identifier: canonical
        for canonical, rule in SWITCH_GROUPS.items()
        for identifier in rule["identifiers"]
    }
    rows: list[dict] = []
    for source in sorted(asset_rows, key=lambda row: row["asset"]):
        identifier = source["asset"]
        if identifier in STABLECOIN_IDENTIFIERS:
            row = decision(
                source,
                "EXCLUDE",
                identifier,
                "exclude",
                False,
                "frozen_policy",
                "exclude_stablecoin",
                "Pegged or yield-bearing stable-value assets are outside the non-pegged herding universe.",
                COIN_METRICS_NAMING_URL,
            )
        elif identifier in COMMODITY_BACKED_IDENTIFIERS:
            row = decision(
                source,
                "EXCLUDE",
                identifier,
                "exclude",
                False,
                "frozen_policy",
                "exclude_commodity_backed",
                "Commodity-backed tokens inherit an external commodity anchor rather than standalone crypto price discovery.",
                COIN_METRICS_NAMING_URL,
            )
        elif identifier in TOKENIZED_FUND_IDENTIFIERS:
            row = decision(
                source,
                "EXCLUDE",
                identifier,
                "exclude",
                False,
                "frozen_policy",
                "exclude_tokenized_fund",
                "Tokenized investment funds are claims on off-chain securities and are outside the crypto-asset universe.",
                COIN_METRICS_NAMING_URL,
            )
        elif identifier in WRAPPED_CLAIM_IDENTIFIERS:
            row = decision(
                source,
                "EXCLUDE",
                identifier,
                "exclude",
                False,
                "confirmed",
                "exclude_wrapped_claim",
                "Wrapped or custodied claims duplicate the price exposure and part of the supply value of an underlying asset.",
                COIN_METRICS_NAMING_URL,
            )
        elif identifier in EXACT_DUPLICATE_COMPONENTS:
            row = decision(
                source,
                "EXCLUDE",
                EXACT_DUPLICATE_COMPONENTS[identifier],
                "prefer_parent_identifier",
                False,
                "confirmed",
                "exclude_exact_duplicate_component",
                "The project-level parent is retained; the component has identical daily price and market cap over overlap.",
                COIN_METRICS_NAMING_URL,
            )
        elif identifier in sum_member_to_parent:
            canonical = sum_member_to_parent[identifier]
            row = decision(
                source,
                "MERGE",
                canonical,
                "sum_components",
                True,
                "confirmed",
                "merge_network_components",
                "Same economic token is distributed across network ledgers; component market caps are summed once.",
                AVALANCHE_URL if canonical == "avax" else LEO_URL,
            )
        elif identifier in switch_member_to_parent:
            canonical = switch_member_to_parent[identifier]
            row = decision(
                source,
                "MERGE",
                canonical,
                "switch_predecessor_successor",
                True,
                "confirmed",
                "merge_token_migration",
                "Predecessor and successor represent one economic lineage; use one side of the documented switch date.",
                AAVE_MIGRATION_URL if canonical == "aave" else POLYGON_MIGRATION_URL,
            )
        elif identifier in REVIEW_MIGRATION_FRAGMENTS:
            row = decision(
                source,
                "MERGE",
                REVIEW_MIGRATION_FRAGMENTS[identifier],
                "migration_fragment_pending_cutoff",
                False,
                "review_required",
                "review_legacy_network_fragment",
                "Network-specific predecessor may not represent the full native asset after migration; cutoff and successor coverage are unresolved.",
                COIN_METRICS_NAMING_URL,
            )
        else:
            row = decision(
                source,
                "KEEP",
                identifier,
                "direct",
                True,
                "confirmed",
                "keep_distinct_economic_asset",
                "No duplicate, peg, wrapper, fund, or unresolved migration rule was identified.",
                COIN_METRICS_NAMING_URL,
            )
        rows.append(row)
    return rows


def canonical_market_caps_for_date(
    observations: list[dict],
    decisions: list[dict],
    target_date: str,
    include_review: bool,
) -> dict[str, dict]:
    decisions_by_identifier = {row["identifier"]: row for row in decisions}
    valid_rows: dict[str, dict] = {}
    for row in observations:
        if row.get("date") != target_date:
            continue
        cap = positive_number(row.get("CapMrktCurUSD"))
        price = positive_number(row.get("PriceUSD"))
        if cap is None or price is None or row.get("asset") not in decisions_by_identifier:
            continue
        valid_rows[row["asset"]] = {**row, "_market_cap": cap}

    result: dict[str, dict] = {}
    for identifier, row in valid_rows.items():
        rule = decisions_by_identifier[identifier]
        if rule["recommended_action"] == "EXCLUDE":
            continue
        if rule["decision_status"] == "review_required" and not include_review:
            continue
        if rule["canonical_method"] == "direct":
            result[rule["canonical_asset"]] = {
                "market_cap_usd": row["_market_cap"],
                "source_identifiers": identifier,
                "decision_status": rule["decision_status"],
            }
        elif rule["canonical_method"] == "migration_fragment_pending_cutoff":
            result[rule["canonical_asset"]] = {
                "market_cap_usd": row["_market_cap"],
                "source_identifiers": identifier,
                "decision_status": "review_required",
            }

    for canonical, identifiers in SUM_COMPONENT_GROUPS.items():
        components = [
            (identifier, valid_rows[identifier]["_market_cap"])
            for identifier in sorted(identifiers)
            if identifier in valid_rows
        ]
        if components:
            result[canonical] = {
                "market_cap_usd": sum(value for _, value in components),
                "source_identifiers": "|".join(identifier for identifier, _ in components),
                "decision_status": "confirmed",
            }

    for canonical, switch_rule in SWITCH_GROUPS.items():
        selected_identifier = (
            switch_rule["successor"]
            if target_date >= switch_rule["switch_date"]
            else switch_rule["predecessor"]
        )
        if selected_identifier in valid_rows:
            result[canonical] = {
                "market_cap_usd": valid_rows[selected_identifier]["_market_cap"],
                "source_identifiers": selected_identifier,
                "decision_status": "confirmed",
            }
    return result


def month_ends(start_date: str, latest_date: str) -> list[str]:
    start = date.fromisoformat(start_date)
    latest = date.fromisoformat(latest_date)
    year, month = start.year, start.month
    result: list[str] = []
    while True:
        candidate = date(year, month, calendar.monthrange(year, month)[1])
        if candidate > latest:
            break
        result.append(candidate.isoformat())
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
    return result


def next_month_label(month_end: str) -> str:
    current = date.fromisoformat(month_end)
    if current.month == 12:
        return f"{current.year + 1:04d}-01"
    return f"{current.year:04d}-{current.month + 1:02d}"


def build_monthly_universe_audit(
    observations: list[dict],
    decisions: list[dict],
    start_date: str,
    latest_date: str,
    universe_sizes: tuple[int, ...] = (30, 50),
) -> tuple[list[dict], list[dict], list[dict]]:
    coverage_rows: list[dict] = []
    membership_rows: list[dict] = []
    cap_rows: list[dict] = []
    for formation_date in month_ends(start_date, latest_date):
        confirmed = canonical_market_caps_for_date(
            observations, decisions, formation_date, include_review=False
        )
        review_inclusive = canonical_market_caps_for_date(
            observations, decisions, formation_date, include_review=True
        )
        coverage = {
            "formation_month_end": formation_date,
            "next_sample_month": next_month_label(formation_date),
            "confirmed_rank_eligible_count": len(confirmed),
            "review_inclusive_count": len(review_inclusive),
            "unresolved_migration_increment": len(review_inclusive) - len(confirmed),
            "point_in_time_rule": "formation month-end market cap selects next month",
        }
        confirmed_ranked = sorted(
            confirmed.items(),
            key=lambda item: (-item[1]["market_cap_usd"], item[0]),
        )
        review_ranked = sorted(
            review_inclusive.items(),
            key=lambda item: (-item[1]["market_cap_usd"], item[0]),
        )
        for size in universe_sizes:
            coverage[f"supports_confirmed_top_{size}"] = len(confirmed) >= size
            coverage[f"supports_review_inclusive_top_{size}"] = len(review_inclusive) >= size
            confirmed_top = {
                canonical for canonical, _ in confirmed_ranked[:size]
            } if len(confirmed_ranked) >= size else set()
            inclusive_top_rows = (
                review_ranked[:size] if len(review_ranked) >= size else []
            )
            inclusive_top = {canonical for canonical, _ in inclusive_top_rows}
            coverage[f"review_assets_in_inclusive_top_{size}"] = sum(
                values["decision_status"] == "review_required"
                for _, values in inclusive_top_rows
            )
            coverage[f"confirmed_vs_review_inclusive_top_{size}_overlap"] = len(
                confirmed_top & inclusive_top
            )
            coverage[f"top_{size}_membership_stable_to_review"] = (
                bool(confirmed_top)
                and bool(inclusive_top)
                and confirmed_top == inclusive_top
            )
        coverage_rows.append(coverage)

        ranked = confirmed_ranked
        for rank, (canonical, values) in enumerate(ranked, start=1):
            cap_rows.append(
                {
                    "formation_month_end": formation_date,
                    "next_sample_month": next_month_label(formation_date),
                    "rank": rank,
                    "canonical_asset": canonical,
                    **values,
                }
            )
        for size in universe_sizes:
            if len(ranked) < size:
                continue
            for rank, (canonical, values) in enumerate(ranked[:size], start=1):
                membership_rows.append(
                    {
                        "formation_month_end": formation_date,
                        "next_sample_month": next_month_label(formation_date),
                        "universe_size": size,
                        "rank": rank,
                        "canonical_asset": canonical,
                        **values,
                    }
                )
    return coverage_rows, membership_rows, cap_rows


def pair_relationship_evidence(
    observations: list[dict],
    group: str,
    asset_a: str,
    asset_b: str,
) -> dict:
    by_asset: dict[str, dict[str, tuple[Decimal, Decimal]]] = defaultdict(dict)
    for row in observations:
        if row.get("asset") not in {asset_a, asset_b}:
            continue
        price = positive_number(row.get("PriceUSD"))
        cap = positive_number(row.get("CapMrktCurUSD"))
        if price is not None and cap is not None:
            by_asset[row["asset"]][row["date"]] = (price, cap)
    dates = sorted(set(by_asset[asset_a]) & set(by_asset[asset_b]))
    if not dates:
        return {
            "group": group,
            "asset_a": asset_a,
            "asset_b": asset_b,
            "overlap_observation_count": 0,
            "first_overlap_date": "",
            "last_overlap_date": "",
            "price_exact_match_rate": "",
            "price_median_ratio_a_to_b": "",
            "market_cap_exact_match_rate": "",
            "market_cap_median_ratio_a_to_b": "",
        }
    price_ratios = [by_asset[asset_a][day][0] / by_asset[asset_b][day][0] for day in dates]
    cap_ratios = [by_asset[asset_a][day][1] / by_asset[asset_b][day][1] for day in dates]
    return {
        "group": group,
        "asset_a": asset_a,
        "asset_b": asset_b,
        "overlap_observation_count": len(dates),
        "first_overlap_date": dates[0],
        "last_overlap_date": dates[-1],
        "price_exact_match_rate": sum(abs(value - 1) < 1e-10 for value in price_ratios)
        / len(price_ratios),
        "price_median_ratio_a_to_b": statistics.median(price_ratios),
        "market_cap_exact_match_rate": sum(abs(value - 1) < 1e-10 for value in cap_ratios)
        / len(cap_ratios),
        "market_cap_median_ratio_a_to_b": statistics.median(cap_ratios),
    }


def write_csv(path: Path, rows: list[dict]) -> None:
    fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def canonical_summary(decisions: list[dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in decisions:
        if row["recommended_action"] != "EXCLUDE":
            grouped[row["canonical_asset"]].append(row)
    result: list[dict] = []
    for canonical, rows in sorted(grouped.items()):
        statuses = sorted({row["decision_status"] for row in rows})
        methods = sorted({row["canonical_method"] for row in rows})
        price_max_date = max(
            (row["catalog_price_max_date"] for row in rows if row["catalog_price_max_date"]),
            default="",
        )
        market_cap_max_date = max(
            (
                row["catalog_market_cap_max_date"]
                for row in rows
                if row["catalog_market_cap_max_date"]
            ),
            default="",
        )
        result.append(
            {
                "canonical_asset": canonical,
                "source_identifiers": "|".join(sorted(row["identifier"] for row in rows)),
                "source_identifier_count": len(rows),
                "canonical_methods": "|".join(methods),
                "confirmed_rank_eligible": all(row["confirmed_rank_eligible"] for row in rows),
                "decision_status": "|".join(statuses),
                "first_source_usable_date": min(
                    row["first_usable_date"] for row in rows if row["first_usable_date"]
                ),
                "last_source_usable_date": max(
                    row["last_usable_date"] for row in rows if row["last_usable_date"]
                ),
                "catalog_price_max_date": price_max_date,
                "catalog_market_cap_max_date": market_cap_max_date,
                "price_continues_after_market_cap": (
                    bool(price_max_date)
                    and bool(market_cap_max_date)
                    and price_max_date > market_cap_max_date
                ),
            }
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--crypto-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="Directory containing the prior Community coverage audit.",
    )
    args = parser.parse_args()
    crypto_dir = args.crypto_dir.resolve()
    script_dir = Path(__file__).resolve().parent
    if crypto_dir != script_dir:
        raise SystemExit(f"Refusing to write outside {script_dir}")
    normalized_coverage_dir = crypto_dir / "data" / "02_normalized_coverage"
    universe_governance_dir = crypto_dir / "data" / "03_universe_governance"
    monthly_universe_dir = crypto_dir / "data" / "04_monthly_universe"
    audit_docs_dir = crypto_dir / "docs" / "audits"
    reproduce_docs_dir = crypto_dir / "docs" / "reproduce"
    universe_governance_dir.mkdir(parents=True, exist_ok=True)
    monthly_universe_dir.mkdir(parents=True, exist_ok=True)
    audit_docs_dir.mkdir(parents=True, exist_ok=True)
    reproduce_docs_dir.mkdir(parents=True, exist_ok=True)

    with (normalized_coverage_dir / "target_asset_coverage.csv").open(newline="", encoding="utf-8") as handle:
        asset_rows = [
            row
            for row in csv.DictReader(handle)
            if row["catalog_has_price_1d"] == "True"
            and row["catalog_has_market_cap_1d"] == "True"
        ]
    if len(asset_rows) != 135:
        raise ValueError(f"Expected exactly 135 target identifiers, found {len(asset_rows)}")

    with (normalized_coverage_dir / "target_daily_observations.csv").open(newline="", encoding="utf-8") as handle:
        observations = list(csv.DictReader(handle))

    decisions = build_identifier_decisions(asset_rows)
    if len(decisions) != 135 or len({row["identifier"] for row in decisions}) != 135:
        raise ValueError("Identifier decisions are not one-to-one with the 135 input identifiers")
    if {row["recommended_action"] for row in decisions} - {"KEEP", "EXCLUDE", "MERGE"}:
        raise ValueError("Unexpected recommended action")

    coverage, membership, canonical_caps = build_monthly_universe_audit(
        observations,
        decisions,
        start_date="2018-01-01",
        latest_date="2026-07-28",
    )
    relationship_rows: list[dict] = []
    for group, identifiers in RELATIONSHIP_GROUPS.items():
        for index, asset_a in enumerate(identifiers):
            for asset_b in identifiers[index + 1 :]:
                relationship_rows.append(
                    pair_relationship_evidence(observations, group, asset_a, asset_b)
                )

    review_rows = [row for row in decisions if row["decision_status"] == "review_required"]
    action_counts = Counter(row["recommended_action"] for row in decisions)
    reason_counts = Counter(row["reason_code"] for row in decisions)
    canonical_rows = canonical_summary(decisions)
    stale_coverage_rows = [
        {
            **row,
            "review_reason": "Confirmed canonical coverage ends before final completed month; lifecycle is not inferred.",
        }
        for row in canonical_rows
        if str(row["confirmed_rank_eligible"]).lower() == "true"
        and row["last_source_usable_date"] < "2026-06-30"
    ]
    market_cap_gap_rows = [
        row for row in stale_coverage_rows if row["price_continues_after_market_cap"]
    ]
    confirmed_canonical_count = sum(
        str(row["confirmed_rank_eligible"]).lower() == "true" for row in canonical_rows
    )
    coverage_30 = sum(row["supports_confirmed_top_30"] for row in coverage)
    coverage_50 = sum(row["supports_confirmed_top_50"] for row in coverage)
    first_30 = next(
        (row["formation_month_end"] for row in coverage if row["supports_confirmed_top_30"]),
        "",
    )
    first_50 = next(
        (row["formation_month_end"] for row in coverage if row["supports_confirmed_top_50"]),
        "",
    )
    top30_review_affected = sum(
        not row["top_30_membership_stable_to_review"] for row in coverage
    )
    top50_review_affected = sum(
        not row["top_50_membership_stable_to_review"] for row in coverage
    )

    write_csv(universe_governance_dir / "universe_identifier_audit.csv", decisions)
    write_csv(universe_governance_dir / "canonical_universe_audit.csv", canonical_rows)
    write_csv(universe_governance_dir / "universe_review_required.csv", review_rows)
    write_csv(universe_governance_dir / "universe_stale_coverage_review.csv", stale_coverage_rows)
    write_csv(universe_governance_dir / "universe_relationship_evidence.csv", relationship_rows)
    write_csv(monthly_universe_dir / "monthly_clean_universe_coverage_2018_2026.csv", coverage)
    write_csv(monthly_universe_dir / "monthly_canonical_market_caps_2018_2026.csv", canonical_caps)
    write_csv(monthly_universe_dir / "monthly_top30_top50_membership_2018_2026.csv", membership)

    summary_rows = [
        {"section": "input", "metric": "input_identifier_count", "value": 135, "note": "Both PriceUSD and CapMrktCurUSD"},
        {"section": "decision", "metric": "keep_identifier_count", "value": action_counts["KEEP"], "note": ""},
        {"section": "decision", "metric": "exclude_identifier_count", "value": action_counts["EXCLUDE"], "note": ""},
        {"section": "decision", "metric": "merge_identifier_count", "value": action_counts["MERGE"], "note": ""},
        {"section": "decision", "metric": "review_required_identifier_count", "value": len(review_rows), "note": "Not admitted to confirmed-clean ranking"},
        {"section": "canonical", "metric": "nonexcluded_canonical_asset_count", "value": len(canonical_rows), "note": "Includes review-required lineages"},
        {"section": "canonical", "metric": "confirmed_rank_eligible_canonical_count", "value": confirmed_canonical_count, "note": "Maximum possible, not every month"},
        {"section": "monthly", "metric": "completed_month_end_count", "value": len(coverage), "note": "2018-01-31 through 2026-06-30"},
        {"section": "monthly", "metric": "months_supporting_confirmed_top30", "value": coverage_30, "note": f"rate={coverage_30 / len(coverage):.6f}"},
        {"section": "monthly", "metric": "months_supporting_confirmed_top50", "value": coverage_50, "note": f"rate={coverage_50 / len(coverage):.6f}"},
        {"section": "monthly", "metric": "first_month_end_supporting_confirmed_top30", "value": first_30, "note": "Selects next month"},
        {"section": "monthly", "metric": "first_month_end_supporting_confirmed_top50", "value": first_50, "note": "Selects next month"},
        {"section": "sensitivity", "metric": "months_top30_membership_not_stable_to_review", "value": top30_review_affected, "note": "Unresolved migrations can change membership or make comparison incomplete"},
        {"section": "sensitivity", "metric": "months_top50_membership_not_stable_to_review", "value": top50_review_affected, "note": "Includes months where confirmed Top50 is unavailable"},
        {"section": "coverage", "metric": "confirmed_canonical_assets_ending_before_final_month", "value": len(stale_coverage_rows), "note": "May be inactive, delisted, migrated, or a coverage gap"},
        {"section": "coverage", "metric": "price_continues_after_market_cap_stops", "value": len(market_cap_gap_rows), "note": "Direct evidence of target market-cap coverage gaps"},
    ]
    for reason_code, count in sorted(reason_counts.items()):
        summary_rows.append(
            {"section": "reason", "metric": reason_code, "value": count, "note": ""}
        )
    write_csv(universe_governance_dir / "universe_audit_summary.csv", summary_rows)

    report = f"""# Coin Metrics 135 identifiers Universe Audit

研究范围：2018–2026；动态 Top 30 为主、Top 50 为 robustness。
本阶段只处理 identifier identity、研究资格与月末市值排序可构建性；未计算收益、Rm、CSAD 或 Eq.3。

## 决策结果

- 输入 identifiers：135
- `KEEP`：{action_counts["KEEP"]}
- `EXCLUDE`：{action_counts["EXCLUDE"]}
- `MERGE`：{action_counts["MERGE"]}
- 需要后续人工确认的迁移 fragments：{len(review_rows)}
- 非排除 canonical economic assets：{len(canonical_rows)}
- confirmed-clean ranking 最多可用 canonical assets：{confirmed_canonical_count}

主 universe 假设为非锚定、非重复计数的 economic crypto assets。因此 stablecoins、commodity-backed tokens、wrapped claims、yield-bearing stable claims 和 tokenized funds 被建议排除。这是 research-universe policy，不是 Coin Metrics 数据错误。

## 高置信度合并

- AVAX：`avaxc + avaxp + avaxx`，三条链使用同一 AVAX 价格，市值 components 相加。
- LEO：`leo_eos + leo_eth`，同一可转换经济 token 的多链 supply 相加。
- AAVE：2020-10-10 前使用 `lend`，当日及以后使用 `aave`；不在重叠期相加。
- Polygon：2024-09-04 前使用 `matic_eth`，当日及以后使用 `pol_eth`；不在重叠期相加。
- `bnb_eth` 与 `flow_native` 分别相对 parent `bnb` / `flow` 在重叠期价格和市值完全一致，因此只保留 parent。

Coin Metrics 将无 suffix ticker 定义为 project level、带 network suffix 的 ticker 定义为 network level；可聚合数据应优先使用 project-level parent。具体数值关系见 `data/03_universe_governance/universe_relationship_evidence.csv`。

## 尚未自动纳入的迁移 fragments

{", ".join(row["identifier"] for row in review_rows)}

这些 identifiers 的名称表明它们是 Ethereum predecessor/network fragments，但 Community target catalog 没有完整 native successor `CapMrktCurUSD`。在迁移 cutoff 和 successor coverage 未逐项确认前，它们只进入 review-inclusive 上界，不进入 confirmed-clean Top 30/50。

## 2018–2026 可构建性

- 已完成 formation month-ends：{len(coverage)}
- confirmed-clean universe 支持 Top 30：{coverage_30} 个月（{coverage_30 / len(coverage):.2%}），首次为 `{first_30 or "从未达到"}`
- confirmed-clean universe 支持 Top 50：{coverage_50} 个月（{coverage_50 / len(coverage):.2%}），首次为 `{first_50 or "从未达到"}`
- Top 30 membership 对 unresolved migration review 不稳定：{top30_review_affected} 个月
- Top 50 membership 对 unresolved migration review 不稳定或 confirmed 样本不足：{top50_review_affected} 个月
- confirmed canonical coverage 在最终完整月前终止：{len(stale_coverage_rows)} 个；这不能自动解释为 inactive/delisted
- 其中价格继续更新、但市值提前停止：{len(market_cap_gap_rows)} 个，属于直接可见的 market-cap coverage gaps

每个 formation month-end 的市值只决定下一个月样本。Membership 文件只在当月 confirmed-clean 候选数达到 30 或 50 时写出完整排序；不足时不会伪造或缩小 Top N。

## 输出

- `data/03_universe_governance/universe_identifier_audit.csv`：135 行 KEEP/EXCLUDE/MERGE 决策
- `data/03_universe_governance/canonical_universe_audit.csv`：canonical economic asset 映射
- `data/03_universe_governance/universe_review_required.csv`：待确认迁移 fragments
- `data/03_universe_governance/universe_stale_coverage_review.csv`：提前停止覆盖的 confirmed canonical assets
- `data/03_universe_governance/universe_relationship_evidence.csv`：重叠期价格/市值关系
- `data/04_monthly_universe/monthly_clean_universe_coverage_2018_2026.csv`：月末 Top 30/50 可构建性
- `data/04_monthly_universe/monthly_canonical_market_caps_2018_2026.csv`：仅月末 canonical market caps 和 ranks
- `data/04_monthly_universe/monthly_top30_top50_membership_2018_2026.csv`：完整月份的 lagged membership
"""
    (audit_docs_dir / "coinmetrics_universe_audit_2018_2026.md").write_text(
        report, encoding="utf-8"
    )
    reproduce = """# Reproduce the 2018–2026 universe audit

From the repository root:

```sh
python3 -B crypto_herding/audit_coinmetrics_universe.py --crypto-dir crypto_herding
python3 -B -m unittest crypto_herding/tests/test_audit_coinmetrics_universe.py
```

Inputs are the cached Community coverage audit files in `crypto_herding/data/02_normalized_coverage/`. This command does not call the API and ends after the universe audit.
"""
    (reproduce_docs_dir / "UNIVERSE_REPRODUCE.md").write_text(
        reproduce, encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "identifiers": len(decisions),
                "actions": dict(action_counts),
                "review_required": len(review_rows),
                "confirmed_canonical_assets": confirmed_canonical_count,
                "months_top30": coverage_30,
                "months_top50": coverage_50,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
