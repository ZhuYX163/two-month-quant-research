# Reproduce the daily model-input audit

From the repository root:

```sh
python3 -B crypto_herding/audit_coinmetrics_universe.py --crypto-dir crypto_herding
python3 -B crypto_herding/audit_crypto_daily_model_input.py --crypto-dir crypto_herding
python3 -B -m unittest discover -s crypto_herding/tests -p 'test_*.py'
```

These commands use the cached Coin Metrics Community files and do not call the API. This stage ends after validating the daily research inputs.
