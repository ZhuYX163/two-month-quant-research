#!/usr/bin/env python3
"""Estimate the frozen Crypto Eq.3 herding-effect specification."""

from __future__ import annotations

import argparse
import csv
import json
import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import statsmodels.api as sm
from scipy import stats


TERMS = ("const", "Rm", "abs_Rm", "Rm_squared")
REQUIRED_COLUMNS = {
    "date",
    "sample_month",
    "formation_month_end",
    "universe_size",
    "asset_count",
    "Rm",
    "abs_Rm",
    "Rm_squared",
    "CSAD",
}
OFFICIAL_SAMPLES = {
    30: {"count": 2952, "first": date(2018, 2, 1), "last": date(2026, 6, 30)},
    50: {"count": 2589, "first": date(2019, 1, 1), "last": date(2026, 6, 30)},
}


def automatic_hac_lag(number_of_observations: int) -> int:
    """Return the pre-specified automatic Newey-West maximum lag."""
    if number_of_observations <= 0:
        raise ValueError("number_of_observations must be positive")
    return int(np.floor(4 * (number_of_observations / 100) ** (2 / 9)))


def calendar_hac_covariance(
    dates: list[date],
    design: np.ndarray,
    residuals: np.ndarray,
    max_lag: int,
) -> np.ndarray:
    """Return Bartlett Newey-West covariance using exact calendar-day lags."""
    number_of_observations, number_of_parameters = design.shape
    if len(dates) != number_of_observations or len(residuals) != number_of_observations:
        raise ValueError("dates, design, and residuals must have equal row counts")
    if number_of_observations <= number_of_parameters:
        raise ValueError("HAC covariance requires more observations than parameters")
    if max_lag < 0:
        raise ValueError("max_lag must be nonnegative")

    scores = design * residuals[:, None]
    middle = scores.T @ scores
    date_to_index = {row_date: index for index, row_date in enumerate(dates)}
    for lag in range(1, max_lag + 1):
        weight = 1.0 - lag / (max_lag + 1.0)
        for left, left_date in enumerate(dates):
            right = date_to_index.get(left_date + timedelta(days=lag))
            if right is not None:
                cross = np.outer(scores[right], scores[left])
                middle += weight * (cross + cross.T)

    inverse_xtx = np.linalg.inv(design.T @ design)
    correction = number_of_observations / (
        number_of_observations - number_of_parameters
    )
    return correction * inverse_xtx @ middle @ inverse_xtx


def classify_herding(c3: float, p_value: float) -> str:
    """Apply the pre-specified two-sided five-percent verdict rule."""
    if c3 < 0.0 and p_value < 0.05:
        return "herding_evidence"
    if c3 > 0.0 and p_value < 0.05:
        return "nonlinear_dispersion_expansion"
    return "insufficient_evidence"


def fit_eq3(rows: list[dict]) -> dict:
    """Fit the frozen unrestricted Eq.3 with calendar-aware HAC inference."""
    dates = [
        value if isinstance(value := row["date"], date) else date.fromisoformat(str(value))
        for row in rows
    ]
    if dates != sorted(dates) or len(dates) != len(set(dates)):
        raise ValueError("Eq.3 dates must be sorted and unique")

    rm = np.array([float(row["Rm"]) for row in rows], dtype=float)
    abs_rm = np.array([float(row["abs_Rm"]) for row in rows], dtype=float)
    rm_squared = np.array([float(row["Rm_squared"]) for row in rows], dtype=float)
    csad = np.array([float(row["CSAD"]) for row in rows], dtype=float)
    if not all(np.all(np.isfinite(values)) for values in (rm, abs_rm, rm_squared, csad)):
        raise ValueError("Eq.3 inputs must be finite")

    design = np.column_stack((np.ones(len(rows)), rm, abs_rm, rm_squared))
    if np.linalg.matrix_rank(design) != design.shape[1]:
        raise ValueError("Eq.3 design matrix is not full rank")

    ols = sm.OLS(csad, design).fit()
    max_lag = automatic_hac_lag(len(rows))
    hac_covariance = calendar_hac_covariance(
        dates, design, np.asarray(ols.resid), max_lag
    )
    variances = np.diag(hac_covariance)
    if np.any(variances < -1e-12):
        raise ValueError("HAC covariance contains a negative variance")
    hac_standard_errors = np.sqrt(np.maximum(variances, 0.0))
    coefficients = np.asarray(ols.params)
    hac_t_statistics = np.divide(
        coefficients,
        hac_standard_errors,
        out=np.full_like(coefficients, np.inf),
        where=hac_standard_errors > 0.0,
    )
    degrees_of_freedom = len(rows) - design.shape[1]
    hac_p_values = 2.0 * stats.t.sf(np.abs(hac_t_statistics), degrees_of_freedom)
    critical_value = stats.t.ppf(0.975, degrees_of_freedom)
    confidence_low = coefficients - critical_value * hac_standard_errors
    confidence_high = coefficients + critical_value * hac_standard_errors

    influence = ols.get_influence()
    cooks_distance = influence.cooks_distance[0]
    diagnostics = []
    for index, row_date in enumerate(dates):
        diagnostics.append(
            {
                "date": row_date,
                "fitted_CSAD": float(ols.fittedvalues[index]),
                "ols_residual": float(ols.resid[index]),
                "leverage": float(influence.hat_matrix_diag[index]),
                "studentized_residual_internal": float(
                    influence.resid_studentized_internal[index]
                ),
                "cooks_distance": float(cooks_distance[index]),
            }
        )

    return {
        "terms": TERMS,
        "coefficients": dict(zip(TERMS, map(float, coefficients))),
        "ols_standard_errors": dict(zip(TERMS, map(float, ols.bse))),
        "hac_standard_errors": dict(zip(TERMS, map(float, hac_standard_errors))),
        "hac_t_statistics": dict(zip(TERMS, map(float, hac_t_statistics))),
        "hac_p_values": dict(zip(TERMS, map(float, hac_p_values))),
        "confidence_low": dict(zip(TERMS, map(float, confidence_low))),
        "confidence_high": dict(zip(TERMS, map(float, confidence_high))),
        "hac_covariance": hac_covariance,
        "hac_lag": max_lag,
        "degrees_of_freedom": degrees_of_freedom,
        "r_squared": float(ols.rsquared),
        "adjusted_r_squared": float(ols.rsquared_adj),
        "diagnostics": diagnostics,
        "verdict": classify_herding(
            float(coefficients[3]), float(hac_p_values[3])
        ),
    }


def validate_stage06_rows(
    rows: list[dict], *, enforce_official_sample: bool
) -> dict[int, list[dict]]:
    """Validate and normalize the frozen Stage 06 Eq.3 input."""
    if not rows:
        raise ValueError("Stage 06 input is empty")
    missing_columns = REQUIRED_COLUMNS.difference(rows[0])
    if missing_columns:
        raise ValueError(
            "Stage 06 input is missing columns: " + ", ".join(sorted(missing_columns))
        )

    groups: dict[int, list[dict]] = {30: [], 50: []}
    seen_keys: set[tuple[date, int]] = set()
    for source in rows:
        try:
            row_date = date.fromisoformat(str(source["date"]))
            universe_size = int(source["universe_size"])
            asset_count = int(source["asset_count"])
            rm = float(source["Rm"])
            abs_rm = float(source["abs_Rm"])
            rm_squared = float(source["Rm_squared"])
            csad = float(source["CSAD"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"Invalid Stage 06 row: {error}") from error
        if universe_size not in groups:
            raise ValueError(f"Unexpected universe_size: {universe_size}")
        key = (row_date, universe_size)
        if key in seen_keys:
            raise ValueError(f"Stage 06 input contains duplicate key: {key}")
        seen_keys.add(key)
        if asset_count != universe_size:
            raise ValueError(
                f"asset_count {asset_count} does not equal universe_size {universe_size}"
            )
        if not all(math.isfinite(value) for value in (rm, abs_rm, rm_squared, csad)):
            raise ValueError(f"Stage 06 input contains non-finite values for {key}")
        if not math.isclose(abs_rm, abs(rm), rel_tol=0.0, abs_tol=1e-10):
            raise ValueError(f"abs_Rm identity failed for {key}")
        if not math.isclose(rm_squared, rm * rm, rel_tol=0.0, abs_tol=1e-9):
            raise ValueError(f"Rm_squared identity failed for {key}")
        if csad < 0.0:
            raise ValueError(f"CSAD must be nonnegative for {key}")
        groups[universe_size].append(
            {
                "date": row_date,
                "sample_month": source["sample_month"],
                "formation_month_end": source["formation_month_end"],
                "universe_size": universe_size,
                "asset_count": asset_count,
                "Rm": rm,
                "abs_Rm": abs_rm,
                "Rm_squared": rm_squared,
                "CSAD": csad,
            }
        )

    for universe_size, group in groups.items():
        group_dates = [row["date"] for row in group]
        if group_dates != sorted(group_dates):
            raise ValueError(f"Top {universe_size} dates are not sorted")
        if enforce_official_sample:
            contract = OFFICIAL_SAMPLES[universe_size]
            if len(group) != contract["count"]:
                raise ValueError(
                    f"Top {universe_size} expected {contract['count']} rows, found {len(group)}"
                )
            if group_dates[0] != contract["first"] or group_dates[-1] != contract["last"]:
                raise ValueError(
                    f"Top {universe_size} expected dates {contract['first']} to "
                    f"{contract['last']}, found {group_dates[0]} to {group_dates[-1]}"
                )
        elif len(group) <= len(TERMS):
            raise ValueError(
                f"Top {universe_size} requires more than {len(TERMS)} rows"
            )
    return groups


def load_stage06(input_path: Path) -> list[dict]:
    with input_path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _serialize(value: object) -> object:
    if isinstance(value, float):
        return format(value, ".17g")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return str(value)
    return value


def json_default(value: object) -> str:
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _write_csv(path: Path, rows: list[dict], fieldnames: tuple[str, ...]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(
            {field: _serialize(row[field]) for field in fieldnames} for row in rows
        )


def run_pipeline(
    input_path: Path,
    output_dir: Path,
    *,
    enforce_official_sample: bool = True,
) -> dict:
    """Fit both universes and write the three Stage 07 data outputs."""
    groups = validate_stage06_rows(
        load_stage06(input_path), enforce_official_sample=enforce_official_sample
    )
    coefficient_rows: list[dict] = []
    diagnostic_rows: list[dict] = []
    summary_rows: list[dict] = []

    for universe_size in (30, 50):
        group = groups[universe_size]
        result = fit_eq3(group)
        role = "primary" if universe_size == 30 else "robustness"
        for term in TERMS:
            coefficient_rows.append(
                {
                    "universe_size": universe_size,
                    "role": role,
                    "term": term,
                    "coefficient": result["coefficients"][term],
                    "ols_standard_error": result["ols_standard_errors"][term],
                    "hac_standard_error": result["hac_standard_errors"][term],
                    "hac_t_stat": result["hac_t_statistics"][term],
                    "hac_p_value": result["hac_p_values"][term],
                    "hac_ci95_low": result["confidence_low"][term],
                    "hac_ci95_high": result["confidence_high"][term],
                    "n_observations": len(group),
                    "first_date": group[0]["date"],
                    "last_date": group[-1]["date"],
                    "r_squared": result["r_squared"],
                    "adjusted_r_squared": result["adjusted_r_squared"],
                    "hac_lag": result["hac_lag"],
                    "hac_degrees_of_freedom": result["degrees_of_freedom"],
                    "verdict": result["verdict"],
                }
            )
        for source, diagnostic in zip(group, result["diagnostics"]):
            diagnostic_rows.append(
                {
                    "date": source["date"],
                    "universe_size": universe_size,
                    "role": role,
                    "Rm": source["Rm"],
                    "abs_Rm": source["abs_Rm"],
                    "Rm_squared": source["Rm_squared"],
                    "CSAD": source["CSAD"],
                    **diagnostic,
                }
            )
        c3 = "Rm_squared"
        summary_rows.append(
            {
                "universe_size": universe_size,
                "role": role,
                "n_observations": len(group),
                "first_date": group[0]["date"],
                "last_date": group[-1]["date"],
                "hac_lag": result["hac_lag"],
                "hac_degrees_of_freedom": result["degrees_of_freedom"],
                "c3_coefficient": result["coefficients"][c3],
                "c3_hac_standard_error": result["hac_standard_errors"][c3],
                "c3_hac_t_stat": result["hac_t_statistics"][c3],
                "c3_hac_p_value": result["hac_p_values"][c3],
                "c3_hac_ci95_low": result["confidence_low"][c3],
                "c3_hac_ci95_high": result["confidence_high"][c3],
                "r_squared": result["r_squared"],
                "adjusted_r_squared": result["adjusted_r_squared"],
                "verdict": result["verdict"],
                "herding_supported": result["verdict"] == "herding_evidence",
            }
        )

    coefficient_fields = (
        "universe_size", "role", "term", "coefficient",
        "ols_standard_error", "hac_standard_error", "hac_t_stat",
        "hac_p_value", "hac_ci95_low", "hac_ci95_high", "n_observations",
        "first_date", "last_date", "r_squared", "adjusted_r_squared",
        "hac_lag", "hac_degrees_of_freedom", "verdict",
    )
    diagnostic_fields = (
        "date", "universe_size", "role", "Rm", "abs_Rm", "Rm_squared",
        "CSAD", "fitted_CSAD", "ols_residual", "leverage",
        "studentized_residual_internal", "cooks_distance",
    )
    summary_fields = (
        "universe_size", "role", "n_observations", "first_date", "last_date",
        "hac_lag", "hac_degrees_of_freedom", "c3_coefficient",
        "c3_hac_standard_error", "c3_hac_t_stat", "c3_hac_p_value",
        "c3_hac_ci95_low", "c3_hac_ci95_high", "r_squared",
        "adjusted_r_squared", "verdict", "herding_supported",
    )
    _write_csv(output_dir / "crypto_eq3_coefficients.csv", coefficient_rows, coefficient_fields)
    _write_csv(output_dir / "crypto_eq3_daily_diagnostics.csv", diagnostic_rows, diagnostic_fields)
    _write_csv(output_dir / "crypto_eq3_summary.csv", summary_rows, summary_fields)
    return {
        "coefficient_rows": len(coefficient_rows),
        "diagnostic_rows": len(diagnostic_rows),
        "summary_rows": len(summary_rows),
        "coefficients": coefficient_rows,
        "diagnostics": diagnostic_rows,
        "summary": summary_rows,
    }


def write_documents(crypto_dir: Path, result: dict) -> None:
    """Write the role-classified Stage 07 audit and reproduction notes."""
    audit_dir = crypto_dir / "docs/audits"
    reproduce_dir = crypto_dir / "docs/reproduce"
    audit_dir.mkdir(parents=True, exist_ok=True)
    reproduce_dir.mkdir(parents=True, exist_ok=True)

    summary_by_size = {
        int(row["universe_size"]): row for row in result["summary"]
    }
    result_lines = []
    influence_lines = []
    for universe_size in (30, 50):
        row = summary_by_size[universe_size]
        result_lines.append(
            f"| Top {universe_size} | {row['role']} | {row['n_observations']:,} | "
            f"{row['c3_coefficient']:.9f} | {row['c3_hac_standard_error']:.9f} | "
            f"{row['c3_hac_t_stat']:.4f} | {row['c3_hac_p_value']:.4f} | "
            f"[{row['c3_hac_ci95_low']:.9f}, {row['c3_hac_ci95_high']:.9f}] | "
            f"{row['verdict']} |"
        )
        size_diagnostics = [
            item
            for item in result["diagnostics"]
            if int(item["universe_size"]) == universe_size
        ]
        top_influence = sorted(
            size_diagnostics,
            key=lambda item: item["cooks_distance"],
            reverse=True,
        )[:10]
        influence_lines.extend(
            [
                f"### Top {universe_size}",
                "",
                *(
                    f"- {item['date']}: Cook's distance {item['cooks_distance']:.6f}; "
                    f"Rm {item['Rm']:.6f}%; CSAD {item['CSAD']:.6f}%; "
                    f"residual {item['ols_residual']:.6f}%"
                    for item in top_influence
                ),
                "",
            ]
        )

    audit = "\n".join(
        [
            "# Crypto Eq.3 Herding-Effect Audit",
            "",
            "## 结论",
            "",
            "Top 30主样本和Top 50稳健性样本的`c3`均为正且在5%水平不显著。按照回归前冻结的判定规则，本研究没有在任一预设universe中找到传统CSAD Eq.3所要求的herding-effect证据。",
            "",
            "这不是证明整个Crypto市场不存在herding；结论只适用于Coin Metrics Community可观察、经过治理并采用严格完整日规则的动态Top 30/50样本。",
            "",
            "## 公式与推断",
            "",
            "`CSAD_t = c0 + c1*Rm_t + c2*abs(Rm_t) + c3*Rm_t^2 + error_t`",
            "",
            "- Top 30是主结果；Top 50仅作robustness。",
            "- Herding evidence事先定义为`c3 < 0`且双侧HAC `p < 0.05`。",
            "- 两个样本均使用calendar-aware Newey-West HAC、Bartlett weights、lag 8、有限样本修正和Student-t推断。",
            "- 没有winsorize、事后删除极端日或调整显著性标准。",
            "",
            "## 结果表",
            "",
            "| Universe | Role | N | c3 | HAC SE | HAC t | HAC p | 95% HAC CI | Verdict |",
            "|---|---|---:|---:|---:|---:|---:|---:|---|",
            *result_lines,
            "",
            "## 样本与时间",
            "",
            "- Top 30：2018-02-01至2026-06-30，共2,952天。",
            "- Top 50：2019-01-01至2026-06-30，共2,589天。",
            "- 日期为UTC calendar dates；当日变量只能在当日Coin Metrics价格可得后形成。",
            "- 2020年1月因LEO component冲突整月没有纳入日期；calendar-aware HAC不会跨越该缺口构造虚假相邻lag。",
            "- 本阶段是描述性与推断性的herding检验。",
            "",
            "## 最大影响日期（只披露，不删除）",
            "",
            *influence_lines,
            "## 必须保留的限制",
            "",
            "- Complete-case删除可能不是随机缺失；AVAX/LEO代表价格仍是未执行的替代设计。",
            "- Community API缺少完整inactive/delisted生命周期和历史vintage记录，样本不能称为整个市场的survivorship-bias-free universe。",
            "- Top 50覆盖起点晚于Top 30，两者不是完全相同日期范围。",
            "- 结果是统计关联证据，不是因果结论。",
            "- 研究范围在Eq.3统计推断处结束。",
            "",
        ]
    )
    (audit_dir / "crypto_eq3_audit.md").write_text(audit, encoding="utf-8")

    reproduce = """# Reproduce Crypto Eq.3 herding-effect test

Run from the repository root with Python providing NumPy, SciPy, and statsmodels:

```sh
python3 -B crypto_herding/run_crypto_eq3.py --crypto-dir crypto_herding
python3 -B -m unittest discover -s crypto_herding/tests -p 'test_*.py'
```

Verified environment:

- Python: 3.13.9
- NumPy: 2.3.5
- SciPy: 1.16.3
- statsmodels: 0.14.5

Input:

- `crypto_herding/data/06_daily_returns_dispersion/daily_top30_top50_rm_csad_2018_2026.csv`

Outputs:

- `crypto_herding/data/07_eq3/crypto_eq3_coefficients.csv`
- `crypto_herding/data/07_eq3/crypto_eq3_daily_diagnostics.csv`
- `crypto_herding/data/07_eq3/crypto_eq3_summary.csv`
- `crypto_herding/docs/audits/crypto_eq3_audit.md`

The command uses only the cached Stage 06 input. It makes no API request and changes no membership or return.
"""
    (reproduce_dir / "EQ3_REPRODUCE.md").write_text(
        reproduce, encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--crypto-dir", type=Path, default=Path(__file__).resolve().parent
    )
    args = parser.parse_args()
    crypto_dir = args.crypto_dir.resolve()
    script_dir = Path(__file__).resolve().parent
    if crypto_dir != script_dir:
        raise SystemExit(f"Refusing to write outside {script_dir}")
    input_path = (
        crypto_dir
        / "data/06_daily_returns_dispersion/daily_top30_top50_rm_csad_2018_2026.csv"
    )
    output_dir = crypto_dir / "data/07_eq3"
    result = run_pipeline(input_path, output_dir)
    write_documents(crypto_dir, result)
    print(
        json.dumps(
            {
                "coefficient_rows": result["coefficient_rows"],
                "diagnostic_rows": result["diagnostic_rows"],
                "summary": result["summary"],
            },
            indent=2,
            default=json_default,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
