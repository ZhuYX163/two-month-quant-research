# -*- coding: utf-8 -*-
"""PEAD four-day CAR data-feasibility test.

This script validates one data chain only:
adjusted daily prices + earnings-announcement dates -> DHS [-2,+1] CAR.
It is not a formal PEAD factor replication.
"""

import json
import os
import urllib.request
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf


warnings.filterwarnings("ignore", category=FutureWarning, module="yfinance")
warnings.filterwarnings("ignore", message=".*auto_adjust.*")

FMP_API_KEY = os.environ.get("FMP_API_KEY", "")

PEAD_TICKERS = [
    "AAPL", "MSFT",  # large capitalization
    "AMD", "SBUX",  # mid capitalization
    "ETSY", "ROKU",  # smaller/high-volatility
    "KO", "WMT",  # defensive/other
]
MARKET_INDEX = "^GSPC"
PEAD_START, PEAD_END = "2020-07-01", "2025-07-01"
MODULE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = MODULE_DIR / "outputs"
OUTPUT_PATH = OUTPUT_DIR / "pead_sample_car.csv"
AUDIT_PATH = OUTPUT_DIR / "pead_car_audit.csv"


def download_prices(tickers, start, end):
    """Download adjusted closing prices from Yahoo Finance."""
    data = yf.download(
        tickers,
        start=start,
        end=end,
        auto_adjust=True,
        progress=False,
    )["Close"]
    if isinstance(data, pd.Series):
        name = tickers[0] if isinstance(tickers, list) else tickers
        data = data.to_frame(name)
    data = data.dropna(how="all")
    if data.empty:
        raise RuntimeError(
            "Yahoo Finance returned no usable price data; "
            "check network access and ticker symbols."
        )
    return data


def simple_returns(prices):
    """Calculate decimal simple returns without filling missing prices."""
    return prices.pct_change(fill_method=None).dropna(how="all")


def parse_earnings_rows(rows, today=None):
    """Keep unique completed historical announcement dates."""
    cutoff = pd.Timestamp.now() if today is None else pd.Timestamp(today)
    announcements = set()
    for row in rows:
        if not row.get("date") or row.get("epsActual") is None:
            continue
        announcement = pd.to_datetime(row["date"])
        if announcement <= cutoff:
            announcements.add(announcement)
    return sorted(announcements)


def get_earnings_events_fmp(ticker, api_key):
    """Get completed historical earnings events from FMP Stable Earnings."""
    url = (
        "https://financialmodelingprep.com/stable/earnings"
        f"?symbol={ticker}&apikey={api_key}"
    )
    with urllib.request.urlopen(url, timeout=15) as response:
        rows = json.loads(response.read())
    if isinstance(rows, dict):
        raise RuntimeError(f"FMP returned an error: {rows}")
    return parse_earnings_rows(rows)


def calculate_event(stock_ret, mkt_ret, ann_date):
    """Calculate DHS market-adjusted CAR over trading days [-2,+1]."""
    calendar = mkt_ret.index
    position = calendar.searchsorted(pd.Timestamp(ann_date))
    if position - 2 < 0 or position + 1 >= len(calendar):
        return {
            "status": "rejected",
            "rejection_reason": "outside_price_range",
            "valid_return_days": 0,
            "car_4day_decimal": np.nan,
            "daily_rows": [],
        }

    window = calendar[position - 2 : position + 2]
    event_returns = pd.concat(
        [stock_ret.reindex(window), mkt_ret.reindex(window)], axis=1
    )
    valid = event_returns.notna().all(axis=1)
    valid_return_days = int(valid.sum())
    daily_rows = []
    for relative_day, (trading_date, values) in zip(
        [-2, -1, 0, 1], event_returns.iterrows()
    ):
        is_valid = bool(valid.loc[trading_date])
        daily_rows.append(
            {
                "relative_day": relative_day,
                "trading_date": trading_date.date(),
                "stock_return": values.iloc[0],
                "market_return": values.iloc[1],
                "abnormal_return": (
                    values.iloc[0] - values.iloc[1] if is_valid else np.nan
                ),
            }
        )
    if valid_return_days < 2:
        return {
            "status": "rejected",
            "rejection_reason": "fewer_than_2_valid_return_days",
            "valid_return_days": valid_return_days,
            "car_4day_decimal": np.nan,
            "daily_rows": daily_rows,
        }

    abnormal_returns = (
        event_returns.loc[valid].iloc[:, 0]
        - event_returns.loc[valid].iloc[:, 1]
    )
    return {
        "status": "valid",
        "rejection_reason": "",
        "valid_return_days": valid_return_days,
        "car_4day_decimal": abnormal_returns.sum(),
        "daily_rows": daily_rows,
    }


def four_day_car(stock_ret, mkt_ret, ann_date):
    """Return the CAR value only; retained as a small compatibility wrapper."""
    return calculate_event(stock_ret, mkt_ret, ann_date)["car_4day_decimal"]


def format_car_columns(data):
    """Format CAR columns independently for CSV storage."""
    output = data.copy()
    output["car_4day_decimal"] = output["car_4day_decimal"].map(
        lambda value: "" if pd.isna(value) else f"{value:.10f}"
    )
    output["car_4day_pct"] = output["car_4day_pct"].map(
        lambda value: "" if pd.isna(value) else f"{value:.2f}"
    )
    return output


def run_pead_test():
    if not FMP_API_KEY:
        raise SystemExit(
            "FMP_API_KEY not found. Set it before running; "
            "yfinance earnings-date fallback is disabled."
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("PEAD four-day CAR data-chain test")
    print("=" * 60)

    print(
        f"\n[1/3] Downloading {len(PEAD_TICKERS)} stocks and {MARKET_INDEX} "
        f"({PEAD_START} to {PEAD_END}) ..."
    )
    prices = download_prices(
        PEAD_TICKERS + [MARKET_INDEX], PEAD_START, PEAD_END
    )
    returns = simple_returns(prices)
    market_returns = returns[MARKET_INDEX]
    print(
        f"      {prices.shape[0]} trading days x {prices.shape[1]} series; "
        f"missing ratio {prices.isna().mean().mean():.1%}"
    )

    print("\n[2/3] Getting completed earnings events from FMP ...")
    earnings = {}
    for ticker in PEAD_TICKERS:
        events = get_earnings_events_fmp(ticker, FMP_API_KEY)
        earnings[ticker] = events
        date_range = (
            f"{events[0].date()} to {events[-1].date()}"
            if events
            else "none"
        )
        print(f"      {ticker:6s}: {len(events):3d} events ({date_range})")

    print("\n[3/3] Calculating DHS [-2,+1] market-adjusted CAR ...")
    rows = []
    audit_rows = []
    rejection_reasons = Counter()
    received_count = sum(len(events) for events in earnings.values())
    for ticker in PEAD_TICKERS:
        for announcement in earnings[ticker]:
            result = calculate_event(
                returns[ticker], market_returns, announcement
            )
            if result["status"] == "valid":
                car = result["car_4day_decimal"]
                rows.append(
                    {
                        "ticker": ticker,
                        "announcement": announcement.date(),
                        "valid_return_days": result["valid_return_days"],
                        "car_4day_decimal": car,
                        "car_4day_pct": 100 * car,
                    }
                )
            else:
                rejection_reasons[result["rejection_reason"]] += 1

            daily_rows = result["daily_rows"] or [
                {
                    "relative_day": np.nan,
                    "trading_date": "",
                    "stock_return": np.nan,
                    "market_return": np.nan,
                    "abnormal_return": np.nan,
                }
            ]
            for daily in daily_rows:
                audit_rows.append(
                    {
                        "ticker": ticker,
                        "announcement": announcement.date(),
                        "status": result["status"],
                        "rejection_reason": result["rejection_reason"],
                        "valid_return_days": result["valid_return_days"],
                        **daily,
                        "car_4day_decimal": result["car_4day_decimal"],
                        "car_4day_pct": 100 * result["car_4day_decimal"],
                    }
                )

    car_data = pd.DataFrame(
        rows,
        columns=[
            "ticker",
            "announcement",
            "valid_return_days",
            "car_4day_decimal",
            "car_4day_pct",
        ],
    ).sort_values(["ticker", "announcement"])
    audit_data = pd.DataFrame(
        audit_rows,
        columns=[
            "ticker",
            "announcement",
            "status",
            "rejection_reason",
            "valid_return_days",
            "relative_day",
            "trading_date",
            "stock_return",
            "market_return",
            "abnormal_return",
            "car_4day_decimal",
            "car_4day_pct",
        ],
    ).sort_values(["ticker", "announcement", "relative_day"])
    format_car_columns(car_data).to_csv(
        OUTPUT_PATH, index=False, float_format="%.10f"
    )
    format_car_columns(audit_data).to_csv(
        AUDIT_PATH, index=False, float_format="%.10f"
    )
    print(car_data.tail(12).to_string(index=False))
    rejected_count = received_count - len(car_data)
    print(
        f"\nEvents received: {received_count}; valid: {len(car_data)}; "
        f"rejected: {rejected_count}"
    )
    for reason, count in sorted(rejection_reasons.items()):
        print(f"  rejected/{reason}: {count}")
    print(f"Saved valid CAR records to {OUTPUT_PATH}")
    print(f"Saved all-event audit details to {AUDIT_PATH}")
    print("Known limitations:")
    print("  - eight-stock convenience sample; not a formal universe")
    print("  - Yahoo data excludes delisted stocks")
    print("  - S&P 500 is a simplified abnormal-return benchmark")
    print("  - FMP announcement dates need manual spot checks")


if __name__ == "__main__":
    run_pead_test()
