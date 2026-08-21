# Reproduce the 2018–2026 universe audit

From the repository root:

```sh
python3 -B crypto_herding/audit_coinmetrics_universe.py --crypto-dir crypto_herding
python3 -B -m unittest crypto_herding/tests/test_audit_coinmetrics_universe.py
```

Inputs are the cached Community coverage audit files in `crypto_herding/data/02_normalized_coverage/`. This command does not call the API and ends after the universe audit.
