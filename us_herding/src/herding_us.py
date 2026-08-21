import numpy as np
import csv
from datetime import datetime

def to_log_return(simple_return_pct):
    return 100 * np.log(1 + simple_return_pct / 100)

def compute_rm(industry_log_returns):
    return np.mean(industry_log_returns)

def compute_csad(industry_log_returns, rm):
    return np.mean(np.abs(industry_log_returns - rm))

def read_value_weighted_returns(csv_path):
    start_marker = "Average Value Weighted Returns -- Daily"
    end_marker = "Average Equal Weighted Returns -- Daily"

    inside_value_weighted_section = False
    industry_names = None
    dates = []
    returns = []

    with open(csv_path, "r") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row or not any(cell.strip() for cell in row):
                continue

            first_cell = row[0].strip()

            if first_cell == start_marker:
                inside_value_weighted_section = True
                continue

            if not inside_value_weighted_section:
                continue

            if first_cell == end_marker:
                break

            if industry_names is None:
                industry_names = [
                    cell.strip()
                    for cell in row[1:]
                ]

                if len(industry_names) != 49:
                    raise ValueError(
                        f"Expected 49 industries, found {len(industry_names)}"
                    )
                continue

            if len(row) != 50:
                raise ValueError(
                    f"Expected date + 49 returns, found {len(row)} columns"
                )

            if len(first_cell) != 8 or not first_cell.isdigit():
                continue

            date = datetime.strptime(first_cell, "%Y%m%d")

            daily_returns = []

            for cell in row[1:]:
                value = float(cell.strip())

                if value in (-99.99, -999):
                    value = np.nan

                daily_returns.append(value)

            dates.append(date)
            returns.append(daily_returns)

    if not inside_value_weighted_section:
        raise ValueError("Start marker not found in CSV file")

    return (
        np.array(dates),
        industry_names,
        np.array(returns, dtype=float),
    )

def select_date_range(dates, returns, start_date, end_date):
    mask = (dates >= start_date) & (dates <= end_date)
    selected_dates = dates[mask]
    selected_returns = returns[mask]

    if len(selected_dates) == 0:
        raise ValueError("Selected date range contains no observations.")
    if selected_returns.shape != (len(selected_dates), 49):
        raise ValueError("Selected returns must have date rows and 49 columns.")

    return selected_dates, selected_returns

def audit_sample(dates, industry_names, returns):
    START_DATE = np.where(dates == datetime(1989, 4, 25))[0][0]
    END_DATE = np.where(dates == datetime(2009, 4, 24))[0][0]

    sample_dates = dates[START_DATE:END_DATE+1]
    sample_returns = returns[START_DATE:END_DATE+1]

    trading_days = len(sample_dates)
    industry_count = len(industry_names)
    missing_values = int(np.isnan(sample_returns).sum())

    duplicate_dates = (
        len(sample_dates)
        - len(np.unique(sample_dates))
    )

    print(f"开始日期：{sample_dates[0].strftime('%Y-%m-%d')}")
    print(f"结束日期：{sample_dates[-1].strftime('%Y-%m-%d')}")
    print(f"交易日数：{trading_days:,}")
    print(f"每天行业数：{industry_count}")
    print(f"缺失值：{missing_values}")
    print(f"重复日期：{duplicate_dates}")

    return sample_dates, sample_returns

def build_daily_rm_csad(sample_dates, sample_returns):
    if sample_returns.ndim != 2 or sample_returns.shape[1] != 49:
        raise ValueError(
            "Expected a two-dimensional return matrix with 49 industries."
        )
    if len(sample_dates) != sample_returns.shape[0]:
        raise ValueError("Dates and return rows must have the same length.")
    if len(sample_dates) == 0:
        raise ValueError("At least one daily observation is required.")
    if len(np.unique(sample_dates)) != len(sample_dates):
        raise ValueError("Duplicate dates were found.")
    if np.any(sample_dates[1:] <= sample_dates[:-1]):
        raise ValueError("Dates must be strictly increasing.")
    if not np.isfinite(sample_returns).all():
        raise ValueError(
            "Every date must contain 49 finite industry returns."
        )

    results = []

    for index in range(sample_returns.shape[0]):
        log_returns = to_log_return(sample_returns[index])
        rm = compute_rm(log_returns)
        csad = compute_csad(log_returns, rm)

        results.append((sample_dates[index], rm, csad))

#Validate results before returning
    result_dates = np.array([row[0] for row in results])
    rm_values = np.array([row[1] for row in results], dtype=float)
    csad_values = np.array([row[2] for row in results], dtype=float)

    duplicate_date = len(result_dates) - len(np.unique(result_dates))
    non_finite_rm_value = int((~np.isfinite(rm_values)).sum())
    non_finite_csad_value = int((~np.isfinite(csad_values)).sum())
    negative_csad = int((csad_values < 0).sum())

    if duplicate_date:
        raise ValueError(f"Duplicate dates found: {duplicate_date}")
    if non_finite_rm_value:
        raise ValueError(
            f"Non-finite RM values found: {non_finite_rm_value}"
        )
    if non_finite_csad_value:
        raise ValueError(
            f"Non-finite CSAD values found: {non_finite_csad_value}"
        )
    if negative_csad:
        raise ValueError(f"Negative CSAD values found: {negative_csad}")

    return results
