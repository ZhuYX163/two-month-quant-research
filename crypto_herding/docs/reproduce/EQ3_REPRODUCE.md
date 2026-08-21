# Reproduce Crypto Eq.3 herding-effect test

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
