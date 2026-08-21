import math
import sys
import csv
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest


# test_herding_us.py is stored in herding/test_herding_src/,
# while herding_us.py is stored in the neighboring herding/src/ directory.
SRC_DIR = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC_DIR))

from herding_us import compute_csad, compute_rm, to_log_return, read_value_weighted_returns, audit_sample, build_daily_rm_csad, select_date_range


# Fama-French 49 Industry Portfolios, 1989-04-25.
# Average Value Weighted Returns -- Daily, in percentage units.
SIMPLE_RETURNS_PCT = np.array(
    [
        0.64,
        -0.49,
        0.32,
        0.27,
        -0.13,
        -0.30,
        -0.10,
        -0.49,
        0.32,
        -1.06,
        -0.74,
        0.05,
        -0.15,
        -0.60,
        -0.26,
        0.27,
        -0.22,
        -0.38,
        -0.92,
        0.61,
        -0.81,
        -0.24,
        -1.04,
        -0.27,
        0.32,
        -0.02,
        -0.22,
        -0.23,
        1.09,
        -1.63,
        -0.23,
        -0.08,
        -0.39,
        0.02,
        -0.21,
        -0.39,
        -0.38,
        -0.43,
        -0.21,
        -0.35,
        -0.86,
        -0.32,
        -0.72,
        0.47,
        -0.35,
        -0.10,
        0.39,
        -0.24,
        -1.04,
    ],
    dtype=float,
)

EXPECTED_LOG_RETURN_FOR_0_64 = 0.637960696403903
EXPECTED_RM = -0.242936988352
EXPECTED_CSAD = 0.354696853502
ABS_TOLERANCE = 1e-10


def make_log_returns():
    return np.array(
        [to_log_return(value) for value in SIMPLE_RETURNS_PCT],
        dtype=float,
    )


def test_sample_contains_49_industries():
    assert len(SIMPLE_RETURNS_PCT) == 49


def test_to_log_return():
    actual = float(to_log_return(0.64))

    assert math.isclose(
        actual,
        EXPECTED_LOG_RETURN_FOR_0_64,
        rel_tol=0.0,
        abs_tol=ABS_TOLERANCE,
    ), (
        "to_log_return calculation is incorrect: "
        f"expected {EXPECTED_LOG_RETURN_FOR_0_64}, got {actual}"
    )


def test_compute_rm():
    log_returns = make_log_returns()
    actual = float(compute_rm(log_returns))

    assert math.isclose(
        actual,
        EXPECTED_RM,
        rel_tol=0.0,
        abs_tol=ABS_TOLERANCE,
    ), f"Rm calculation is incorrect: expected {EXPECTED_RM}, got {actual}"


def test_compute_csad():
    log_returns = make_log_returns()
    rm = float(compute_rm(log_returns))
    actual = float(compute_csad(log_returns, rm))

    assert math.isclose(
        actual,
        EXPECTED_CSAD,
        rel_tol=0.0,
        abs_tol=ABS_TOLERANCE,
    ), f"CSAD calculation is incorrect: expected {EXPECTED_CSAD}, got {actual}"


def run_tests():
    tests = [
        test_sample_contains_49_industries,
        test_to_log_return,
        test_compute_rm,
        test_compute_csad,
    ]

    for test in tests:
        test()
        print(f"PASS: {test.__name__}")

    print("All herding single-day tests passed.")

#Fixed test for 1989-04-25
if __name__ == "__main__":
    run_tests()

#CSV reader
CSV_PATH = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "49_Industry_Portfolios_Daily.csv"
)

#Read Average Value Weighted Returns -- Daily only
if __name__ == "__main__":
    dates, industries, simple_returns = read_value_weighted_returns(CSV_PATH)

    print(simple_returns.shape)
    print(dates[0])
    print(industries[:5])
    print(simple_returns[0, :5])

#Audit sample
if __name__ == "__main__":
    dates, industries, simple_returns = (
        read_value_weighted_returns(CSV_PATH)
    )

    sample_dates, sample_returns = audit_sample(
        dates,
        industries,
        simple_returns,
    )

    assert len(sample_dates) == 5043
    assert sample_dates[0].strftime("%Y-%m-%d") == "1989-04-25"
    assert sample_dates[-1].strftime("%Y-%m-%d") == "2009-04-24"
    assert sample_returns.shape == (5043, 49)
    assert np.isnan(sample_returns).sum() == 0

    print("PASS: sample audit")

#Produce CSV results
output_path = (
    Path(__file__).resolve().parents[1]
    / "outputs"
    / "us_daily_rm_csad_1989-04-25_2009-04-24.csv"
)

if __name__ == "__main__":
    with open(output_path, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["Date", "Rm", "abs_Rm", "Rm_squared", "CSAD"])

        results = build_daily_rm_csad(sample_dates, sample_returns)
        for date, rm, csad in results:
            abs_rm = abs(rm)
            rm_squared = rm ** 2
            writer.writerow([date.strftime("%Y-%m-%d"), f"{rm:.12f}", f"{abs_rm:.12f}", f"{rm_squared:.12f}", f"{csad:.12f}"])

    print(f"CSV saved to: {output_path}")


@pytest.mark.skipif(
    not CSV_PATH.exists(),
    reason="Download the Fama-French source CSV to run this integration test.",
)
def test_select_date_range_includes_approved_warmup_and_testing_end():
    dates, _, returns = read_value_weighted_returns(CSV_PATH)
    selected_dates, selected_returns = select_date_range(
        dates,
        returns,
        datetime(1989, 3, 28),
        datetime(2026, 5, 29),
    )

    assert len(selected_dates) == 9363
    assert selected_dates[0] == datetime(1989, 3, 28)
    assert selected_dates[-1] == datetime(2026, 5, 29)
    assert selected_returns.shape == (9363, 49)
    assert np.isfinite(selected_returns).all()


@pytest.mark.skipif(
    not CSV_PATH.exists(),
    reason="Download the Fama-French source CSV to run this integration test.",
)
def test_general_daily_builder_preserves_existing_research_csv():
    dates, _, returns = read_value_weighted_returns(CSV_PATH)
    research_dates, research_returns = select_date_range(
        dates,
        returns,
        datetime(1989, 4, 25),
        datetime(2009, 4, 24),
    )
    actual = build_daily_rm_csad(research_dates, research_returns)

    with output_path.open(newline="", encoding="utf-8") as file:
        expected = list(csv.DictReader(file))

    assert len(actual) == len(expected) == 5043
    for (actual_date, actual_rm, actual_csad), expected_row in zip(
        actual,
        expected,
    ):
        assert actual_date.strftime("%Y-%m-%d") == expected_row["Date"]
        assert np.isclose(
            actual_rm,
            float(expected_row["Rm"]),
            rtol=0.0,
            atol=5e-12,
        )
        assert np.isclose(
            actual_csad,
            float(expected_row["CSAD"]),
            rtol=0.0,
            atol=5e-12,
        )


@pytest.mark.parametrize("invalid_value", [np.nan, np.inf, -np.inf])
def test_general_daily_builder_rejects_non_finite_industry_returns(
    invalid_value,
):
    dates = np.array([datetime(2026, 5, 29)])
    returns = np.zeros((1, 49), dtype=float)
    returns[0, 0] = invalid_value

    with pytest.raises(
        ValueError,
        match="49 finite industry returns",
    ):
        build_daily_rm_csad(dates, returns)
