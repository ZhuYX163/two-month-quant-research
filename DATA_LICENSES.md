# Data Sources and Redistribution Notes

## Coin Metrics Community

The Crypto study uses Coin Metrics Community API data. Coin Metrics publishes its Community data under the Creative Commons Attribution-NonCommercial 4.0 International license.

- Source: https://github.com/coinmetrics/data
- License: https://creativecommons.org/licenses/by-nc/4.0/
- Attribution: Coin Metrics Community Network Data

This repository includes selected derived tables needed to review the universe decisions and Eq. (3) result. Large raw responses and intermediate matrices are excluded.

## Kenneth R. French Data Library

The U.S. study uses the "49 Industry Portfolios — Daily" dataset from the Kenneth R. French Data Library.

- Library: https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html
- Dataset: https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/49_Industry_Portfolios_daily_CSV.zip

The original source CSV is not redistributed here. `us_herding/scripts/download_ff49.py` downloads it directly from the official source.

## FMP and Yahoo Finance

The PEAD feasibility component obtains earnings dates from Financial Modeling Prep when a user supplies their own API key, and adjusted prices from Yahoo Finance through `yfinance`. Their data is not relicensed by this repository. Included CSVs are research outputs from the original feasibility run.

