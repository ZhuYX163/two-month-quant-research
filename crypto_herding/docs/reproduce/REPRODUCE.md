# Reproduce Coin Metrics Community coverage audit

Run from the repository root:

```sh
python3 crypto_herding/audit_coinmetrics_community.py --output-dir crypto_herding
```

Environment used for this run:

- Python: `3.13.9`
- Platform: `macOS-26.5.2-arm64-arm-64bit-Mach-O`
- API base: `https://community-api.coinmetrics.io/v4`
- Authentication: none
- Timezone: UTC for API dates and month ends
- Target metrics: `PriceUSD,CapMrktCurUSD`
- Monthly start: `2013-01-01`

The command makes fresh unauthenticated Community API requests, creates a new timestamped raw cache directory, and overwrites only the derived audit files inside `crypto_herding/data/`.
