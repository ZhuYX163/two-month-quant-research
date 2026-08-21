from pathlib import Path
import csv
import sys
import tempfile

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIR))

import herding_eq3 as herding_eq3_module
from herding_eq3 import automatic_hac_lag, build_c3_robustness_rows, build_main_result_rows, fit_eq3, load_daily_rm_csad, validate_daily_rm_csad


INPUT_CSV = (
    PROJECT_ROOT
    / "outputs"
    / "us_daily_rm_csad_1989-04-25_2009-04-24.csv"
)
OUTPUT_DIR = PROJECT_ROOT / "outputs"
ROBUSTNESS_LAGS = (5, 9, 10, 20)

MAIN_RESULT_FIELDS = (
    "model",
    "term",
    "coefficient",
    "ols_standard_error",
    "hac_standard_error",
    "hac_t_stat",
    "hac_p_value",
    "n_observations",
    "r_squared",
    "adjusted_r_squared",
    "hac_lag",
)
ROBUSTNESS_FIELDS = (
    "model",
    "hac_lag",
    "c3_coefficient",
    "c3_hac_standard_error",
    "c3_hac_t_stat",
    "c3_hac_p_value",
    "herding_supported",
)


def assert_close(actual, expected, tolerance=1e-10):
    assert np.isclose(actual, expected, rtol=0.0, atol=tolerance), (
        f"expected {expected}, got {actual}"
    )


def write_rows(output_csv, fieldnames, rows):
    output_csv = Path(output_csv)
    output_csv.parent.mkdir(parents=True, exist_ok=True)

    with output_csv.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def produce_eq3_output_csvs(output_dir=OUTPUT_DIR):
    data = load_daily_rm_csad(INPUT_CSV)
    validate_daily_rm_csad(data)
    hac_lag = automatic_hac_lag(len(data["dates"]))

    main_rows = build_main_result_rows(data, hac_lag=hac_lag)
    robustness_rows = build_c3_robustness_rows(
        data,
        hac_lags=ROBUSTNESS_LAGS,
    )

    output_dir = Path(output_dir)
    main_results_path = (
        output_dir / f"us_eq3_main_results_hac{hac_lag}.csv"
    )
    robustness_path = output_dir / "us_eq3_c3_lag_robustness.csv"

    write_rows(main_results_path, MAIN_RESULT_FIELDS, main_rows)
    write_rows(robustness_path, ROBUSTNESS_FIELDS, robustness_rows)

    return {
        "main_results": main_results_path,
        "robustness": robustness_path,
    }


def test_source_module_contains_only_calculation_responsibilities():
    forbidden_names = {
        "write_rows",
        "run_pipeline",
        "parse_arguments",
        "main",
    }
    assert forbidden_names.isdisjoint(vars(herding_eq3_module))


def test_input_sample_is_the_verified_us_sample():
    data = load_daily_rm_csad(INPUT_CSV)
    validate_daily_rm_csad(data)

    assert len(data["dates"]) == 5043
    assert data["dates"][0].isoformat() == "1989-04-25"
    assert data["dates"][-1].isoformat() == "2009-04-24"
    assert set(data) == {
        "dates",
        "rm",
        "abs_rm",
        "rm_squared",
        "csad",
    }


def test_automatic_hac_lag_is_nine_for_this_sample():
    assert automatic_hac_lag(5043) == 9


def test_restricted_eq3_matches_reference_result():
    data = load_daily_rm_csad(INPUT_CSV)
    result = fit_eq3(data, restricted=True, hac_lag=9)

    expected = np.array(
        [
            0.5687202233656006,
            0.24071720835859775,
            0.0015268794041085189,
        ]
    )
    np.testing.assert_allclose(
        result["ols"].params,
        expected,
        rtol=0.0,
        atol=1e-12,
    )


def test_unrestricted_eq3_matches_reference_result():
    data = load_daily_rm_csad(INPUT_CSV)
    result = fit_eq3(data, restricted=False, hac_lag=9)

    expected = np.array(
        [
            0.5678424071977339,
            0.015164929815219727,
            0.24056854084667081,
            0.002023319755715,
        ]
    )
    np.testing.assert_allclose(
        result["ols"].params,
        expected,
        rtol=0.0,
        atol=1e-12,
    )


def test_c3_lag_robustness_does_not_support_herding():
    data = load_daily_rm_csad(INPUT_CSV)
    rows = build_c3_robustness_rows(
        data,
        hac_lags=ROBUSTNESS_LAGS,
    )

    assert len(rows) == 8
    assert {row["model"] for row in rows} == {
        "restricted",
        "unrestricted",
    }


def test_output_writer_creates_reviewable_csv_files():
    with tempfile.TemporaryDirectory() as temporary_directory:
        paths = produce_eq3_output_csvs(
            output_dir=Path(temporary_directory)
        )

        with paths["main_results"].open(newline="", encoding="utf-8") as file:
            main_rows = list(csv.DictReader(file))

        with paths["robustness"].open(newline="", encoding="utf-8") as file:
            robustness_rows = list(csv.DictReader(file))

        assert len(main_rows) == 7
        assert len(robustness_rows) == 8
        assert main_rows[0]["model"] == "restricted"
        assert main_rows[-1]["term"] == "Rm_squared"


def run_tests():
    tests = [
        test_source_module_contains_only_calculation_responsibilities,
        test_input_sample_is_the_verified_us_sample,
        test_automatic_hac_lag_is_nine_for_this_sample,
        test_restricted_eq3_matches_reference_result,
        test_unrestricted_eq3_matches_reference_result,
        test_c3_lag_robustness_does_not_support_herding,
        test_output_writer_creates_reviewable_csv_files,
    ]

    for test in tests:
        test()
        print(f"PASS: {test.__name__}")


if __name__ == "__main__":
    run_tests()
    output_paths = produce_eq3_output_csvs()
    print(f"Main results saved to: {output_paths['main_results']}")
    print(f"Lag robustness saved to: {output_paths['robustness']}")
