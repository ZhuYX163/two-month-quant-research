#!/usr/bin/env python3
"""Audit daily PriceUSD usability for frozen lagged Top 30/50 memberships."""

from __future__ import annotations

import argparse
import calendar
import csv
import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from audit_coinmetrics_universe import SUM_COMPONENT_GROUPS, SWITCH_GROUPS


# Preserved in the raw API cache. Both LEO components contain the same impossible
# one-day price/cap spike and revert the following day; no replacement is synthesized.
KNOWN_SOURCE_PRICE_ANOMALIES = {
    ("leo_eos", "2026-06-25"),
    ("leo_eth", "2026-06-25"),
}


def positive_decimal(value: object) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    if not number.is_finite() or number <= 0:
        return None
    return number


def decimal_text(value: Decimal | None) -> str:
    return "" if value is None else str(value)


def build_canonical_daily_prices(
    observations: list[dict], decisions: list[dict]
) -> list[dict]:
    rules = {row["identifier"]: row for row in decisions}
    by_date_asset: dict[tuple[str, str], Decimal | None] = {}
    for row in observations:
        identifier = row.get("asset", "")
        if identifier in rules:
            by_date_asset[(row["date"], identifier)] = positive_decimal(row.get("PriceUSD"))

    output: list[dict] = []
    direct_rules = [
        row
        for row in decisions
        if row["recommended_action"] != "EXCLUDE"
        and row["decision_status"] != "review_required"
        and row["canonical_method"] == "direct"
    ]
    dates_by_asset: dict[str, set[str]] = defaultdict(set)
    for day, identifier in by_date_asset:
        dates_by_asset[identifier].add(day)

    for rule in direct_rules:
        identifier = rule["identifier"]
        for day in dates_by_asset[identifier]:
            known_anomaly = (identifier, day) in KNOWN_SOURCE_PRICE_ANOMALIES
            price = None if known_anomaly else by_date_asset[(day, identifier)]
            output.append(
                {
                    "canonical_asset": rule["canonical_asset"],
                    "date": day,
                    "PriceUSD": decimal_text(price),
                    "price_usable": price is not None,
                    "price_issue": "" if price is not None else (
                        "known_source_anomaly" if known_anomaly else "missing_or_nonpositive_price"
                    ),
                    "source_identifiers": identifier,
                    "canonical_method": "direct",
                    "transition_day": False,
                }
            )

    for canonical, identifiers in SUM_COMPONENT_GROUPS.items():
        eligible_identifiers = {
            identifier
            for identifier in identifiers
            if identifier in rules and rules[identifier]["decision_status"] != "review_required"
        }
        days = sorted(
            {
                day
                for day, identifier in by_date_asset
                if identifier in eligible_identifiers
            }
        )
        for day in days:
            present_identifiers = [
                identifier
                for identifier in sorted(eligible_identifiers)
                if (day, identifier) in by_date_asset
            ]
            known_anomaly = any(
                (identifier, day) in KNOWN_SOURCE_PRICE_ANOMALIES
                for identifier in present_identifiers
            )
            available = [
                (identifier, by_date_asset[(day, identifier)])
                for identifier in sorted(eligible_identifiers)
                if by_date_asset.get((day, identifier)) is not None
                and (identifier, day) not in KNOWN_SOURCE_PRICE_ANOMALIES
            ]
            values = {value for _, value in available}
            usable = not known_anomaly and bool(available) and len(values) == 1
            price = available[0][1] if usable else None
            if usable:
                issue = ""
            elif known_anomaly:
                issue = "known_source_anomaly"
            elif len(values) > 1:
                issue = "component_price_conflict"
            else:
                issue = "missing_or_nonpositive_price"
            output.append(
                {
                    "canonical_asset": canonical,
                    "date": day,
                    "PriceUSD": decimal_text(price),
                    "price_usable": usable,
                    "price_issue": issue,
                    "source_identifiers": "|".join(present_identifiers),
                    "canonical_method": "component_price_equality",
                    "transition_day": False,
                }
            )

    for canonical, switch in SWITCH_GROUPS.items():
        identifiers = {switch["predecessor"], switch["successor"]}
        if not identifiers & set(rules):
            continue
        days = sorted(
            {day for day, identifier in by_date_asset if identifier in identifiers}
        )
        for day in days:
            selected = switch["successor"] if day >= switch["switch_date"] else switch["predecessor"]
            if (day, selected) not in by_date_asset:
                continue
            known_anomaly = (selected, day) in KNOWN_SOURCE_PRICE_ANOMALIES
            price = None if known_anomaly else by_date_asset[(day, selected)]
            output.append(
                {
                    "canonical_asset": canonical,
                    "date": day,
                    "PriceUSD": decimal_text(price),
                    "price_usable": price is not None,
                    "price_issue": "" if price is not None else (
                        "known_source_anomaly" if known_anomaly else "missing_or_nonpositive_price"
                    ),
                    "source_identifiers": selected,
                    "canonical_method": "switch_predecessor_successor",
                    "transition_day": day == switch["switch_date"],
                }
            )

    output.sort(key=lambda row: (row["canonical_asset"], row["date"]))
    keys = [(row["canonical_asset"], row["date"]) for row in output]
    if len(keys) != len(set(keys)):
        raise ValueError("Canonical price output has duplicate asset-date keys")
    return output


def month_dates(month_label: str, latest_date: str) -> list[str]:
    year, month = map(int, month_label.split("-"))
    start = date(year, month, 1)
    end = date(year, month, calendar.monthrange(year, month)[1])
    latest = date.fromisoformat(latest_date)
    if start > latest:
        return []
    end = min(end, latest)
    return [
        (start + timedelta(days=offset)).isoformat()
        for offset in range((end - start).days + 1)
    ]


def build_member_availability(
    canonical_prices: list[dict], membership: list[dict], latest_date: str
) -> list[dict]:
    price_lookup = {
        (row["canonical_asset"], row["date"]): row for row in canonical_prices
    }
    output: list[dict] = []
    for member in membership:
        sample_month = member["next_sample_month"]
        year, month = map(int, sample_month.split("-"))
        month_end = date(year, month, calendar.monthrange(year, month)[1])
        complete = month_end <= date.fromisoformat(latest_date)
        for day in month_dates(sample_month, latest_date):
            prior_day = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
            current = price_lookup.get((member["canonical_asset"], day))
            prior = price_lookup.get((member["canonical_asset"], prior_day))
            current_usable = bool(current and current["price_usable"])
            prior_usable = bool(prior and prior["price_usable"])
            transition = bool(current and current["transition_day"])
            if transition:
                reason = "migration_transition_day"
            elif not current_usable:
                reason = "missing_current_price"
            elif not prior_usable:
                reason = "missing_prior_price"
            else:
                reason = ""
            output.append(
                {
                    "date": day,
                    "sample_month": sample_month,
                    "formation_month_end": member["formation_month_end"],
                    "universe_size": int(member["universe_size"]),
                    "rank": int(member["rank"]),
                    "canonical_asset": member["canonical_asset"],
                    "PriceUSD": current["PriceUSD"] if current else "",
                    "prior_date": prior_day,
                    "prior_PriceUSD": prior["PriceUSD"] if prior else "",
                    "price_usable": current_usable,
                    "prior_price_usable": prior_usable,
                    "transition_day": transition,
                    "return_usable": not reason,
                    "unusable_reason": reason,
                    "source_identifiers": current["source_identifiers"] if current else "",
                    "canonical_method": current["canonical_method"] if current else "",
                    "sample_month_complete": complete,
                }
            )
    output.sort(key=lambda row: (row["date"], row["universe_size"], row["rank"]))
    keys = [(row["date"], row["universe_size"], row["canonical_asset"]) for row in output]
    if len(keys) != len(set(keys)):
        raise ValueError("Member availability output has duplicate date-universe-asset keys")
    return output


def daily_coverage(rows: list[dict]) -> list[dict]:
    grouped: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for row in rows:
        grouped[(row["date"], row["universe_size"])].append(row)
    output = []
    for (day, size), members in sorted(grouped.items()):
        price_count = sum(row["price_usable"] for row in members)
        return_count = sum(row["return_usable"] for row in members)
        output.append(
            {
                "date": day,
                "sample_month": members[0]["sample_month"],
                "formation_month_end": members[0]["formation_month_end"],
                "universe_size": size,
                "expected_asset_count": size,
                "observed_member_count": len(members),
                "price_usable_count": price_count,
                "return_usable_count": return_count,
                "missing_price_count": size - price_count,
                "unusable_return_count": size - return_count,
                "complete_price_panel": len(members) == size and price_count == size,
                "complete_return_panel": len(members) == size and return_count == size,
                "sample_month_complete": members[0]["sample_month_complete"],
            }
        )
    return output


def asset_coverage(rows: list[dict]) -> list[dict]:
    grouped: dict[tuple[int, str], list[dict]] = defaultdict(list)
    for row in rows:
        grouped[(row["universe_size"], row["canonical_asset"])].append(row)
    output = []
    for (size, asset), members in sorted(grouped.items()):
        price_count = sum(row["price_usable"] for row in members)
        return_count = sum(row["return_usable"] for row in members)
        reasons = Counter(row["unusable_reason"] for row in members if row["unusable_reason"])
        output.append(
            {
                "universe_size": size,
                "canonical_asset": asset,
                "membership_day_count": len(members),
                "price_usable_day_count": price_count,
                "price_usable_rate": price_count / len(members),
                "return_usable_day_count": return_count,
                "return_usable_rate": return_count / len(members),
                "missing_current_price_days": reasons["missing_current_price"],
                "missing_prior_price_days": reasons["missing_prior_price"],
                "migration_transition_days": reasons["migration_transition_day"],
            }
        )
    return output


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError(f"Refusing to write empty output: {path}")
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crypto-dir", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    crypto_dir = args.crypto_dir.resolve()
    if crypto_dir != Path(__file__).resolve().parent:
        raise SystemExit(f"Refusing to write outside {Path(__file__).resolve().parent}")

    with (crypto_dir / "data/02_normalized_coverage/target_daily_observations.csv").open(newline="", encoding="utf-8") as handle:
        observations = [row for row in csv.DictReader(handle) if row["date"] >= "2018-01-01"]
    with (crypto_dir / "data/03_universe_governance/universe_identifier_audit.csv").open(newline="", encoding="utf-8") as handle:
        decisions = list(csv.DictReader(handle))
    with (crypto_dir / "data/04_monthly_universe/monthly_top30_top50_membership_2018_2026.csv").open(newline="", encoding="utf-8") as handle:
        membership = list(csv.DictReader(handle))

    latest_date = max(row["date"] for row in observations)
    canonical = build_canonical_daily_prices(observations, decisions)
    member_rows = build_member_availability(canonical, membership, latest_date)
    daily_rows = daily_coverage(member_rows)
    asset_rows = asset_coverage(member_rows)

    canonical_duplicate_keys = len(canonical) - len(
        {(row["canonical_asset"], row["date"]) for row in canonical}
    )
    member_duplicate_keys = len(member_rows) - len(
        {(row["date"], row["universe_size"], row["canonical_asset"]) for row in member_rows}
    )
    daily_duplicate_keys = len(daily_rows) - len(
        {(row["date"], row["universe_size"]) for row in daily_rows}
    )
    canonical_nonpositive_prices = sum(
        bool(row["PriceUSD"]) and positive_decimal(row["PriceUSD"]) is None
        for row in canonical
    )
    date_order_violations = sum(
        (canonical[index]["canonical_asset"], canonical[index]["date"])
        > (canonical[index + 1]["canonical_asset"], canonical[index + 1]["date"])
        for index in range(len(canonical) - 1)
    )
    member_count_mismatches = sum(
        row["observed_member_count"] != row["expected_asset_count"] for row in daily_rows
    )

    output_dir = crypto_dir / "data/05_daily_model_input"
    audit_docs_dir = crypto_dir / "docs/audits"
    reproduce_docs_dir = crypto_dir / "docs/reproduce"
    output_dir.mkdir(parents=True, exist_ok=True)
    audit_docs_dir.mkdir(parents=True, exist_ok=True)
    reproduce_docs_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "canonical_daily_prices_2018_2026.csv", canonical)
    write_csv(output_dir / "daily_top30_top50_member_availability_2018_2026.csv", member_rows)
    write_csv(output_dir / "daily_top30_top50_price_coverage_2018_2026.csv", daily_rows)
    write_csv(output_dir / "topn_asset_price_coverage_2018_2026.csv", asset_rows)

    completed = [row for row in daily_rows if row["sample_month_complete"]]
    conflicts = sum(row["price_issue"] == "component_price_conflict" for row in canonical)
    known_source_anomalies = sum(
        row["price_issue"] == "known_source_anomaly" for row in canonical
    )
    summary_rows = [
        {"metric": "cached_api_latest_date", "value": latest_date, "note": "UTC daily observations"},
        {"metric": "canonical_asset_date_rows", "value": len(canonical), "note": "No returns calculated"},
        {"metric": "component_price_conflict_rows", "value": conflicts, "note": "No averaging or substitution"},
        {"metric": "known_source_anomaly_rows", "value": known_source_anomalies, "note": "LEO 2026-06-25 preserved in raw cache; no replacement synthesized"},
        {"metric": "member_date_rows", "value": len(member_rows), "note": "Fixed lagged monthly membership expanded to calendar days"},
        {"metric": "canonical_duplicate_asset_date_keys", "value": canonical_duplicate_keys, "note": "Expected 0"},
        {"metric": "member_duplicate_date_universe_asset_keys", "value": member_duplicate_keys, "note": "Expected 0"},
        {"metric": "daily_duplicate_date_universe_keys", "value": daily_duplicate_keys, "note": "Expected 0"},
        {"metric": "canonical_date_order_violations", "value": date_order_violations, "note": "Expected 0"},
        {"metric": "canonical_saved_nonpositive_prices", "value": canonical_nonpositive_prices, "note": "Expected 0; unusable values are blank and flagged"},
        {"metric": "daily_expected_member_count_mismatches", "value": member_count_mismatches, "note": "Expected 0"},
        {"metric": "member_current_price_unusable_rows", "value": sum(not row["price_usable"] for row in member_rows), "note": "Includes source conflicts and missing dates"},
        {"metric": "member_prior_price_unusable_rows", "value": sum(not row["prior_price_usable"] for row in member_rows), "note": "Not necessarily the recorded primary failure reason"},
        {"metric": "member_return_input_unusable_rows", "value": sum(not row["return_usable"] for row in member_rows), "note": "No return values calculated"},
        {"metric": "member_return_input_usable_rate", "value": sum(row["return_usable"] for row in member_rows) / len(member_rows), "note": "Across Top30 and Top50 member-days"},
    ]
    for size in (30, 50):
        size_rows = [row for row in completed if row["universe_size"] == size]
        complete = sum(row["complete_return_panel"] for row in size_rows)
        summary_rows.extend(
            [
                {"metric": f"top{size}_completed_sample_days", "value": len(size_rows), "note": "Excludes partial July 2026"},
                {"metric": f"top{size}_complete_return_input_days", "value": complete, "note": "All N members have current and prior positive prices"},
                {"metric": f"top{size}_complete_return_input_rate", "value": complete / len(size_rows) if size_rows else 0, "note": "Feasibility only; no return values"},
            ]
        )
    write_csv(output_dir / "daily_model_input_audit_summary.csv", summary_rows)

    reason_counts = Counter(row["unusable_reason"] for row in member_rows if row["unusable_reason"])
    summary = {row["metric"]: row["value"] for row in summary_rows}
    affected_rows = [row for row in asset_rows if row["return_usable_rate"] < 1]
    affected_text = "\n".join(
        f"- Top {row['universe_size']} `{row['canonical_asset']}`："
        f"当前价格缺失/冲突 {row['missing_current_price_days']} 天，"
        f"前一日价格不可用 {row['missing_prior_price_days']} 天，"
        f"迁移切换 {row['migration_transition_days']} 天"
        for row in affected_rows
    )
    report = f"""# Crypto 日度模型输入可用性审计

本阶段检查：已冻结的动态 Top 30/50 名单，是否在每个样本日都有连续两天的正 `PriceUSD`。本阶段**没有**计算收益率或任何 herding 指标。

## 规则

- 月末市值排名决定下个月固定名单；价格缺失不会改变排名，也不会用第 31/51 名偷偷补位。
- 只有 t 日和 t-1 日价格都为正，且 t 日不是迁移切换日，才标记为“以后可以计算收益率”。
- AVAX/LEO 的 component 价格不相加、不平均；同日不一致就标记为不可用。
- 原始API缓存中已确认的异常值不修补、不替换；对应canonical asset-date标记为不可用。
- 2026 年 7 月只到 7 月 28 日，保留作 partial audit；完整月份结论截止 2026-06-30。

## 结果

- 缓存 API 最新日期：`{latest_date}`
- canonical asset-date：{len(canonical):,} 行
- component price 冲突：{conflicts:,} 行
- 已确认原始source anomaly：{known_source_anomalies:,} 行（LEO 2026-06-25）
- Top 30 完整月份样本日：{summary.get('top30_completed_sample_days', 0):,}；全部 30 个输入可用：{summary.get('top30_complete_return_input_days', 0):,} 天（{float(summary.get('top30_complete_return_input_rate', 0)):.2%}）
- Top 50 完整月份样本日：{summary.get('top50_completed_sample_days', 0):,}；全部 50 个输入可用：{summary.get('top50_complete_return_input_days', 0):,} 天（{float(summary.get('top50_complete_return_input_rate', 0)):.2%}）
- member-day 主要失败原因：{dict(reason_counts)}

## 哪些币造成不完整日

{affected_text}

## 最小数据质量验证

- canonical asset-date 重复键：{canonical_duplicate_keys}
- member date-universe-asset 重复键：{member_duplicate_keys}
- daily date-universe 重复键：{daily_duplicate_keys}
- 日期顺序错误：{date_order_violations}
- 保存的非正价格：{canonical_nonpositive_prices}
- 每日实际成员数不等于 30/50：{member_count_mismatches}

详细 CSV 会指出确切日期、币、rank、当日/前日价格状态和原因。
"""
    (audit_docs_dir / "crypto_daily_model_input_audit.md").write_text(
        report, encoding="utf-8"
    )
    reproduce = """# Reproduce the daily model-input audit

From the repository root:

```sh
python3 -B crypto_herding/audit_coinmetrics_universe.py --crypto-dir crypto_herding
python3 -B crypto_herding/audit_crypto_daily_model_input.py --crypto-dir crypto_herding
python3 -B -m unittest discover -s crypto_herding/tests -p 'test_*.py'
```

These commands use the cached Coin Metrics Community files and do not call the API. This stage ends after validating the daily research inputs.
"""
    (reproduce_docs_dir / "DAILY_MODEL_INPUT_REPRODUCE.md").write_text(
        reproduce, encoding="utf-8"
    )
    print(json.dumps({"latest_date": latest_date, "canonical_rows": len(canonical), "member_rows": len(member_rows), "component_conflicts": conflicts}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
