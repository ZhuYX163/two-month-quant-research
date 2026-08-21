# PEAD Data-Feasibility Experiment

This component tests whether an eight-stock data chain can produce a four-trading-day cumulative abnormal return (CAR) around earnings announcements.

## What the code does

1. Reads an `FMP_API_KEY` from the environment and stops if it is absent.
2. Downloads adjusted prices for eight stocks and the S&P 500 index through `yfinance`.
3. Retrieves completed earnings dates from FMP.
4. Computes simple daily stock and market returns.
5. Uses the DHS `[-2, +1]` trading-day event window.
6. Sums stock return minus market return across valid days to obtain CAR.
7. Writes a valid-event table and a row-level audit table.

The original run produced 160 valid CAR events. This confirms that the event-level calculation works; it does not establish that a monthly PEAD factor can be reproduced.

## Why the replication stopped

A separate May 2025 formation-date audit examined 2,930 current NYSE candidates. Only 66 were processed before the free FMP allowance stopped the run, and none returned usable historical market equity. Exact portfolio formation also needs a point-in-time security universe, delisting history, historical classifications, and historical market equity. Those requirements could not be supported by the free sources, so the project did not replace them with synthetic data or present an approximate factor as a replication.

## Files

- `pead_car.py` — live eight-stock CAR calculation.
- `coverage_audit.py` — one-month NYSE data-access feasibility audit.
- `outputs/pead_sample_car.csv` — valid event-level CARs.
- `outputs/pead_car_audit.csv` — every event and daily return component.
- `audits/` — measured endpoint coverage and exclusion reasons.

## Run

```bash
export FMP_API_KEY="your-key-here"
python pead_feasibility/pead_car.py
python -m pytest pead_feasibility/tests
```

The API key is never written to disk by the code.

