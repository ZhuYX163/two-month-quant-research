# From Replication Constraints to Reproducible Evidence

This repository documents a two-month empirical-finance project that moved through three connected questions:

1. Can a post-earnings announcement drift (PEAD) factor be reproduced with free data?
2. Can the traditional CSAD herding test be reproduced for the U.S. market?
3. Does the same Eq. (3) methodology find herding evidence in a governed Crypto sample?

The main lesson was methodological: a correct equation is not enough. The security universe, observation timing, missing-data rules, identifier governance, and inference method determine what a result can honestly claim.

## Results at a glance

| Study | Sample | Main result | Interpretation |
|---|---|---|---|
| PEAD feasibility | Eight U.S. stocks; 160 valid four-day CAR events | The CAR calculation worked, but the free-data audit produced no usable historical market-equity observations | Exact PEAD factor replication was stopped rather than approximated with unsupported data |
| U.S. CSAD Eq. (3) | 49 value-weighted industry portfolios; 5,043 days, 1989-04-25 to 2009-04-24 | `c3 = 0.002023`, HAC `p = 0.5384` | No traditional herding evidence; qualitatively consistent with the paper's U.S. conclusion |
| Crypto CSAD Eq. (3), primary | Dynamic Top 30; 2,952 days | `c3 = 0.000520`, HAC `p = 0.1888` | Insufficient evidence of traditional herding |
| Crypto CSAD Eq. (3), robustness | Dynamic Top 50; 2,589 days | `c3 = 0.000550`, HAC `p = 0.2342` | Insufficient evidence of traditional herding |

The Crypto conclusion is deliberately narrow. It applies to the governed Coin Metrics Community sample, not to every cryptoasset or every possible definition of herding.

## Repository map

- `portfolio/` — a concise, shareable project report.
- `career/` — CV-ready bullets and a LinkedIn post draft.
- `pead_feasibility/` — eight-stock CAR calculation and a one-month data-access audit.
- `us_herding/` — U.S. daily `Rm`, `CSAD`, and Eq. (3) reproduction.
- `crypto_herding/` — identifier governance, dynamic Top 30/50 construction, daily dispersion, and Eq. (3) inference.

Third-party papers, raw API responses, cache files, personal paths, and large licensed source datasets are intentionally excluded. Selected derived outputs and audit tables are retained so that the research decisions remain reviewable.

## Core formulas

For each date, industry or asset simple returns are converted to percentage-point log returns:

```text
r_i,t = 100 × ln(1 + simple_return_pct_i,t / 100)
```

The cross-sectional market return and dispersion are:

```text
Rm_t   = mean_i(r_i,t)
CSAD_t = mean_i(|r_i,t - Rm_t|)
```

The traditional nonlinear herding regression is:

```text
CSAD_t = c0 + c1 Rm_t + c2 |Rm_t| + c3 Rm_t² + error_t
```

Evidence was defined before reading the Crypto result as `c3 < 0` with a two-sided HAC `p < 0.05`.

## Run the checks

```bash
python -m pip install -r requirements.txt
python -m pytest pead_feasibility/tests us_herding/tests crypto_herding/tests
```

Two U.S. integration checks are skipped until the Fama/French source CSV is downloaded:

```bash
python us_herding/scripts/download_ff49.py
python -m pytest us_herding/tests
```

The PEAD live-data script also requires an `FMP_API_KEY` environment variable. No API key is stored in this repository.

## Research boundaries

- The PEAD component is a feasibility experiment, not a completed PEAD factor replication.
- The U.S. and Crypto components are descriptive and inferential Eq. (3) studies, not causal claims or trading systems.
- Missing Crypto observations use a strict complete-case rule; assets are not forward-filled or substituted.
- Coin Metrics Community does not provide a provably complete inactive/delisted history or historical data vintages, so survivorship and revision limitations remain.
- Results are research outputs, not investment advice.

## Data and code licensing

Project code is released under the MIT License. Selected Coin Metrics-derived data remains subject to Coin Metrics Community's CC BY-NC 4.0 terms. The Fama/French source CSV is not redistributed; the repository provides an official downloader instead. See `DATA_LICENSES.md` for details.

