# CV-ready project entry

## Independent Quantitative Research Project — PEAD and Cross-Market Herding

- Built and audited Python pipelines for PEAD event-level CARs and CSAD herding tests, separating engineering validity from whether the empirical hypothesis was supported.
- Reproduced the traditional U.S. CSAD Eq. (3) test on 5,043 daily observations across 49 industry portfolios using OLS and Newey-West/HAC inference; obtained a positive, insignificant nonlinear coefficient (`c3 = 0.002023`, `p = 0.5384`), consistent with no traditional U.S. herding evidence.
- Governed 3,078 Coin Metrics identifiers into 80 confirmed-clean canonical Crypto assets, constructed lagged dynamic Top 30/50 universes, and produced equal-weighted daily `Rm` and `CSAD` without forward-filling or same-month substitution.
- Extended Eq. (3) to 2,952 Top 30 and 2,589 Top 50 Crypto days; both pre-specified tests returned positive, insignificant `c3` estimates, while the curated public package passed 84 automated checks.

## Short two-bullet version

- Developed reproducible PEAD and CSAD-herding research pipelines in Python, including event-study CARs, point-in-time data-feasibility audits, OLS, and Newey-West/HAC inference across U.S. equities and Crypto.
- Audited 3,078 Coin Metrics identifiers into 80 confirmed-clean assets and tested dynamic Top 30/50 Crypto universes; reported statistically insufficient evidence honestly rather than converting a null result into a trading claim.
