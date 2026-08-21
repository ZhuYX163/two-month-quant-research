# Reproduce Crypto daily returns, Rm, and CSAD

From the repository root:

```sh
python3 -B crypto_herding/build_crypto_returns_dispersion.py --crypto-dir crypto_herding
python3 -B -m unittest discover -s crypto_herding/tests -p 'test_*.py'
```

The script reads only the cached Stage 05 member-availability file. It does not call an API, alter membership, fill missing prices, or run Eq.3.
