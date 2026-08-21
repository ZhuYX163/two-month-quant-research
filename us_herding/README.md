# U.S. CSAD Herding Replication

This component applies the traditional CSAD Eq. (3) methodology to 49 U.S. industry portfolios over the paper-aligned period from 1989-04-25 to 2009-04-24.

## Data and units

Each Fama/French industry portfolio is already value-weighted internally. Across the 49 industry portfolio returns, the code takes an equal-weighted daily mean. Source returns are simple percentage returns and are converted to percentage-point log returns:

```text
r_i,t = 100 × ln(1 + simple_return_pct_i,t / 100)
```

Then:

```text
Rm_t   = mean_i(r_i,t)
CSAD_t = mean_i(|r_i,t - Rm_t|)
```

The unrestricted regression is:

```text
CSAD_t = c0 + c1 Rm_t + c2 |Rm_t| + c3 Rm_t² + error_t
```

The coefficient is estimated by OLS. Newey-West/HAC standard errors account for heteroskedasticity and serial correlation in the daily residuals. The automatic lag rule gives lag 9 for 5,043 observations; additional lags are retained as a robustness check.

## Result

For the unrestricted specification:

- `n = 5,043`
- `c3 = 0.0020233198`
- HAC `t = 0.6153`
- HAC `p = 0.5384`

Traditional herding evidence requires a significantly negative `c3`. The estimate is positive and statistically insignificant, so this sample does not provide that evidence. The direction of the conclusion is consistent with the paper's U.S. result, while the coefficients are not expected to match exactly because this replication uses 49 public industry portfolios rather than the paper's broader U.S. industry coverage.

## Files

- `src/herding_us.py` — parsing, return conversion, `Rm`, and `CSAD` functions.
- `src/herding_eq3.py` — input validation, OLS, HAC inference, and result-row builders.
- `outputs/us_daily_rm_csad_1989-04-25_2009-04-24.csv` — 5,043 daily observations.
- `outputs/us_eq3_main_results_hac9.csv` — coefficient-level result table.
- `outputs/us_eq3_c3_lag_robustness.csv` — `c3` across HAC lag choices.

## Download the official source and run tests

```bash
python us_herding/scripts/download_ff49.py
python -m pytest us_herding/tests
```

