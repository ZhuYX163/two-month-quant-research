# Crypto CSAD Herding Extension

This component asks whether the same traditional CSAD Eq. (3) test finds herding evidence in a transparent, governed Crypto sample from Coin Metrics Community.

## Research universe

- Period: 2018-01 through 2026-06, subject to data availability.
- Primary universe: dynamic Top 30 assets.
- Robustness universe: dynamic Top 50 assets.
- Membership rule: the prior month-end market capitalization fixes the following month's membership.
- Return rule: percentage-point log returns.
- Aggregation: equal-weighted `Rm` and equal-weighted `CSAD`.
- Missing data: a day is included only when every scheduled member has the required current and previous price. There is no forward-fill or same-month substitution.

## Identifier governance

The API catalog contained 3,078 identifiers with at least one daily metric. The data audit narrowed this to 138 with either `PriceUSD` or `CapMrktCurUSD`, then 135 with both metrics. Those 135 identifiers were reviewed under frozen KEEP, EXCLUDE, and MERGE rules:

- 76 KEEP identifiers;
- 40 EXCLUDE identifiers;
- 19 MERGE identifiers;
- 90 non-excluded canonical assets;
- 80 confirmed-clean assets eligible for ranking.

The classification is an explicit research decision table, not an assumption inferred from ticker text alone. `data/03_universe_governance/` records every decision and its evidence.

## Inference rule

```text
CSAD_t = c0 + c1 Rm_t + c2 |Rm_t| + c3 Rm_t² + error_t
```

Before inspecting the final coefficients, evidence was defined as `c3 < 0` and a two-sided calendar-aware Newey-West HAC `p < 0.05`. HAC lag 8 was fixed for both universes.

## Results

| Universe | Role | N | c3 | HAC p | 95% HAC confidence interval | Verdict |
|---|---|---:|---:|---:|---:|---|
| Top 30 | Primary | 2,952 | 0.000520 | 0.1888 | [-0.000256, 0.001296] | Insufficient evidence |
| Top 50 | Robustness | 2,589 | 0.000550 | 0.2342 | [-0.000356, 0.001455] | Insufficient evidence |

Both estimates are positive and statistically insignificant. This does not prove that the entire Crypto market has no herding. It means the pre-specified Eq. (3) test did not find traditional herding evidence in these governed dynamic samples.

## Public data package

The repository retains source code, governance decisions, selected coverage audits, the daily `Rm`/`CSAD` table, and Eq. (3) results. Raw API pages and large intermediate matrices are excluded to keep the repository reviewable. The included Stage 06 table is sufficient to rerun Eq. (3):

```bash
python crypto_herding/run_crypto_eq3.py --crypto-dir crypto_herding
python -m pytest crypto_herding/tests
```

See `docs/audits/crypto_eq3_audit.md` and `docs/reproduce/EQ3_REPRODUCE.md` for the frozen inference details.

