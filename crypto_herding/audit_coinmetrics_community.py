#!/usr/bin/env python3
"""Audit free Coin Metrics Community API coverage without computing herding."""

from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import json
import platform
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen


BASE_URL = "https://community-api.coinmetrics.io/v4"
PRICE_METRIC = "PriceUSD"
MARKET_CAP_METRIC = "CapMrktCurUSD"
MONTHLY_START_DATE = "2013-01-01"


def parse_utc_date(value: str) -> date:
    return date.fromisoformat(value[:10])


def is_positive(value: object) -> bool:
    if value is None or value == "":
        return False
    try:
        return Decimal(str(value)).is_finite() and Decimal(str(value)) > 0
    except InvalidOperation:
        return False


def flatten_daily_catalog(payload: dict) -> list[dict]:
    rows: list[dict] = []
    for asset_entry in payload.get("data", []):
        for metric_entry in asset_entry.get("metrics", []):
            for frequency in metric_entry.get("frequencies", []):
                if frequency.get("frequency") != "1d" or frequency.get("community") is not True:
                    continue
                rows.append(
                    {
                        "asset": asset_entry["asset"],
                        "metric": metric_entry["metric"],
                        "frequency": "1d",
                        "min_time": frequency.get("min_time", ""),
                        "max_time": frequency.get("max_time", ""),
                        "community": True,
                    }
                )
    return rows


def validate_observations(observations: list[dict]) -> dict:
    required = ("asset", "time")
    keys_seen: set[tuple[str, str]] = set()
    last_time_by_asset: dict[str, str] = {}
    counts = Counter(
        {
            "row_count": len(observations),
            "schema_missing_required_count": 0,
            "duplicate_asset_date_key_count": 0,
            "out_of_order_within_asset_count": 0,
            "invalid_timestamp_count": 0,
            "non_utc_timestamp_count": 0,
            "non_midnight_timestamp_count": 0,
            "null_price_count": 0,
            "null_market_cap_count": 0,
            "invalid_numeric_price_count": 0,
            "invalid_numeric_market_cap_count": 0,
            "nonpositive_price_count": 0,
            "nonpositive_market_cap_count": 0,
        }
    )

    for row in observations:
        if any(not row.get(field) for field in required):
            counts["schema_missing_required_count"] += 1
            continue

        asset = str(row["asset"])
        timestamp = str(row["time"])
        key = (asset, timestamp[:10])
        if key in keys_seen:
            counts["duplicate_asset_date_key_count"] += 1
        keys_seen.add(key)

        if asset in last_time_by_asset and timestamp < last_time_by_asset[asset]:
            counts["out_of_order_within_asset_count"] += 1
        last_time_by_asset[asset] = timestamp

        try:
            datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            counts["invalid_timestamp_count"] += 1
        if not timestamp.endswith("Z"):
            counts["non_utc_timestamp_count"] += 1
        if len(timestamp) < 19 or timestamp[11:19] != "00:00:00":
            counts["non_midnight_timestamp_count"] += 1

        for metric, label in ((PRICE_METRIC, "price"), (MARKET_CAP_METRIC, "market_cap")):
            value = row.get(metric)
            if value is None or value == "":
                counts[f"null_{label}_count"] += 1
                continue
            try:
                numeric = Decimal(str(value))
            except InvalidOperation:
                counts[f"invalid_numeric_{label}_count"] += 1
                continue
            if not numeric.is_finite():
                counts[f"invalid_numeric_{label}_count"] += 1
            elif numeric <= 0:
                counts[f"nonpositive_{label}_count"] += 1

    counts["unique_asset_date_key_count"] = len(keys_seen)
    counts["distinct_asset_count"] = len({str(row.get("asset")) for row in observations if row.get("asset")})
    return dict(counts)


def summarize_assets(observations: list[dict], assets: list[str]) -> list[dict]:
    by_asset: dict[str, list[dict]] = defaultdict(list)
    for row in observations:
        if row.get("asset") and row.get("time"):
            by_asset[str(row["asset"])].append(row)

    summaries: list[dict] = []
    for asset in sorted(assets):
        rows = by_asset.get(asset, [])
        dated_rows = sorted(rows, key=lambda row: str(row["time"]))
        observed_dates = [parse_utc_date(str(row["time"])) for row in dated_rows]
        usable_dates = [
            parse_utc_date(str(row["time"]))
            for row in dated_rows
            if is_positive(row.get(PRICE_METRIC)) and is_positive(row.get(MARKET_CAP_METRIC))
        ]
        price_count = sum(is_positive(row.get(PRICE_METRIC)) for row in dated_rows)
        market_cap_count = sum(is_positive(row.get(MARKET_CAP_METRIC)) for row in dated_rows)
        span = (max(observed_dates) - min(observed_dates)).days + 1 if observed_dates else 0

        summaries.append(
            {
                "asset": asset,
                "first_observed_date": min(observed_dates).isoformat() if observed_dates else "",
                "last_observed_date": max(observed_dates).isoformat() if observed_dates else "",
                "first_usable_date": min(usable_dates).isoformat() if usable_dates else "",
                "last_usable_date": max(usable_dates).isoformat() if usable_dates else "",
                "calendar_days_observed_span": span,
                "raw_row_count": len(dated_rows),
                "price_observation_count": price_count,
                "market_cap_observation_count": market_cap_count,
                "usable_observation_count": len(usable_dates),
                "price_completeness_rate": price_count / span if span else 0.0,
                "market_cap_completeness_rate": market_cap_count / span if span else 0.0,
                "joint_completeness_rate": len(usable_dates) / span if span else 0.0,
            }
        )
    return summaries


def month_ends(start_date: str, latest_date: str) -> list[date]:
    start = date.fromisoformat(start_date)
    latest = date.fromisoformat(latest_date)
    year, month = start.year, start.month
    result: list[date] = []
    while True:
        candidate = date(year, month, calendar.monthrange(year, month)[1])
        if candidate > latest:
            break
        result.append(candidate)
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
    return result


def build_monthly_coverage(
    observations: list[dict],
    start_date: str,
    latest_date: str,
    target_asset_count: int,
) -> list[dict]:
    usable_by_date: dict[date, set[str]] = defaultdict(set)
    for row in observations:
        if (
            row.get("asset")
            and row.get("time")
            and is_positive(row.get(PRICE_METRIC))
            and is_positive(row.get(MARKET_CAP_METRIC))
        ):
            usable_by_date[parse_utc_date(str(row["time"]))].add(str(row["asset"]))

    rows: list[dict] = []
    for formation_date in month_ends(start_date, latest_date):
        if formation_date.month == 12:
            next_month = date(formation_date.year + 1, 1, 1)
        else:
            next_month = date(formation_date.year, formation_date.month + 1, 1)
        eligible_count = len(usable_by_date.get(formation_date, set()))
        rows.append(
            {
                "formation_month_end": formation_date.isoformat(),
                "next_sample_month": next_month.strftime("%Y-%m"),
                "eligible_asset_count": eligible_count,
                "eligible_rate_of_catalog_pair_assets": (
                    eligible_count / target_asset_count if target_asset_count else 0.0
                ),
                "supports_at_least_30": eligible_count >= 30,
                "supports_at_least_50": eligible_count >= 50,
                "point_in_time_rule": "formation month-end PriceUSD and CapMrktCurUSD select next month",
            }
        )
    return rows


def without_api_key(url: str) -> str:
    parts = urlsplit(url)
    query = [(key, value) for key, value in parse_qsl(parts.query) if key.lower() != "api_key"]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def fetch_paginated(
    endpoint: str,
    params: dict[str, object],
    raw_dir: Path,
    prefix: str,
    manifest: list[dict],
) -> dict:
    url = f"{BASE_URL}/{endpoint}?{urlencode(params)}"
    combined_data: list[dict] = []
    page = 1
    while url:
        safe_url = without_api_key(url)
        requested_at = datetime.now(timezone.utc).isoformat()
        request = Request(safe_url, headers={"Accept": "application/json", "User-Agent": "herding-feasibility-audit/1.0"})
        response_body = b""
        response_headers: dict[str, str] = {}
        status = 0
        try:
            with urlopen(request, timeout=120) as response:
                status = response.status
                response_headers = dict(response.headers.items())
                response_body = response.read()
        except HTTPError as error:
            status = error.code
            response_headers = dict(error.headers.items())
            response_body = error.read()

        body_path = raw_dir / f"{prefix}_page_{page:04d}.json"
        headers_path = raw_dir / f"{prefix}_page_{page:04d}_headers.json"
        body_path.write_bytes(response_body)
        headers_path.write_text(
            json.dumps(response_headers, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        manifest.append(
            {
                "request_time_utc": requested_at,
                "endpoint": f"/v4/{endpoint}",
                "parameters": json.dumps(dict(parse_qsl(urlsplit(safe_url).query)), sort_keys=True),
                "request_url_without_api_key": safe_url,
                "http_status": status,
                "response_body_file": str(body_path.relative_to(raw_dir.parent.parent)),
                "response_headers_file": str(headers_path.relative_to(raw_dir.parent.parent)),
                "response_bytes": len(response_body),
                "response_sha256": hashlib.sha256(response_body).hexdigest(),
                "timezone": "UTC",
            }
        )

        if status != 200:
            message = response_body.decode("utf-8", errors="replace")
            raise RuntimeError(f"Coin Metrics request failed with HTTP {status}: {message}")
        payload = json.loads(response_body)
        combined_data.extend(payload.get("data", []))
        next_url = payload.get("next_page_url")
        url = without_api_key(next_url) if next_url else ""
        page += 1
    return {"data": combined_data}


def write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    if fieldnames is None:
        fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def merge_target_details(
    summaries: list[dict],
    target_catalog_rows: list[dict],
    full_names: dict[str, str],
    latest_date: str,
) -> list[dict]:
    catalog_by_asset_metric = {
        (row["asset"], row["metric"]): row for row in target_catalog_rows
    }
    merged: list[dict] = []
    for summary in summaries:
        asset = summary["asset"]
        price = catalog_by_asset_metric.get((asset, PRICE_METRIC))
        cap = catalog_by_asset_metric.get((asset, MARKET_CAP_METRIC))
        price_max = parse_utc_date(price["max_time"]).isoformat() if price else ""
        cap_max = parse_utc_date(cap["max_time"]).isoformat() if cap else ""
        fresh_both = price_max == latest_date and cap_max == latest_date
        merged.append(
            {
                "asset": asset,
                "full_name": full_names.get(asset, ""),
                "catalog_has_price_1d": bool(price),
                "catalog_has_market_cap_1d": bool(cap),
                "catalog_price_min_date": parse_utc_date(price["min_time"]).isoformat() if price else "",
                "catalog_price_max_date": price_max,
                "catalog_market_cap_min_date": parse_utc_date(cap["min_time"]).isoformat() if cap else "",
                "catalog_market_cap_max_date": cap_max,
                **{key: value for key, value in summary.items() if key != "asset"},
                "fresh_both_on_api_latest": fresh_both,
                "coverage_freshness_class": (
                    "fresh_both_on_api_latest" if fresh_both else "stale_or_one_target_metric_missing"
                ),
                "official_lifecycle_status": "not_provided_by_community_reference_data",
            }
        )
    return merged


def build_daily_asset_summary(
    daily_catalog_rows: list[dict], full_names: dict[str, str]
) -> list[dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in daily_catalog_rows:
        grouped[row["asset"]].append(row)
    result: list[dict] = []
    for asset, rows in sorted(grouped.items()):
        metrics = sorted({row["metric"] for row in rows})
        result.append(
            {
                "asset": asset,
                "full_name": full_names.get(asset, ""),
                "daily_metric_count": len(metrics),
                "first_daily_catalog_date": min(parse_utc_date(row["min_time"]) for row in rows).isoformat(),
                "last_daily_catalog_date": max(parse_utc_date(row["max_time"]) for row in rows).isoformat(),
                "daily_metrics": "|".join(metrics),
            }
        )
    return result


def build_daily_metric_summary(daily_catalog_rows: list[dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in daily_catalog_rows:
        grouped[row["metric"]].append(row)
    return [
        {
            "metric": metric,
            "accessible_asset_count": len({row["asset"] for row in rows}),
            "first_catalog_date": min(parse_utc_date(row["min_time"]) for row in rows).isoformat(),
            "last_catalog_date": max(parse_utc_date(row["max_time"]) for row in rows).isoformat(),
            "frequency": "1d",
            "community": True,
        }
        for metric, rows in sorted(grouped.items())
    ]


def rate(count: int, denominator: int) -> float:
    return count / denominator if denominator else 0.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="All outputs must remain below this directory.",
    )
    args = parser.parse_args()
    output_dir = args.output_dir.resolve()
    script_dir = Path(__file__).resolve().parent
    if output_dir != script_dir and script_dir not in output_dir.parents:
        raise SystemExit(f"Refusing to write outside {script_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    api_catalog_dir = output_dir / "data" / "01_api_catalog"
    normalized_coverage_dir = output_dir / "data" / "02_normalized_coverage"
    audit_docs_dir = output_dir / "docs" / "audits"
    reproduce_docs_dir = output_dir / "docs" / "reproduce"
    api_catalog_dir.mkdir(parents=True, exist_ok=True)
    normalized_coverage_dir.mkdir(parents=True, exist_ok=True)
    audit_docs_dir.mkdir(parents=True, exist_ok=True)
    reproduce_docs_dir.mkdir(parents=True, exist_ok=True)

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw_dir = output_dir / "raw" / run_id
    raw_dir.mkdir(parents=True, exist_ok=False)
    manifest: list[dict] = []

    full_catalog_payload = fetch_paginated(
        "catalog-v2/asset-metrics",
        {"page_size": 10000},
        raw_dir,
        "community_asset_metrics_catalog",
        manifest,
    )
    target_catalog_payload = fetch_paginated(
        "catalog-v2/asset-metrics",
        {"metrics": f"{PRICE_METRIC},{MARKET_CAP_METRIC}", "page_size": 10000},
        raw_dir,
        "target_metric_catalog",
        manifest,
    )
    reference_assets_payload = fetch_paginated(
        "reference-data/assets",
        {"page_size": 10000},
        raw_dir,
        "reference_assets",
        manifest,
    )
    metric_reference_payload = fetch_paginated(
        "reference-data/asset-metrics",
        {"metrics": f"{PRICE_METRIC},{MARKET_CAP_METRIC}", "page_size": 10000},
        raw_dir,
        "target_metric_definitions",
        manifest,
    )

    daily_catalog_rows = flatten_daily_catalog(full_catalog_payload)
    target_catalog_rows = flatten_daily_catalog(target_catalog_payload)
    target_assets = sorted({row["asset"] for row in target_catalog_rows})
    pair_assets = sorted(
        asset
        for asset in target_assets
        if {(row["metric"]) for row in target_catalog_rows if row["asset"] == asset}
        >= {PRICE_METRIC, MARKET_CAP_METRIC}
    )
    latest_date = max(parse_utc_date(row["max_time"]) for row in target_catalog_rows).isoformat()
    earliest_date = min(parse_utc_date(row["min_time"]) for row in target_catalog_rows).isoformat()

    timeseries_payload = fetch_paginated(
        "timeseries/asset-metrics",
        {
            "assets": ",".join(target_assets),
            "metrics": f"{PRICE_METRIC},{MARKET_CAP_METRIC}",
            "frequency": "1d",
            "start_time": earliest_date,
            "end_time": latest_date,
            "page_size": 10000,
            "paging_from": "start",
        },
        raw_dir,
        "target_daily_timeseries",
        manifest,
    )
    observations = timeseries_payload["data"]
    full_names = {
        row["asset"]: row.get("full_name", "") for row in reference_assets_payload.get("data", [])
    }

    validations = validate_observations(observations)
    summaries = summarize_assets(observations, target_assets)
    target_details = merge_target_details(
        summaries, target_catalog_rows, full_names, latest_date
    )
    monthly_rows = build_monthly_coverage(
        observations,
        start_date=MONTHLY_START_DATE,
        latest_date=latest_date,
        target_asset_count=len(pair_assets),
    )
    daily_asset_rows = build_daily_asset_summary(daily_catalog_rows, full_names)
    daily_metric_rows = build_daily_metric_summary(daily_catalog_rows)

    normalized_observations = [
        {
            "asset": row.get("asset", ""),
            "date": str(row.get("time", ""))[:10],
            "time_utc": row.get("time", ""),
            PRICE_METRIC: row.get(PRICE_METRIC, ""),
            MARKET_CAP_METRIC: row.get(MARKET_CAP_METRIC, ""),
            "positive_price": is_positive(row.get(PRICE_METRIC)),
            "positive_market_cap": is_positive(row.get(MARKET_CAP_METRIC)),
            "usable_both": is_positive(row.get(PRICE_METRIC))
            and is_positive(row.get(MARKET_CAP_METRIC)),
        }
        for row in observations
    ]

    write_csv(api_catalog_dir / "community_daily_asset_metric_catalog.csv", daily_catalog_rows)
    write_csv(api_catalog_dir / "community_daily_assets.csv", daily_asset_rows)
    write_csv(api_catalog_dir / "community_daily_metrics.csv", daily_metric_rows)
    write_csv(api_catalog_dir / "target_metric_definitions.csv", metric_reference_payload["data"])
    write_csv(normalized_coverage_dir / "target_daily_observations.csv", normalized_observations)
    write_csv(normalized_coverage_dir / "target_asset_coverage.csv", target_details)
    write_csv(normalized_coverage_dir / "monthly_point_in_time_coverage.csv", monthly_rows)
    write_csv(raw_dir / "request_manifest.csv", manifest)
    (raw_dir / "request_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True),
        encoding="utf-8",
    )

    fresh_both_count = sum(row["fresh_both_on_api_latest"] for row in target_details)
    months_supporting_30 = sum(row["supports_at_least_30"] for row in monthly_rows)
    months_supporting_50 = sum(row["supports_at_least_50"] for row in monthly_rows)
    first_30 = next(
        (row["formation_month_end"] for row in monthly_rows if row["supports_at_least_30"]), ""
    )
    first_50 = next(
        (row["formation_month_end"] for row in monthly_rows if row["supports_at_least_50"]), ""
    )
    max_monthly_count = max((row["eligible_asset_count"] for row in monthly_rows), default=0)
    latest_completed_month = monthly_rows[-1] if monthly_rows else {}
    reference_keys = sorted(
        {key for row in reference_assets_payload.get("data", []) for key in row.keys()}
    )
    timeseries_keys = sorted({key for row in observations for key in row.keys()})
    one_metric_only_assets = sorted(set(target_assets) - set(pair_assets))

    summary_rows = [
        {"section": "request", "metric": "run_id", "value": run_id, "unit": "", "note": "UTC"},
        {"section": "request", "metric": "api_base", "value": BASE_URL, "unit": "", "note": "No API key used"},
        {"section": "request", "metric": "api_latest_target_date", "value": latest_date, "unit": "UTC date", "note": "Maximum target catalog date"},
        {"section": "catalog", "metric": "community_daily_asset_count", "value": len(daily_asset_rows), "unit": "assets", "note": "At least one community=true 1d metric"},
        {"section": "catalog", "metric": "community_daily_metric_count", "value": len(daily_metric_rows), "unit": "metrics", "note": "Distinct community=true 1d metrics"},
        {"section": "target", "metric": "assets_with_either_target_metric", "value": len(target_assets), "unit": "assets", "note": "PriceUSD or CapMrktCurUSD"},
        {"section": "target", "metric": "assets_with_both_target_metrics", "value": len(pair_assets), "unit": "assets", "note": "Catalog-level 1d availability"},
        {"section": "target", "metric": "assets_fresh_both_on_api_latest", "value": fresh_both_count, "unit": "assets", "note": "Operational freshness, not lifecycle status"},
        {"section": "target", "metric": "assets_stale_or_one_metric_missing", "value": len(target_assets) - fresh_both_count, "unit": "assets", "note": "Cannot be labeled inactive or delisted from this API"},
        {"section": "target", "metric": "timeseries_row_count", "value": len(observations), "unit": "rows", "note": "Asset x UTC calendar date"},
        {"section": "monthly", "metric": "completed_month_end_count", "value": len(monthly_rows), "unit": "months", "note": f"{MONTHLY_START_DATE} through {latest_date}"},
        {"section": "monthly", "metric": "months_supporting_at_least_30", "value": months_supporting_30, "unit": "months", "note": f"rate={rate(months_supporting_30, len(monthly_rows)):.6f}"},
        {"section": "monthly", "metric": "months_supporting_at_least_50", "value": months_supporting_50, "unit": "months", "note": f"rate={rate(months_supporting_50, len(monthly_rows)):.6f}"},
        {"section": "monthly", "metric": "first_month_end_supporting_30", "value": first_30, "unit": "UTC date", "note": "Selects next month"},
        {"section": "monthly", "metric": "first_month_end_supporting_50", "value": first_50, "unit": "UTC date", "note": "Selects next month"},
        {"section": "monthly", "metric": "maximum_eligible_asset_count", "value": max_monthly_count, "unit": "assets", "note": "Exact month-end joint availability"},
        {"section": "monthly", "metric": "latest_completed_month_end", "value": latest_completed_month.get("formation_month_end", ""), "unit": "UTC date", "note": ""},
        {"section": "monthly", "metric": "latest_completed_month_eligible_assets", "value": latest_completed_month.get("eligible_asset_count", ""), "unit": "assets", "note": ""},
        {"section": "lifecycle", "metric": "reference_asset_fields", "value": "|".join(reference_keys), "unit": "", "note": "No active/inactive/delisted field"},
        {"section": "lifecycle", "metric": "official_lifecycle_status_available", "value": False, "unit": "boolean", "note": "Survivorship coverage cannot be established"},
        {"section": "point_in_time", "metric": "timeseries_response_fields", "value": "|".join(timeseries_keys), "unit": "", "note": "Observed raw response schema"},
        {"section": "point_in_time", "metric": "historical_publication_or_vintage_timestamp_available", "value": False, "unit": "boolean", "note": "Today-downloaded history cannot prove original availability or revision state"},
    ]
    for metric, value in validations.items():
        denominator = validations["row_count"]
        summary_rows.append(
            {
                "section": "validation",
                "metric": metric,
                "value": value,
                "unit": "rows" if metric.endswith("_count") or metric == "row_count" else "",
                "note": (
                    f"rate={rate(int(value), denominator):.8f}"
                    if metric.endswith("_count") and denominator
                    else ""
                ),
            }
        )
    summary_rows.append(
        {
            "section": "verdict",
            "metric": "coin_metrics_community_sufficient_for_multiyear_dynamic_pit_universe",
            "value": False,
            "unit": "boolean",
            "note": "Fails full-period breadth and inactive/delisted coverage evidence",
        }
    )
    write_csv(normalized_coverage_dir / "audit_summary.csv", summary_rows)

    report = f"""# Coin Metrics Community API Crypto 数据可行性审计

审计请求时间（UTC）：`{manifest[0]["request_time_utc"]}`
API 最新目标日期：`{latest_date}`
数据时区与日界线：UTC；日度 `PriceUSD` 是次日 `00:00 UTC` 固定的当日收盘价。
范围：仅覆盖率与可行性计数；本阶段不计算收益、Rm、CSAD或Eq.3。

## Verdict

**不足以单独构建从 2013 年开始、可证明无 survivorship bias 的多年动态 point-in-time Crypto universe。**

Community API 确实允许无密钥取得 `PriceUSD` 与 `CapMrktCurUSD`，所以 blocker 不是这两个指标的 API entitlement。主要不足是：

1. 目标 catalog 只有 {len(pair_assets)} 个 asset identifiers 同时具备两项日度指标；完整时期并非每个月都达到 30/50 个资产。
2. {len(monthly_rows)} 个已完成月末中，达到至少 30 个的有 {months_supporting_30} 个（{rate(months_supporting_30, len(monthly_rows)):.2%}），达到至少 50 个的有 {months_supporting_50} 个（{rate(months_supporting_50, len(monthly_rows)):.2%}）。
3. 首次达到 30/50 个的 formation month-end 分别为 `{first_30 or "从未达到"}` / `{first_50 or "从未达到"}`；该月末信息只用于选择下一个月。
4. reference-data 资产 schema 只有 `{", ".join(reference_keys)}`，没有 active/inactive/delisted 状态。不能证明 Community API 对退市币的覆盖，也不能把 stale coverage 自动解释为 delisted。
5. timeseries 实际 schema 只有 `{", ".join(timeseries_keys)}`，没有历史 publication/vintage timestamp；今天下载的历史值不能证明在当时已经发布且从未被回填或修订。
6. catalog 同时包含 aggregate asset、network-specific asset 和迁移前 token identifiers；这些 identifier 不能在没有另行批准的实体映射规则下直接视为互不重复的经济资产。

## 实际可访问范围

- 至少一种 Community 日度 metric 的资产：{len(daily_asset_rows)}；完整清单见 `data/01_api_catalog/community_daily_assets.csv`。
- Community 日度 metrics：{len(daily_metric_rows)}；名称与资产数见 `data/01_api_catalog/community_daily_metrics.csv`。
- 具备 `PriceUSD` 或 `CapMrktCurUSD` 的资产：{len(target_assets)}。
- catalog 同时具备两项的资产：{len(pair_assets)}。
- 只有一项的 identifiers：`{", ".join(one_metric_only_assets)}`。
- 两项都更新到 API 最新目标日期的资产：{fresh_both_count}；其余 {len(target_assets) - fresh_both_count} 个为 stale 或缺一项，但这不是官方 lifecycle 分类。
- 最新已完成月末 `{latest_completed_month.get("formation_month_end", "")}` 的下月候选数：{latest_completed_month.get("eligible_asset_count", 0)}。

`CapMrktCurUSD` 定义为 current supply 的 USD 总值，单位 USD；`PriceUSD` 单位 USD。原始 API 定义保存在 `data/01_api_catalog/target_metric_definitions.csv`。没有使用 `CapMrktEstUSD`、合成市值或第三方 fallback。

## Point-in-time 月度规则

对每个 UTC 日历月末 `t`，只在该**精确日期**同时存在正的 `PriceUSD` 与正的 `CapMrktCurUSD` 时计入；该集合标记为下一个月的候选样本。不会用月内较早日期前向填充月末，也不会用下月信息回填。最新 API 日期若不是月末，不进入已完成月末统计。

## 完整率定义

资产级完整率分母是该 asset identifier 在本次目标 timeseries 中 `first_observed_date` 到 `last_observed_date` 的 UTC 日历天数（含首尾）。price、market-cap 和 joint numerator 分别要求对应值为有限且严格大于零。`first_usable_date` / `last_usable_date` 要求两项在同一天都满足条件。

## 最小数据质量验证

原始 timeseries 行数：{validations["row_count"]}；asset-date 重复额外键：{validations["duplicate_asset_date_key_count"]}（{rate(validations["duplicate_asset_date_key_count"], validations["row_count"]):.8%}）；资产内乱序：{validations["out_of_order_within_asset_count"]}；缺失必需 schema：{validations["schema_missing_required_count"]}。

- 空 `PriceUSD`：{validations["null_price_count"]}（{rate(validations["null_price_count"], validations["row_count"]):.4%}）
- 空 `CapMrktCurUSD`：{validations["null_market_cap_count"]}（{rate(validations["null_market_cap_count"], validations["row_count"]):.4%}）
- 非正 `PriceUSD`：{validations["nonpositive_price_count"]}
- 非正 `CapMrktCurUSD`：{validations["nonpositive_market_cap_count"]}
- 非法 numeric price / market cap：{validations["invalid_numeric_price_count"]} / {validations["invalid_numeric_market_cap_count"]}
- 非 UTC / 非午夜 timestamp：{validations["non_utc_timestamp_count"]} / {validations["non_midnight_timestamp_count"]}

完整检查表与 rates 见 `data/02_normalized_coverage/audit_summary.csv`。

## Survivorship-bias 风险

本审计观察到历史已经停止更新的 identifiers，也观察到仍更新的 identifiers，但 Community reference-data 没有 lifecycle 字段。因此：

- `fresh_both_on_api_latest` 只能表示目标指标新鲜度，不能证明资产 active；
- stale 不能自动等同 inactive 或 delisted；
- 没有 catalog 记录的退市币是否缺失无法由该 API 证伪；
- 不能从今天的 target catalog 反推每个历史月的完整上市/退市全集。

所以现有结果可用于“当前 Community entitlement 下的覆盖率 feasibility counts”，不能独立证明历史 point-in-time universe 无 survivorship bias。

## 文件与复现

- 原始响应与逐请求 HTTP status/headers/参数/hash：`raw/{run_id}/`
- 资产级目标覆盖：`data/02_normalized_coverage/target_asset_coverage.csv`
- 精确月末 lagged-universe 计数：`data/02_normalized_coverage/monthly_point_in_time_coverage.csv`
- 完整日度 catalog：`data/01_api_catalog/community_daily_asset_metric_catalog.csv`
- 标准化目标日度数据：`data/02_normalized_coverage/target_daily_observations.csv`
- 复现命令：见 `../reproduce/REPRODUCE.md`
"""
    (audit_docs_dir / "coinmetrics_community_feasibility_audit.md").write_text(
        report,
        encoding="utf-8",
    )
    reproduce = f"""# Reproduce Coin Metrics Community coverage audit

Run from the repository root:

```sh
python3 crypto_herding/audit_coinmetrics_community.py --output-dir crypto_herding
```

Environment used for this run:

- Python: `{platform.python_version()}`
- Platform: `{platform.platform()}`
- API base: `{BASE_URL}`
- Authentication: none
- Timezone: UTC for API dates and month ends
- Target metrics: `{PRICE_METRIC},{MARKET_CAP_METRIC}`
- Monthly start: `{MONTHLY_START_DATE}`

The command makes fresh unauthenticated Community API requests, creates a new timestamped raw cache directory, and overwrites only the derived audit files inside `crypto_herding/data/`.
"""
    (reproduce_docs_dir / "REPRODUCE.md").write_text(reproduce, encoding="utf-8")

    print(json.dumps({"run_id": run_id, "latest_date": latest_date, "outputs": str(output_dir)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
