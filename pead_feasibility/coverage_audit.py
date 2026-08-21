# -*- coding: utf-8 -*-
"""One-month FMP/Yahoo NYSE coverage feasibility audit.

This script measures real-data coverage only. It does not calculate NYSE
breakpoints, portfolio returns, or a formal DHS PEAD factor.
"""

import csv
import io
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf


FORMATION_MONTH_END = pd.Timestamp("2025-05-30")
PORTFOLIO_MONTH = "2025-06"
MARKET_INDEX = "^GSPC"
MODULE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = MODULE_DIR / "audits"
RAW_DIR = OUTPUT_DIR / "raw" / FORMATION_MONTH_END.date().isoformat()
YAHOO_DIR = OUTPUT_DIR / "yahoo" / FORMATION_MONTH_END.date().isoformat()
DEFAULT_MAX_CALLS = 200
NASDAQ_TRADER_OTHERLISTED_URL = (
    "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt"
)

DETAIL_COLUMNS = [
    "formation_month_end",
    "portfolio_month",
    "symbol",
    "company_name",
    "universe_source",
    "exchange",
    "security_type",
    "security_type_status",
    "point_in_time_universe_status",
    "profile_http_status",
    "sector",
    "industry",
    "ipo_date",
    "listed_by_formation_date",
    "is_financial",
    "classification_usable",
    "market_cap_http_status",
    "market_cap_date",
    "market_cap",
    "market_cap_usable",
    "earnings_http_status",
    "latest_announcement_as_of_cutoff",
    "announcement_within_six_months",
    "announcement_at_least_two_trading_days_before_cutoff",
    "earnings_usable",
    "yahoo_price_status",
    "valid_return_pairs",
    "car_ready",
    "coverage_status",
    "exclusion_reason",
]

SUMMARY_COLUMNS = [
    "formation_month_end",
    "metric",
    "count",
    "rate",
    "status",
    "note",
]


class RunBudgetReached(RuntimeError):
    """Raised before an uncached request would exceed the run budget."""


class CallBudget:
    """Count uncached FMP requests made during one run."""

    def __init__(self, max_calls):
        if max_calls < 0:
            raise ValueError("max_calls cannot be negative")
        self.max_calls = int(max_calls)
        self.calls_made = 0

    @property
    def remaining(self):
        return self.max_calls - self.calls_made

    def consume(self):
        if self.remaining <= 0:
            raise RunBudgetReached("FMP uncached-call budget reached")
        self.calls_made += 1


def normalize_exchange(value):
    """Normalize the two NYSE labels used by FMP."""
    text = "" if value is None else str(value).strip().upper()
    if text in {"NYSE", "NEW YORK STOCK EXCHANGE"}:
        return "NYSE"
    return text


def security_type_status(value):
    """Classify stated FMP security types without guessing missing values."""
    text = "" if value is None else str(value).strip().lower()
    if not text:
        return "unconfirmed"
    if text in {"stock", "common stock"}:
        return "known_eligible"
    return "known_ineligible"


def build_current_nyse_candidates(rows):
    """Keep current FMP directory rows labeled NYSE, including unknown types."""
    candidates = []
    for row in rows:
        exchange = normalize_exchange(
            row.get("exchangeShortName") or row.get("exchange")
        )
        symbol = str(row.get("symbol") or "").strip()
        if exchange != "NYSE" or not symbol:
            continue
        candidates.append(
            {
                "symbol": symbol,
                "company_name": row.get("name", ""),
                "exchange": exchange,
                "security_type": row.get("type", ""),
                "security_type_status": security_type_status(row.get("type")),
                "universe_source": "fmp_current_stock_list",
                "point_in_time_universe_status": "current_list_not_historical",
            }
        )
    columns = [
        "symbol",
        "company_name",
        "exchange",
        "security_type",
        "security_type_status",
        "universe_source",
        "point_in_time_universe_status",
    ]
    return (
        pd.DataFrame(candidates, columns=columns)
        .drop_duplicates("symbol")
        .sort_values("symbol")
        .reset_index(drop=True)
    )


def parse_nasdaq_trader_otherlisted(text):
    """Build a current NYSE candidate table from Nasdaq Trader's directory."""
    candidates = []
    reader = csv.DictReader(io.StringIO(text), delimiter="|")
    for source in reader:
        row = {
            str(key).strip(): str(value or "").strip()
            for key, value in source.items()
        }
        symbol = row.get("ACT Symbol", "")
        if symbol.startswith("File Creation Time"):
            continue
        if (
            not symbol
            or row.get("Exchange") != "N"
            or row.get("Test Issue") != "N"
        ):
            continue
        is_etf = row.get("ETF") == "Y"
        candidates.append(
            {
                "symbol": symbol,
                "company_name": row.get("Security Name", ""),
                "exchange": "NYSE",
                "security_type": "etf" if is_etf else "non_etf_unconfirmed",
                "security_type_status": (
                    "known_ineligible" if is_etf else "provisional_non_etf"
                ),
                "universe_source": "nasdaq_trader_current_otherlisted",
                "point_in_time_universe_status": "current_list_not_historical",
            }
        )
    columns = [
        "symbol",
        "company_name",
        "exchange",
        "security_type",
        "security_type_status",
        "universe_source",
        "point_in_time_universe_status",
    ]
    return (
        pd.DataFrame(candidates, columns=columns)
        .drop_duplicates("symbol")
        .sort_values("symbol")
        .reset_index(drop=True)
    )


def get_nasdaq_trader_nyse_candidates(cache_path):
    """Read or download the official current other-exchange symbol directory."""
    cache_path = Path(cache_path)
    source = "cache"
    if cache_path.exists():
        text = cache_path.read_text(encoding="utf-8-sig")
    else:
        source = "network"
        request = urllib.request.Request(
            NASDAQ_TRADER_OTHERLISTED_URL,
            headers={"User-Agent": "Mozilla/5.0 PEAD coverage audit"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status = int(response.status)
                text = response.read().decode("utf-8-sig")
        except urllib.error.HTTPError as exc:
            return {
                "http_status": int(exc.code),
                "candidates": pd.DataFrame(),
                "source": source,
                "error": str(exc.reason or f"HTTP {exc.code}"),
            }
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return {
                "http_status": 0,
                "candidates": pd.DataFrame(),
                "source": source,
                "error": type(exc).__name__,
            }
        if status != 200:
            return {
                "http_status": status,
                "candidates": pd.DataFrame(),
                "source": source,
                "error": f"HTTP {status}",
            }
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(text, encoding="utf-8")

    candidates = parse_nasdaq_trader_otherlisted(text)
    return {
        "http_status": 200,
        "candidates": candidates,
        "source": source,
        "error": "" if not candidates.empty else "no_nyse_candidates",
    }


def select_exact_market_cap(rows, formation_date):
    """Select positive market equity observed on the exact formation date."""
    if not isinstance(rows, list):
        return {"status": "malformed_response", "market_cap_date": "", "market_cap": None}
    if not rows:
        return {"status": "empty_response", "market_cap_date": "", "market_cap": None}
    target = pd.Timestamp(formation_date).normalize()
    exact_rows = []
    malformed = False
    for row in rows:
        try:
            row_date = pd.Timestamp(row.get("date")).normalize()
        except (TypeError, ValueError):
            malformed = True
            continue
        if row_date == target:
            exact_rows.append(row)
    if not exact_rows:
        status = "malformed_response" if malformed and len(rows) == 1 else "missing_exact_formation_date"
        return {"status": status, "market_cap_date": "", "market_cap": None}
    try:
        value = float(exact_rows[0].get("marketCap"))
    except (TypeError, ValueError):
        return {"status": "malformed_response", "market_cap_date": target.date().isoformat(), "market_cap": None}
    if value <= 0:
        return {"status": "nonpositive_market_cap", "market_cap_date": target.date().isoformat(), "market_cap": value}
    return {"status": "usable", "market_cap_date": target.date().isoformat(), "market_cap": value}


def select_latest_completed_earnings(rows, formation_date):
    """Select the latest completed FMP earnings row on or before cutoff."""
    if not isinstance(rows, list):
        return {"status": "malformed_response", "announcement_date": "", "row": None}
    if not rows:
        return {"status": "empty_response", "announcement_date": "", "row": None}
    cutoff = pd.Timestamp(formation_date).normalize()
    completed = []
    for row in rows:
        if row.get("epsActual") is None:
            continue
        try:
            announcement = pd.Timestamp(row.get("date")).normalize()
        except (TypeError, ValueError):
            continue
        if announcement <= cutoff:
            completed.append((announcement, row))
    if not completed:
        return {"status": "no_completed_announcement_as_of_cutoff", "announcement_date": "", "row": None}
    announcement, row = max(completed, key=lambda item: item[0])
    return {"status": "usable", "announcement_date": announcement.date().isoformat(), "row": row}


def _cache_result(cache_path, endpoint, params, status, rows, error):
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    envelope = {
        "endpoint": endpoint,
        "params": params,
        "http_status": status,
        "rows": rows,
        "error": error,
    }
    cache_path.write_text(json.dumps(envelope, indent=2), encoding="utf-8")
    return envelope


def fmp_get_json(endpoint, params, api_key, cache_path, budget):
    """Read one secret-safe cached FMP response or make one budgeted request."""
    cache_path = Path(cache_path)
    if cache_path.exists():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if cached.get("http_status") not in {403, 429, 0}:
            cached.update({"source": "cache", "stop_run": False})
            return cached

    budget.consume()
    url = "https://financialmodelingprep.com/stable/" + endpoint
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"apikey": api_key})

    status = 0
    rows = []
    error_text = ""
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            status = int(response.status)
            payload = json.loads(response.read())
        if status == 200 and isinstance(payload, list):
            rows = payload
        else:
            error_text = "malformed_200_response"
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        error_text = str(exc.reason or f"HTTP {status}")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        error_text = type(exc).__name__
    except (json.JSONDecodeError, UnicodeDecodeError):
        error_text = "invalid_json_response"

    result = _cache_result(
        cache_path, endpoint, params, status, rows, error_text
    )
    result.update(
        {
            "source": "network",
            "stop_run": status in {403, 429, 0},
        }
    )
    return result


def _safe_symbol(symbol):
    return str(symbol).replace("/", "_").replace(":", "_").replace("\\", "_")


def _empty_detail_row(candidate):
    candidate_ipo = candidate.get("ipo_date", "")
    if pd.isna(candidate_ipo):
        candidate_ipo = ""
    listed_by_cutoff = candidate.get("listed_by_formation_date", "")
    if pd.isna(listed_by_cutoff):
        listed_by_cutoff = ""
    row = {column: "" for column in DETAIL_COLUMNS}
    row.update(
        {
            "formation_month_end": FORMATION_MONTH_END.date().isoformat(),
            "portfolio_month": PORTFOLIO_MONTH,
            "symbol": candidate["symbol"],
            "company_name": candidate.get("company_name", ""),
            "universe_source": candidate.get("universe_source", ""),
            "exchange": candidate.get("exchange", ""),
            "security_type": candidate.get("security_type", ""),
            "security_type_status": candidate.get("security_type_status", ""),
            "point_in_time_universe_status": candidate.get(
                "point_in_time_universe_status", ""
            ),
            "is_financial": False,
            "ipo_date": candidate_ipo,
            "listed_by_formation_date": listed_by_cutoff,
            "classification_usable": False,
            "market_cap_usable": False,
            "announcement_within_six_months": False,
            "announcement_at_least_two_trading_days_before_cutoff": False,
            "earnings_usable": False,
            "valid_return_pairs": 0,
            "car_ready": False,
            "coverage_status": "processing",
        }
    )
    return row


def _build_delisted_candidates(rows):
    """Use only delisted rows that explicitly establish NYSE membership at cutoff."""
    candidates = []
    cutoff = FORMATION_MONTH_END.normalize()
    for source in rows if isinstance(rows, list) else []:
        exchange = normalize_exchange(
            source.get("exchangeShortName") or source.get("exchange")
        )
        symbol = str(source.get("symbol") or "").strip()
        try:
            listed = pd.Timestamp(source.get("ipoDate")).normalize()
            delisted = pd.Timestamp(source.get("delistedDate")).normalize()
        except (TypeError, ValueError):
            continue
        if exchange != "NYSE" or not symbol or not (listed <= cutoff <= delisted):
            continue
        candidates.append(
            {
                "symbol": symbol,
                "company_name": source.get("companyName") or source.get("name", ""),
                "exchange": exchange,
                "security_type": source.get("type", ""),
                "security_type_status": security_type_status(source.get("type")),
                "universe_source": "fmp_delisted_companies",
                "point_in_time_universe_status": "dates_and_exchange_observed",
                "ipo_date": listed.date().isoformat(),
                "listed_by_formation_date": True,
            }
        )
    return pd.DataFrame(
        candidates,
        columns=[
            "symbol",
            "company_name",
            "exchange",
            "security_type",
            "security_type_status",
            "universe_source",
            "point_in_time_universe_status",
            "ipo_date",
            "listed_by_formation_date",
        ],
    )


def collect_delisted_rows(api_key, budget):
    """Collect all accessible delisted pages until FMP returns a short page."""
    page_size = 100
    rows = []
    page = 0
    while True:
        try:
            result = fmp_get_json(
                "delisted-companies",
                {"page": page, "limit": page_size},
                api_key,
                RAW_DIR / f"delisted-companies-page-{page:04d}.json",
                budget,
            )
        except RunBudgetReached:
            return {
                "http_status": "not_requested_call_budget",
                "rows": rows,
                "complete": False,
                "stop_run": True,
                "pages_retrieved": page,
            }
        if result.get("http_status") != 200:
            return {
                **result,
                "rows": rows,
                "complete": False,
                "pages_retrieved": page,
            }
        page_rows = result.get("rows", [])
        rows.extend(page_rows)
        page += 1
        if len(page_rows) < page_size:
            return {
                "http_status": 200,
                "rows": rows,
                "complete": True,
                "stop_run": False,
                "pages_retrieved": page,
            }


def _is_financial_fmp(sector, industry):
    sector_text = str(sector or "").strip().lower()
    industry_text = str(industry or "").strip().lower()
    terms = ("bank", "insurance", "financial", "broker", "credit")
    return sector_text == "financial services" or any(
        term in industry_text for term in terms
    )


def _fmp_exclusion_reason(row, market_cap_status, earnings_status):
    if row["security_type_status"] == "known_ineligible":
        return "known_non_common_security"
    if row["security_type_status"] == "unconfirmed":
        return "security_type_unconfirmed"
    if row["listed_by_formation_date"] is False:
        return "ipo_after_formation_date"
    if not row["classification_usable"]:
        status = row["profile_http_status"]
        return (
            f"profile_http_{status}"
            if status not in {"", 200, "200"}
            else "classification_unavailable"
        )
    if row["is_financial"]:
        return "financial_firm"
    if row["market_cap_http_status"] != 200:
        return f"market_cap_http_{row['market_cap_http_status']}"
    if market_cap_status != "usable":
        return market_cap_status
    if row["earnings_http_status"] != 200:
        return f"earnings_http_{row['earnings_http_status']}"
    if earnings_status != "usable":
        return earnings_status
    return ""


def collect_fmp_coverage(api_key, budget):
    """Collect resumable FMP coverage while retaining every candidate row."""
    started = datetime.now(timezone.utc).isoformat()
    limitations = [
        "current_stock_list_is_not_a_historical_nyse_constituent_file",
        "financial_filter_uses_current_fmp_sector_industry_not_historical_sic",
    ]
    stopped_reason = ""

    try:
        stock_result = fmp_get_json(
            "stock-list", {}, api_key, RAW_DIR / "stock-list.json", budget
        )
    except RunBudgetReached:
        stock_result = {"http_status": "", "rows": [], "stop_run": True}
        stopped_reason = "fmp_call_budget_reached_before_stock_list"

    if stock_result.get("http_status") == 200:
        current = build_current_nyse_candidates(stock_result["rows"])
    elif stock_result.get("http_status") == 402:
        fallback = get_nasdaq_trader_nyse_candidates(
            RAW_DIR / "nasdaq-trader-otherlisted.txt"
        )
        if fallback.get("http_status") == 200 and not fallback["candidates"].empty:
            current = fallback["candidates"]
            limitations.append(
                "fmp_stock_list_http_402_used_nasdaq_trader_current_fallback"
            )
        else:
            stopped_reason = (
                f"nasdaq_trader_universe_http_{fallback.get('http_status')}"
            )
            current = pd.DataFrame()
    else:
        current = pd.DataFrame()
        stopped_reason = stopped_reason or f"stock_list_http_{stock_result.get('http_status')}"

    if current.empty:
        stopped_reason = stopped_reason or "current_universe_empty"
        manifest = {
            "formation_month_end": FORMATION_MONTH_END.date().isoformat(),
            "run_started_at": started,
            "run_completed_at": datetime.now(timezone.utc).isoformat(),
            "calls_made": budget.calls_made,
            "candidate_count": 0,
            "processed_count": 0,
            "run_complete": False,
            "stopped_reason": stopped_reason,
            "universe_limitations": limitations,
        }
        return pd.DataFrame(columns=DETAIL_COLUMNS), manifest
    delisted_result = collect_delisted_rows(api_key, budget)
    if not delisted_result.get("complete"):
        limitations.append(f"delisted_endpoint_http_{delisted_result.get('http_status')}")
    if delisted_result.get("http_status") == "not_requested_call_budget":
        stopped_reason = "fmp_call_budget_reached"
    delisted = _build_delisted_candidates(delisted_result.get("rows", []))
    candidates = pd.concat([current, delisted], ignore_index=True)
    if not candidates.empty:
        candidates = (
            candidates.sort_values(["symbol", "universe_source"])
            .drop_duplicates("symbol", keep="first")
            .sort_values("symbol")
            .reset_index(drop=True)
        )

    detail_rows = []
    stop_processing = bool(stopped_reason) or bool(delisted_result.get("stop_run"))
    if delisted_result.get("stop_run") and not stopped_reason:
        stopped_reason = f"delisted_endpoint_http_{delisted_result.get('http_status')}"

    for candidate in candidates.to_dict("records"):
        row = _empty_detail_row(candidate)
        if stop_processing:
            row["coverage_status"] = "not_processed_call_budget" if "budget" in stopped_reason else "not_processed_fmp_stop"
            row["exclusion_reason"] = row["coverage_status"]
            detail_rows.append(row)
            continue

        cache_dir = RAW_DIR / "symbols" / _safe_symbol(candidate["symbol"])
        params = {"symbol": candidate["symbol"]}
        profile = {"http_status": "", "rows": [], "stop_run": False}
        market_cap = {"http_status": "", "rows": [], "stop_run": False}
        earnings = {"http_status": "", "rows": [], "stop_run": False}
        try:
            profile = fmp_get_json(
                "profile", params, api_key, cache_dir / "profile.json", budget
            )
            if not profile.get("stop_run"):
                market_cap = fmp_get_json(
                    "historical-market-capitalization",
                    {
                        **params,
                        "from": FORMATION_MONTH_END.date().isoformat(),
                        "to": FORMATION_MONTH_END.date().isoformat(),
                    },
                    api_key,
                    cache_dir / "historical-market-capitalization.json",
                    budget,
                )
            if not profile.get("stop_run") and not market_cap.get("stop_run"):
                earnings = fmp_get_json(
                    "earnings", params, api_key, cache_dir / "earnings.json", budget
                )
        except RunBudgetReached:
            row["coverage_status"] = "not_processed_call_budget"
            row["exclusion_reason"] = "not_processed_call_budget"
            detail_rows.append(row)
            stop_processing = True
            stopped_reason = "fmp_call_budget_reached"
            continue

        response_stop = next(
            (result for result in (profile, market_cap, earnings) if result.get("stop_run")),
            None,
        )
        if response_stop is not None:
            stopped_reason = f"fmp_http_{response_stop.get('http_status')}"
            stop_processing = True

        row["profile_http_status"] = profile.get("http_status", "")
        profile_row = profile.get("rows", [])[0] if profile.get("rows") else {}
        row["sector"] = profile_row.get("sector", "")
        row["industry"] = profile_row.get("industry", "")
        profile_ipo = profile_row.get("ipoDate") or row["ipo_date"]
        if profile_ipo and not pd.isna(profile_ipo):
            try:
                ipo_date = pd.Timestamp(profile_ipo).normalize()
                row["ipo_date"] = ipo_date.date().isoformat()
                row["listed_by_formation_date"] = (
                    ipo_date <= FORMATION_MONTH_END.normalize()
                )
                if candidate["universe_source"] == "fmp_current_stock_list":
                    row["point_in_time_universe_status"] = (
                        "profile_ipo_date_supports_pre_cutoff_listing"
                        if row["listed_by_formation_date"]
                        else "profile_ipo_date_is_after_cutoff"
                    )
            except (TypeError, ValueError):
                row["ipo_date"] = ""
        row["classification_usable"] = bool(row["sector"] or row["industry"])
        row["is_financial"] = _is_financial_fmp(row["sector"], row["industry"])

        row["market_cap_http_status"] = market_cap.get("http_status", "")
        market_selection = select_exact_market_cap(
            market_cap.get("rows", []), FORMATION_MONTH_END
        )
        row["market_cap_date"] = market_selection["market_cap_date"]
        row["market_cap"] = market_selection["market_cap"]
        row["market_cap_usable"] = market_selection["status"] == "usable"

        row["earnings_http_status"] = earnings.get("http_status", "")
        earnings_selection = select_latest_completed_earnings(
            earnings.get("rows", []), FORMATION_MONTH_END
        )
        row["latest_announcement_as_of_cutoff"] = earnings_selection[
            "announcement_date"
        ]
        row["earnings_usable"] = earnings_selection["status"] == "usable"
        row["exclusion_reason"] = _fmp_exclusion_reason(
            row, market_selection["status"], earnings_selection["status"]
        )
        row["coverage_status"] = "excluded" if row["exclusion_reason"] else "fmp_ready"
        detail_rows.append(row)

    detail = pd.DataFrame(detail_rows, columns=DETAIL_COLUMNS)
    processed_count = int(
        (~detail["coverage_status"].astype(str).str.startswith("not_processed")).sum()
    ) if not detail.empty else 0
    manifest = {
        "formation_month_end": FORMATION_MONTH_END.date().isoformat(),
        "run_started_at": started,
        "run_completed_at": datetime.now(timezone.utc).isoformat(),
        "calls_made": budget.calls_made,
        "candidate_count": len(detail),
        "processed_count": processed_count,
        "run_complete": not stop_processing,
        "stopped_reason": stopped_reason,
        "universe_limitations": limitations,
    }
    return detail, manifest


def download_price_chunk(symbols, start, end):
    """Download adjusted Yahoo closes for one stock chunk plus the market."""
    requested = list(dict.fromkeys([*symbols, MARKET_INDEX]))
    data = yf.download(
        requested,
        start=start,
        end=end,
        auto_adjust=True,
        progress=False,
    )
    if isinstance(data.columns, pd.MultiIndex):
        close = data["Close"]
    elif "Close" in data.columns:
        close = data[["Close"]].rename(columns={"Close": requested[0]})
    else:
        close = data
    if isinstance(close, pd.Series):
        close = close.to_frame(requested[0])
    close.index = pd.to_datetime(close.index).tz_localize(None)
    return close.sort_index().dropna(how="all")


def _combine_price_chunks(chunks):
    combined = pd.DataFrame()
    for chunk in chunks:
        for column in chunk.columns:
            if column in combined:
                combined[column] = combined[column].combine_first(chunk[column])
            else:
                combined[column] = chunk[column]
    return combined.sort_index()


def assess_yahoo_coverage(detail):
    """Assess whether each FMP-ready latest event has valid DHS CAR inputs."""
    result = detail.copy().reset_index(drop=True)
    cutoff = FORMATION_MONTH_END.normalize()
    six_month_boundary = cutoff - pd.DateOffset(months=6)
    eligible_indices = []

    for index, row in result.iterrows():
        if row.get("coverage_status") != "fmp_ready" or row.get("exclusion_reason"):
            continue
        try:
            announcement = pd.Timestamp(
                row["latest_announcement_as_of_cutoff"]
            ).normalize()
        except (TypeError, ValueError):
            result.at[index, "coverage_status"] = "excluded"
            result.at[index, "exclusion_reason"] = "malformed_announcement_date"
            continue
        within_six_months = announcement >= six_month_boundary
        result.at[index, "announcement_within_six_months"] = within_six_months
        if not within_six_months:
            result.at[index, "coverage_status"] = "excluded"
            result.at[index, "exclusion_reason"] = (
                "latest_announcement_older_than_six_months"
            )
            continue
        eligible_indices.append(index)

    if not eligible_indices:
        return result

    symbols = result.loc[eligible_indices, "symbol"].astype(str).tolist()
    chunks = []
    for position in range(0, len(symbols), 100):
        chunks.append(
            download_price_chunk(
                symbols[position : position + 100],
                "2024-11-15",
                "2025-06-03",
            )
        )
    prices = _combine_price_chunks(chunks)
    if MARKET_INDEX not in prices:
        for index in eligible_indices:
            result.at[index, "yahoo_price_status"] = "market_index_unavailable"
            result.at[index, "coverage_status"] = "excluded"
            result.at[index, "exclusion_reason"] = "yahoo_no_market_price_series"
        return result

    market_prices = prices[MARKET_INDEX].dropna()
    calendar = pd.DatetimeIndex(market_prices.index)
    returns = prices.pct_change(fill_method=None)

    for index in eligible_indices:
        symbol = str(result.at[index, "symbol"])
        announcement = pd.Timestamp(
            result.at[index, "latest_announcement_as_of_cutoff"]
        ).normalize()
        trading_days_after = int(
            ((calendar > announcement) & (calendar <= cutoff)).sum()
        )
        two_days_before_cutoff = trading_days_after >= 2
        result.at[
            index, "announcement_at_least_two_trading_days_before_cutoff"
        ] = two_days_before_cutoff
        if not two_days_before_cutoff:
            result.at[index, "yahoo_price_status"] = "not_assessed_event_too_close"
            result.at[index, "coverage_status"] = "excluded"
            result.at[index, "exclusion_reason"] = (
                "latest_announcement_too_close_to_month_end"
            )
            continue
        if symbol not in prices or prices[symbol].dropna().empty:
            result.at[index, "yahoo_price_status"] = "no_price_series"
            result.at[index, "coverage_status"] = "excluded"
            result.at[index, "exclusion_reason"] = "yahoo_no_price_series"
            continue

        event_position = calendar.searchsorted(announcement)
        if event_position - 2 < 0 or event_position + 1 >= len(calendar):
            result.at[index, "yahoo_price_status"] = "outside_price_range"
            result.at[index, "coverage_status"] = "excluded"
            result.at[index, "exclusion_reason"] = "outside_price_range"
            continue
        window = calendar[event_position - 2 : event_position + 2]
        paired = pd.concat(
            [returns[symbol].reindex(window), returns[MARKET_INDEX].reindex(window)],
            axis=1,
        )
        valid_pairs = int(paired.notna().all(axis=1).sum())
        result.at[index, "valid_return_pairs"] = valid_pairs
        if valid_pairs < 2:
            result.at[index, "yahoo_price_status"] = "fewer_than_2_valid_return_days"
            result.at[index, "coverage_status"] = "excluded"
            result.at[index, "exclusion_reason"] = "fewer_than_2_valid_return_days"
            continue
        result.at[index, "yahoo_price_status"] = "usable"
        result.at[index, "car_ready"] = True
        result.at[index, "coverage_status"] = "car_ready"
        result.at[index, "exclusion_reason"] = ""

    return result


def _as_bool(series):
    return series.fillna(False).astype(bool)


def build_summary(detail, manifest):
    """Build count/rate rows and enforce full candidate reconciliation."""
    candidate_count = int(manifest.get("candidate_count", len(detail)))
    not_processed = detail["coverage_status"].astype(str).str.startswith(
        "not_processed"
    )
    not_processed_count = int(not_processed.sum())
    processed_count = int(manifest.get("processed_count", candidate_count - not_processed_count))
    car_ready = _as_bool(detail["car_ready"])
    accounted = (
        car_ready
        | detail["exclusion_reason"].fillna("").astype(str).str.strip().ne("")
        | not_processed
    )

    assert len(detail) == detail["symbol"].nunique()
    assert candidate_count == processed_count + not_processed_count
    assert candidate_count == int(accounted.sum())

    counts = {
        "candidate_count": candidate_count,
        "processed_count": processed_count,
        "not_processed_count": not_processed_count,
        "known_common_security_count": int(
            detail["security_type_status"].eq("known_eligible").sum()
        ),
        "known_non_common_security_count": int(
            detail["security_type_status"].eq("known_ineligible").sum()
        ),
        "security_type_unconfirmed_count": int(
            detail["security_type_status"].eq("unconfirmed").sum()
        ),
        "classification_usable_count": int(
            _as_bool(detail["classification_usable"]).sum()
        ),
        "financial_firm_count": int(_as_bool(detail["is_financial"]).sum()),
        "market_cap_http_200_count": int(
            detail["market_cap_http_status"].astype(str).eq("200").sum()
        ),
        "market_cap_usable_count": int(
            _as_bool(detail["market_cap_usable"]).sum()
        ),
        "earnings_http_200_count": int(
            detail["earnings_http_status"].astype(str).eq("200").sum()
        ),
        "earnings_usable_count": int(_as_bool(detail["earnings_usable"]).sum()),
        "yahoo_price_usable_count": int(
            detail["yahoo_price_status"].eq("usable").sum()
        ),
        "car_ready_count": int(car_ready.sum()),
        "coverage_excluded_count": int(
            detail["coverage_status"].eq("excluded").sum()
        ),
        "accounted_candidate_count": int(accounted.sum()),
    }

    for column, label in (
        ("profile_http_status", "profile"),
        ("market_cap_http_status", "market_cap"),
        ("earnings_http_status", "earnings"),
    ):
        for status, count in detail[column].astype(str).value_counts().items():
            if status:
                counts[f"{label}_http_{status}_count"] = int(count)
    for reason, count in detail["exclusion_reason"].astype(str).value_counts().items():
        if reason:
            counts[f"exclusion_reason_{reason}_count"] = int(count)

    rows = []
    denominator = candidate_count or 1
    for metric, count in counts.items():
        rows.append(
            {
                "formation_month_end": FORMATION_MONTH_END.date().isoformat(),
                "metric": metric,
                "count": count,
                "rate": count / denominator,
                "status": "measured",
                "note": "FMP/Yahoo feasibility audit; not an exact DHS/CRSP result",
            }
        )
    return pd.DataFrame(rows, columns=SUMMARY_COLUMNS)


def write_outputs(detail, summary, manifest):
    """Write stable audit outputs; intentionally writes no breakpoint file."""
    date_text = FORMATION_MONTH_END.date().isoformat()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    yahoo_dir = OUTPUT_DIR / "yahoo" / date_text
    yahoo_dir.mkdir(parents=True, exist_ok=True)

    detail.loc[:, DETAIL_COLUMNS].to_csv(
        OUTPUT_DIR / f"nyse_coverage_detail_{date_text}.csv", index=False
    )
    summary.loc[:, SUMMARY_COLUMNS].to_csv(
        OUTPUT_DIR / f"nyse_coverage_summary_{date_text}.csv", index=False
    )
    detail.loc[
        :,
        [
            "formation_month_end",
            "symbol",
            "latest_announcement_as_of_cutoff",
            "announcement_within_six_months",
            "announcement_at_least_two_trading_days_before_cutoff",
            "yahoo_price_status",
            "valid_return_pairs",
            "car_ready",
            "exclusion_reason",
        ],
    ].to_csv(yahoo_dir / "price_coverage.csv", index=False)

    saved_manifest = {
        **manifest,
        "methodology_label": "FMP/Yahoo-covered NYSE coverage feasibility audit",
        "breakpoints_calculated": False,
        "formal_dhs_replication": False,
    }
    (OUTPUT_DIR / f"run_manifest_{date_text}.json").write_text(
        json.dumps(saved_manifest, indent=2, default=str), encoding="utf-8"
    )


def _print_reconciliation(detail, summary, manifest):
    values = summary.set_index("metric")["count"].to_dict()
    print("=" * 68)
    print("FMP/Yahoo NYSE coverage feasibility audit — 2025-05-30")
    print("=" * 68)
    print(f"Candidates:          {int(values.get('candidate_count', 0))}")
    print(f"Processed:           {int(values.get('processed_count', 0))}")
    print(f"FMP calls this run:  {int(manifest.get('calls_made', 0))}")
    print(f"Market cap usable:   {int(values.get('market_cap_usable_count', 0))}")
    print(f"Earnings usable:     {int(values.get('earnings_usable_count', 0))}")
    print(f"CAR-input ready:     {int(values.get('car_ready_count', 0))}")
    reasons = detail["exclusion_reason"].astype(str)
    reasons = reasons[reasons.ne("")].value_counts().head(10)
    if not reasons.empty:
        print("Top exclusions:")
        for reason, count in reasons.items():
            print(f"  {reason}: {count}")
    print(f"Run complete:        {bool(manifest.get('run_complete', False))}")
    if manifest.get("stopped_reason"):
        print(f"Stopped reason:      {manifest['stopped_reason']}")
    print("No breakpoints or PEAD factor were calculated.")
    print("Rerun the same command to reuse cache and continue.")


def run_coverage_audit():
    """Run one resumable real-data coverage audit."""
    api_key = os.environ.get("FMP_API_KEY", "").strip()
    if not api_key:
        raise SystemExit(
            "FMP_API_KEY not found. Set it before running; no earnings or "
            "market-equity fallback is enabled."
        )
    try:
        max_calls = int(os.environ.get("FMP_MAX_CALLS_PER_RUN", DEFAULT_MAX_CALLS))
    except ValueError as exc:
        raise SystemExit("FMP_MAX_CALLS_PER_RUN must be an integer.") from exc
    if max_calls < 0:
        raise SystemExit("FMP_MAX_CALLS_PER_RUN cannot be negative.")

    detail, manifest = collect_fmp_coverage(api_key, CallBudget(max_calls))
    if not detail.empty and detail["coverage_status"].eq("fmp_ready").any():
        try:
            detail = assess_yahoo_coverage(detail)
        except Exception as exc:
            ready = detail["coverage_status"].eq("fmp_ready")
            detail.loc[ready, "coverage_status"] = "excluded"
            detail.loc[ready, "exclusion_reason"] = "yahoo_network_error"
            detail.loc[ready, "yahoo_price_status"] = type(exc).__name__
            manifest["run_complete"] = False
            manifest["stopped_reason"] = "yahoo_network_error"

    summary = build_summary(detail, manifest)
    write_outputs(detail, summary, manifest)
    _print_reconciliation(detail, summary, manifest)


if __name__ == "__main__":
    run_coverage_audit()
