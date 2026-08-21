#!/usr/bin/env python3
"""Build strict-complete Crypto member returns, Rm, and CSAD without Eq.3."""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path


def _is_true(value: object) -> bool:
    return value is True or str(value).lower() == "true"


def _positive_decimal(value: object) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("Price must be a finite, strictly positive number") from None
    if not number.is_finite() or number <= 0:
        raise ValueError("Price must be a finite, strictly positive number")
    return number


def log_return_pct(current_price: object, prior_price: object) -> float:
    """Return 100 * ln(P_t / P_t-1) after strict price validation."""
    current = _positive_decimal(current_price)
    prior = _positive_decimal(prior_price)
    result = 100.0 * math.log(float(current / prior))
    if not math.isfinite(result):
        raise ValueError("Log return is not finite")
    return result


def build_returns_dispersion(
    member_rows: list[dict],
) -> tuple[list[dict], list[dict], list[dict]]:
    """Apply the frozen complete-day rule and calculate member returns/Rm/CSAD."""
    seen: set[tuple[str, int, str]] = set()
    grouped: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for row in member_rows:
        size = int(row["universe_size"])
        key = (row["date"], size, row["canonical_asset"])
        if key in seen:
            raise ValueError(f"Found duplicate date-universe-asset key: {key}")
        seen.add(key)
        grouped[(row["date"], size)].append(row)

    member_output: list[dict] = []
    daily_output: list[dict] = []
    audit_output: list[dict] = []
    for (day, size), rows in sorted(grouped.items()):
        rows = sorted(rows, key=lambda row: int(row["rank"]))
        sample_months = {row["sample_month"] for row in rows}
        formation_dates = {row["formation_month_end"] for row in rows}
        complete_flags = {_is_true(row["sample_month_complete"]) for row in rows}
        if len(sample_months) != 1 or len(formation_dates) != 1 or len(complete_flags) != 1:
            raise ValueError(f"Inconsistent group metadata for {(day, size)}")
        ranks = [int(row["rank"]) for row in rows]
        if len(rows) != size or ranks != list(range(1, size + 1)):
            raise ValueError(f"Group {(day, size)} must contain exactly ranks 1..{size}")

        sample_complete = complete_flags.pop()
        usable_count = sum(_is_true(row["return_usable"]) for row in rows)
        if not sample_complete:
            included = False
            reason = "partial_month"
        elif usable_count != size:
            included = False
            reason = "incomplete_return_inputs"
        else:
            included = True
            reason = ""

        audit_output.append(
            {
                "date": day,
                "sample_month": next(iter(sample_months)),
                "formation_month_end": next(iter(formation_dates)),
                "universe_size": size,
                "expected_asset_count": size,
                "member_count": len(rows),
                "return_usable_count": usable_count,
                "sample_month_complete": sample_complete,
                "included": included,
                "exclusion_reason": reason,
            }
        )
        if not included:
            continue

        daily_member_rows: list[dict] = []
        returns: list[float] = []
        for row in rows:
            value = log_return_pct(row["PriceUSD"], row["prior_PriceUSD"])
            returns.append(value)
            daily_member_rows.append(
                {
                    "date": day,
                    "sample_month": row["sample_month"],
                    "formation_month_end": row["formation_month_end"],
                    "universe_size": size,
                    "rank": int(row["rank"]),
                    "canonical_asset": row["canonical_asset"],
                    "PriceUSD": row["PriceUSD"],
                    "prior_date": row["prior_date"],
                    "prior_PriceUSD": row["prior_PriceUSD"],
                    "log_return_pct": value,
                }
            )
        rm = math.fsum(returns) / size
        csad = math.fsum(abs(value - rm) for value in returns) / size
        member_output.extend(daily_member_rows)
        daily_output.append(
            {
                "date": day,
                "sample_month": rows[0]["sample_month"],
                "formation_month_end": rows[0]["formation_month_end"],
                "universe_size": size,
                "asset_count": size,
                "Rm": rm,
                "abs_Rm": abs(rm),
                "Rm_squared": rm * rm,
                "CSAD": csad,
            }
        )
    return member_output, daily_output, audit_output


def validate_outputs(
    member_returns: list[dict], daily: list[dict], audit: list[dict]
) -> dict:
    member_keys = [
        (row["date"], row["universe_size"], row["canonical_asset"])
        for row in member_returns
    ]
    daily_keys = [(row["date"], row["universe_size"]) for row in daily]
    member_duplicate_keys = len(member_keys) - len(set(member_keys))
    daily_duplicate_keys = len(daily_keys) - len(set(daily_keys))
    member_order_violations = sum(
        (member_returns[index]["date"], member_returns[index]["universe_size"], member_returns[index]["rank"])
        > (member_returns[index + 1]["date"], member_returns[index + 1]["universe_size"], member_returns[index + 1]["rank"])
        for index in range(len(member_returns) - 1)
    )
    daily_order_violations = sum(
        (daily[index]["date"], daily[index]["universe_size"])
        > (daily[index + 1]["date"], daily[index + 1]["universe_size"])
        for index in range(len(daily) - 1)
    )
    nonfinite_member_returns = sum(
        not math.isfinite(row["log_return_pct"]) for row in member_returns
    )
    nonfinite_daily_values = sum(
        not all(math.isfinite(row[field]) for field in ("Rm", "abs_Rm", "Rm_squared", "CSAD"))
        for row in daily
    )
    nonpositive_source_prices = sum(
        _positive_decimal(row["PriceUSD"]) <= 0
        or _positive_decimal(row["prior_PriceUSD"]) <= 0
        for row in member_returns
    )
    negative_csad = sum(row["CSAD"] < 0 for row in daily)
    prior_date_mismatches = sum(
        row["prior_date"]
        != (date.fromisoformat(row["date"]) - timedelta(days=1)).isoformat()
        for row in member_returns
    )

    grouped: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for row in member_returns:
        grouped[(row["date"], row["universe_size"])].append(row)
    daily_lookup = {(row["date"], row["universe_size"]): row for row in daily}
    member_count_mismatches = 0
    max_member_difference = 0.0
    max_rm_difference = 0.0
    max_csad_difference = 0.0
    max_abs_rm_difference = 0.0
    max_rm_squared_difference = 0.0
    for key, rows in grouped.items():
        size = key[1]
        if len(rows) != size or sorted(row["rank"] for row in rows) != list(range(1, size + 1)):
            member_count_mismatches += 1
        recomputed_returns = [
            log_return_pct(row["PriceUSD"], row["prior_PriceUSD"]) for row in rows
        ]
        max_member_difference = max(
            max_member_difference,
            *(abs(row["log_return_pct"] - expected) for row, expected in zip(rows, recomputed_returns)),
        )
        expected_rm = math.fsum(recomputed_returns) / size
        expected_csad = math.fsum(abs(value - expected_rm) for value in recomputed_returns) / size
        actual = daily_lookup[key]
        max_rm_difference = max(max_rm_difference, abs(actual["Rm"] - expected_rm))
        max_csad_difference = max(max_csad_difference, abs(actual["CSAD"] - expected_csad))
        max_abs_rm_difference = max(max_abs_rm_difference, abs(actual["abs_Rm"] - abs(actual["Rm"])))
        max_rm_squared_difference = max(
            max_rm_squared_difference, abs(actual["Rm_squared"] - actual["Rm"] ** 2)
        )

    included_audit_keys = {
        (row["date"], row["universe_size"]) for row in audit if row["included"]
    }
    included_key_mismatches = len(included_audit_keys ^ set(daily_keys))
    partial_month_included_rows = sum(
        row["included"] and not row["sample_month_complete"] for row in audit
    )
    quality = {
        "member_duplicate_keys": member_duplicate_keys,
        "daily_duplicate_keys": daily_duplicate_keys,
        "member_order_violations": member_order_violations,
        "daily_order_violations": daily_order_violations,
        "nonfinite_member_returns": nonfinite_member_returns,
        "nonfinite_daily_values": nonfinite_daily_values,
        "nonpositive_source_prices": nonpositive_source_prices,
        "negative_csad_rows": negative_csad,
        "prior_date_mismatches": prior_date_mismatches,
        "member_count_mismatches": member_count_mismatches,
        "included_key_mismatches": included_key_mismatches,
        "partial_month_included_rows": partial_month_included_rows,
        "max_member_return_recalculation_difference": max_member_difference,
        "max_rm_recalculation_difference": max_rm_difference,
        "max_csad_recalculation_difference": max_csad_difference,
        "max_abs_rm_identity_difference": max_abs_rm_difference,
        "max_rm_squared_identity_difference": max_rm_squared_difference,
    }
    count_failures = {
        key: value
        for key, value in quality.items()
        if not key.startswith("max_") and value != 0
    }
    if count_failures:
        raise ValueError(f"Output validation count failures: {count_failures}")
    tolerance_failures = {
        key: value
        for key, value in quality.items()
        if key.startswith("max_") and value > 1e-12
    }
    if tolerance_failures:
        if max_rm_difference > 1e-12:
            raise ValueError(f"Rm recalculation difference exceeds tolerance: {max_rm_difference}")
        raise ValueError(f"Output formula validation failures: {tolerance_failures}")
    return quality


MEMBER_FIELDS = [
    "date",
    "sample_month",
    "formation_month_end",
    "universe_size",
    "rank",
    "canonical_asset",
    "PriceUSD",
    "prior_date",
    "prior_PriceUSD",
    "log_return_pct",
]
DAILY_FIELDS = [
    "date",
    "sample_month",
    "formation_month_end",
    "universe_size",
    "asset_count",
    "Rm",
    "abs_Rm",
    "Rm_squared",
    "CSAD",
]
AUDIT_FIELDS = [
    "date",
    "sample_month",
    "formation_month_end",
    "universe_size",
    "expected_asset_count",
    "member_count",
    "return_usable_count",
    "sample_month_complete",
    "included",
    "exclusion_reason",
]


def _format_csv_value(field: str, value: object) -> object:
    if field in {"log_return_pct", "Rm", "abs_Rm", "Rm_squared", "CSAD"}:
        return f"{float(value):.12f}"
    return value


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(
            {
                field: _format_csv_value(field, row.get(field, ""))
                for field in fieldnames
            }
            for row in rows
        )


def _summary_rows(
    input_count: int,
    member_returns: list[dict],
    daily: list[dict],
    audit: list[dict],
    quality: dict,
) -> list[dict]:
    rows = [
        {"section": "overall", "universe_size": "", "metric": "input_member_availability_rows", "value": input_count, "note": "Stage 05 input"},
        {"section": "overall", "universe_size": "", "metric": "candidate_date_universe_rows", "value": len(audit), "note": "Includes partial and incomplete dates"},
        {"section": "overall", "universe_size": "", "metric": "included_member_return_rows", "value": len(member_returns), "note": "Log-return percentage points"},
        {"section": "overall", "universe_size": "", "metric": "included_daily_rm_csad_rows", "value": len(daily), "note": "No Eq.3"},
        {"section": "scope", "universe_size": "", "metric": "eq3_calculated", "value": False, "note": "Stage 06 boundary"},
    ]
    rows.extend(
        {"section": "data_quality", "universe_size": "", "metric": metric, "value": value, "note": "Expected 0 or <=1e-12 for max differences"}
        for metric, value in quality.items()
    )
    for size in sorted({row["universe_size"] for row in audit}):
        size_audit = [row for row in audit if row["universe_size"] == size]
        size_daily = [row for row in daily if row["universe_size"] == size]
        size_members = [row for row in member_returns if row["universe_size"] == size]
        reasons = Counter(row["exclusion_reason"] for row in size_audit if not row["included"])
        completed = [row for row in size_audit if row["sample_month_complete"]]
        included = [row for row in size_audit if row["included"]]
        completed_months = {row["sample_month"] for row in completed}
        included_months = {row["sample_month"] for row in included}
        fully_excluded_months = sorted(completed_months - included_months)
        values = [
            ("candidate_days", len(size_audit), "Includes partial latest month"),
            ("completed_month_candidate_days", len(completed), "Denominator for inclusion rate"),
            ("included_complete_days", len(included), "Exactly N usable member returns"),
            ("included_complete_day_rate", len(included) / len(completed) if completed else 0, "Included / completed-month candidate days"),
            ("excluded_incomplete_return_days", reasons["incomplete_return_inputs"], "No shrinking or rank substitution"),
            ("excluded_partial_month_days", reasons["partial_month"], "July 2026 partial cache"),
            ("member_return_rows", len(size_members), "Included days times N"),
            ("completed_month_count", len(completed_months), "Completed calendar months with a candidate membership"),
            ("included_month_count", len(included_months), "Completed months with at least one included day"),
            ("fully_excluded_completed_months", "|".join(fully_excluded_months), "No date in these completed months passed the strict complete-day rule"),
            ("first_included_date", size_daily[0]["date"] if size_daily else "", ""),
            ("last_included_date", size_daily[-1]["date"] if size_daily else "", ""),
            ("min_Rm", min((row["Rm"] for row in size_daily), default=""), "Log-return percentage points"),
            ("max_Rm", max((row["Rm"] for row in size_daily), default=""), "Log-return percentage points"),
            ("min_CSAD", min((row["CSAD"] for row in size_daily), default=""), "Log-return percentage points"),
            ("max_CSAD", max((row["CSAD"] for row in size_daily), default=""), "Log-return percentage points"),
        ]
        rows.extend(
            {"section": "universe", "universe_size": size, "metric": metric, "value": value, "note": note}
            for metric, value, note in values
        )
    return rows


def run_pipeline(input_path: Path, output_dir: Path) -> dict:
    with input_path.open(newline="", encoding="utf-8") as handle:
        input_rows = list(csv.DictReader(handle))
    member_returns, daily, audit = build_returns_dispersion(input_rows)
    quality = validate_outputs(member_returns, daily, audit)
    summary = _summary_rows(len(input_rows), member_returns, daily, audit, quality)
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(
        output_dir / "daily_top30_top50_log_returns_2018_2026.csv",
        member_returns,
        MEMBER_FIELDS,
    )
    _write_csv(
        output_dir / "daily_top30_top50_rm_csad_2018_2026.csv",
        daily,
        DAILY_FIELDS,
    )
    _write_csv(
        output_dir / "daily_return_sample_audit_2018_2026.csv",
        audit,
        AUDIT_FIELDS,
    )
    _write_csv(
        output_dir / "returns_dispersion_summary.csv",
        summary,
        ["section", "universe_size", "metric", "value", "note"],
    )
    return {
        "member_return_rows": len(member_returns),
        "daily_rows": len(daily),
        "candidate_days": len(audit),
        "member_returns": member_returns,
        "daily": daily,
        "audit": audit,
        "summary": summary,
        "quality": quality,
    }


def _metric(summary: list[dict], size: int, metric: str) -> object:
    return next(
        row["value"]
        for row in summary
        if row["universe_size"] == size and row["metric"] == metric
    )


def write_report(crypto_dir: Path, result: dict) -> None:
    audit_docs_dir = crypto_dir / "docs/audits"
    audit_docs_dir.mkdir(parents=True, exist_ok=True)
    summary = result["summary"]
    member_returns = result["member_returns"]
    daily = result["daily"]
    extreme_members = sorted(
        member_returns, key=lambda row: abs(row["log_return_pct"]), reverse=True
    )[:5]
    extreme_text = "\n".join(
        f"- {row['date']} Top {row['universe_size']} `{row['canonical_asset']}`: "
        f"{row['log_return_pct']:.6f}%"
        for row in extreme_members
    )
    lines = [
        "# Crypto Daily Returns, Rm, and CSAD Audit",
        "",
        "本阶段使用已冻结的动态 Top 30/50 membership 和严格完整日规则，计算日度 log return、等权 `Rm` 与 `CSAD`。本阶段没有运行 Eq.3，因此没有得出 herding 结论。",
        "",
        "## 公式与时间",
        "",
        "- 成员收益率：`100 * ln(PriceUSD_t / PriceUSD_t-1)`，单位为 log-return percentage points。",
        "- `Rm`：当日全部 N 个成员 log returns 的普通等权平均。",
        "- `CSAD`：当日全部 N 个成员相对 `Rm` 的绝对偏离等权平均。",
        "- 上月末市值决定下个月固定 membership；日度价格不会触发补位或改排名。",
        "- 变量只能在当日 Coin Metrics UTC 日度价格可得后形成；没有定义交易。",
        "",
        "## 样本结果",
        "",
    ]
    for size in (30, 50):
        lines.extend(
            [
                f"### Top {size}",
                "",
                f"- 完整月份候选日：{_metric(summary, size, 'completed_month_candidate_days'):,}",
                f"- 最终纳入日：{_metric(summary, size, 'included_complete_days'):,}（{_metric(summary, size, 'included_complete_day_rate'):.2%}）",
                f"- 因收益率输入不完整排除：{_metric(summary, size, 'excluded_incomplete_return_days'):,} 天",
                f"- 因 2026-07 partial month 排除：{_metric(summary, size, 'excluded_partial_month_days'):,} 天",
                f"- 有候选名单的完整月份：{_metric(summary, size, 'completed_month_count'):,}；至少保留一天的月份：{_metric(summary, size, 'included_month_count'):,}",
                f"- 整月无可用日期：{_metric(summary, size, 'fully_excluded_completed_months') or '无'}",
                f"- 日期：{_metric(summary, size, 'first_included_date')} 至 {_metric(summary, size, 'last_included_date')}",
                f"- Rm 范围：{_metric(summary, size, 'min_Rm'):.6f}% 至 {_metric(summary, size, 'max_Rm'):.6f}%",
                f"- CSAD 范围：{_metric(summary, size, 'min_CSAD'):.6f}% 至 {_metric(summary, size, 'max_CSAD'):.6f}%",
                "",
            ]
        )
    lines.extend(
        [
            "## 最大绝对成员收益率（诊断，不自动删除）",
            "",
            extreme_text,
            "",
            "## 尚未解决的限制",
            "",
            "- AVAX/LEO component price conflicts 仍按保守规则使相关日期不可用；未指定代表价格。",
            "- Community API 的 inactive/delisted lifecycle 与历史 vintage 覆盖不足，动态名单不能被称为完整 survivorship-bias-free universe。",
            "- 本阶段只生成收益率、Rm与CSAD；Eq.3在下一阶段单独运行。",
            "",
        ]
    )
    (audit_docs_dir / "crypto_returns_dispersion_audit.md").write_text(
        "\n".join(lines), encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crypto-dir", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    crypto_dir = args.crypto_dir.resolve()
    script_dir = Path(__file__).resolve().parent
    if crypto_dir != script_dir:
        raise SystemExit(f"Refusing to write outside {script_dir}")
    input_path = (
        crypto_dir
        / "data/05_daily_model_input/daily_top30_top50_member_availability_2018_2026.csv"
    )
    output_dir = crypto_dir / "data/06_daily_returns_dispersion"
    result = run_pipeline(input_path, output_dir)
    write_report(crypto_dir, result)
    reproduce_docs_dir = crypto_dir / "docs/reproduce"
    reproduce_docs_dir.mkdir(parents=True, exist_ok=True)
    reproduce = """# Reproduce Crypto daily returns, Rm, and CSAD

From the repository root:

```sh
python3 -B crypto_herding/build_crypto_returns_dispersion.py --crypto-dir crypto_herding
python3 -B -m unittest discover -s crypto_herding/tests -p 'test_*.py'
```

The script reads only the cached Stage 05 member-availability file. It does not call an API, alter membership, fill missing prices, or run Eq.3.
"""
    (reproduce_docs_dir / "RETURNS_DISPERSION_REPRODUCE.md").write_text(
        reproduce, encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "member_return_rows": result["member_return_rows"],
                "daily_rm_csad_rows": result["daily_rows"],
                "candidate_days": result["candidate_days"],
                "eq3_calculated": False,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
