from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import numpy as np
import statsmodels.api as sm


REQUIRED_COLUMNS = {
    "Date",
    "Rm",
    "abs_Rm",
    "Rm_squared",
    "CSAD",
}


def load_daily_rm_csad(input_csv):
    input_csv = Path(input_csv)

    with input_csv.open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        missing_columns = REQUIRED_COLUMNS.difference(reader.fieldnames or [])
        if missing_columns:
            missing = ", ".join(sorted(missing_columns))
            raise ValueError(f"Input CSV is missing columns: {missing}")

        rows = list(reader)

    return {
        "dates": [date.fromisoformat(row["Date"]) for row in rows],
        "rm": np.array([float(row["Rm"]) for row in rows], dtype=float),
        "abs_rm": np.array(
            [float(row["abs_Rm"]) for row in rows],
            dtype=float,
        ),
        "rm_squared": np.array(
            [float(row["Rm_squared"]) for row in rows],
            dtype=float,
        ),
        "csad": np.array([float(row["CSAD"]) for row in rows], dtype=float),
    }


def validate_daily_rm_csad(data):
    expected_rows = 5043
    if len(data["dates"]) != expected_rows:
        raise ValueError(
            f"Expected {expected_rows} daily observations, "
            f"found {len(data['dates'])}."
        )

    if data["dates"][0] != date(1989, 4, 25):
        raise ValueError("The first sample date must be 1989-04-25.")

    if data["dates"][-1] != date(2009, 4, 24):
        raise ValueError("The last sample date must be 2009-04-24.")

    if data["dates"] != sorted(data["dates"]):
        raise ValueError("Dates must be sorted from earliest to latest.")

    if len(set(data["dates"])) != expected_rows:
        raise ValueError("Duplicate dates were found.")

    numeric_columns = (
        data["rm"],
        data["abs_rm"],
        data["rm_squared"],
        data["csad"],
    )
    if any(not np.all(np.isfinite(column)) for column in numeric_columns):
        raise ValueError("Rm or CSAD input contains missing/infinite values.")


# The paper does not specify a HAC lag rule. This is a common choice.
def automatic_hac_lag(number_of_observations):
    return int(np.floor(4 * (number_of_observations / 100) ** (2 / 9)))


def fit_eq3(data, restricted, hac_lag):
    validate_daily_rm_csad(data)

    constant = np.ones(len(data["dates"]))
    if restricted:
        terms = ("const", "abs_Rm", "Rm_squared")
        design_matrix = np.column_stack(
            (constant, data["abs_rm"], data["rm_squared"])
        )
        model_name = "restricted"
    else:
        terms = ("const", "Rm", "abs_Rm", "Rm_squared")
        design_matrix = np.column_stack(
            (
                constant,
                data["rm"],
                data["abs_rm"],
                data["rm_squared"],
            )
        )
        model_name = "unrestricted"

    if np.linalg.matrix_rank(design_matrix) != design_matrix.shape[1]:
        raise ValueError("Eq. (3) design matrix is not full rank.")

    ols_result = sm.OLS(data["csad"], design_matrix).fit()
    hac_result = ols_result.get_robustcov_results(
        cov_type="HAC",
        maxlags=hac_lag,
        use_correction=True,
        use_t=True,
    )

    return {
        "model": model_name,
        "terms": terms,
        "ols": ols_result,
        "hac": hac_result,
        "hac_lag": hac_lag,
    }


def build_main_result_rows(data, hac_lag):
    rows = []

    for restricted in (True, False):
        result = fit_eq3(data, restricted=restricted, hac_lag=hac_lag)

        for index, term in enumerate(result["terms"]):
            rows.append(
                {
                    "model": result["model"],
                    "term": term,
                    "coefficient": result["ols"].params[index],
                    "ols_standard_error": result["ols"].bse[index],
                    "hac_standard_error": result["hac"].bse[index],
                    "hac_t_stat": result["hac"].tvalues[index],
                    "hac_p_value": result["hac"].pvalues[index],
                    "n_observations": int(result["ols"].nobs),
                    "r_squared": result["ols"].rsquared,
                    "adjusted_r_squared": result["ols"].rsquared_adj,
                    "hac_lag": hac_lag,
                }
            )

    return rows


def build_c3_robustness_rows(data, hac_lags):
    rows = []

    for restricted in (True, False):
        for hac_lag in hac_lags:
            result = fit_eq3(
                data,
                restricted=restricted,
                hac_lag=hac_lag,
            )
            c3_index = result["terms"].index("Rm_squared")
            c3_coefficient = result["ols"].params[c3_index]
            c3_p_value = result["hac"].pvalues[c3_index]

            rows.append(
                {
                    "model": result["model"],
                    "hac_lag": hac_lag,
                    "c3_coefficient": c3_coefficient,
                    "c3_hac_standard_error": result["hac"].bse[c3_index],
                    "c3_hac_t_stat": result["hac"].tvalues[c3_index],
                    "c3_hac_p_value": c3_p_value,
                    "herding_supported": bool(
                        c3_coefficient < 0.0 and c3_p_value < 0.05
                    ),
                }
            )

    return rows
