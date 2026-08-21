import importlib.util
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd


SCRIPT = Path(__file__).parents[1] / "pead_car.py"


def load_module():
    if not SCRIPT.exists():
        raise AssertionError(f"Missing deliverable: {SCRIPT}")
    spec = importlib.util.spec_from_file_location("pead_test_only", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PeadTestOnlyTests(unittest.TestCase):
    def test_missing_fmp_key_stops_before_price_download(self):
        module = load_module()
        module.FMP_API_KEY = ""
        with mock.patch.object(
            module,
            "download_prices",
            side_effect=SystemExit("price download reached"),
        ):
            with self.assertRaisesRegex(SystemExit, "FMP_API_KEY not found"):
                module.run_pead_test()

    def test_output_path_points_to_portfolio_project(self):
        module = load_module()
        module_dir = Path(module.__file__).resolve().parent
        self.assertEqual(
            module.OUTPUT_PATH,
            module_dir / "outputs" / "pead_sample_car.csv",
        )
        self.assertEqual(
            module.AUDIT_PATH,
            module_dir / "outputs" / "pead_car_audit.csv",
        )

    def test_approved_eight_ticker_sample(self):
        module = load_module()
        self.assertEqual(
            module.PEAD_TICKERS,
            ["AAPL", "MSFT", "AMD", "SBUX", "ETSY", "ROKU", "KO", "WMT"],
        )
        self.assertEqual(len(set(module.PEAD_TICKERS)), 8)

    def test_simple_returns_uses_percentage_change(self):
        module = load_module()
        dates = pd.bdate_range("2026-01-05", periods=2)
        prices = pd.DataFrame({"TEST": [100.0, 110.0]}, index=dates)
        result = module.simple_returns(prices)
        self.assertAlmostEqual(result.loc[dates[1], "TEST"], 0.10)

    def test_four_day_car_uses_dhs_minus_2_plus_1_window(self):
        module = load_module()
        dates = pd.bdate_range("2026-01-05", periods=6)
        stock = pd.Series([0.01, 0.03, 0.02, -0.01, 0.01, 0.00], index=dates)
        market = pd.Series([0.00, 0.01, 0.01, 0.00, -0.01, 0.00], index=dates)
        result = module.four_day_car(stock, market, dates[2])
        self.assertAlmostEqual(result, 0.03)

    def test_four_day_car_rejects_boundary_window(self):
        module = load_module()
        dates = pd.bdate_range("2026-01-05", periods=4)
        stock = pd.Series(0.01, index=dates)
        market = pd.Series(0.00, index=dates)
        self.assertTrue(np.isnan(module.four_day_car(stock, market, dates[0])))

    def test_event_accepts_two_valid_return_days(self):
        module = load_module()
        dates = pd.bdate_range("2026-01-05", periods=6)
        stock = pd.Series([0.01, np.nan, 0.02, np.nan, 0.01, 0.00], index=dates)
        market = pd.Series(0.00, index=dates)
        result = module.calculate_event(stock, market, dates[2])
        self.assertEqual(result["status"], "valid")
        self.assertEqual(result["valid_return_days"], 2)
        self.assertAlmostEqual(result["car_4day_decimal"], 0.03)

    def test_event_rejects_fewer_than_two_valid_return_days(self):
        module = load_module()
        dates = pd.bdate_range("2026-01-05", periods=6)
        stock = pd.Series([0.01, np.nan, np.nan, np.nan, 0.01, 0.00], index=dates)
        market = pd.Series(0.00, index=dates)
        result = module.calculate_event(stock, market, dates[2])
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(result["rejection_reason"], "fewer_than_2_valid_return_days")

    def test_fmp_parser_returns_dates_and_filters_incomplete_records(self):
        module = load_module()
        rows = [
            {"date": "2026-01-05", "epsActual": 1.2, "time": "amc"},
            {"date": "2026-01-06", "epsActual": None, "time": "bmo"},
        ]
        events = module.parse_earnings_rows(rows, today=pd.Timestamp("2026-01-31"))
        self.assertEqual(events, [pd.Timestamp("2026-01-05")])

    def test_event_exposes_four_daily_audit_components(self):
        module = load_module()
        dates = pd.bdate_range("2026-01-05", periods=6)
        stock = pd.Series([0.01, 0.03, 0.02, -0.01, 0.01, 0.00], index=dates)
        market = pd.Series([0.00, 0.01, 0.01, 0.00, -0.01, 0.00], index=dates)
        result = module.calculate_event(stock, market, dates[2])
        self.assertEqual(
            [row["relative_day"] for row in result["daily_rows"]],
            [-2, -1, 0, 1],
        )
        self.assertAlmostEqual(result["daily_rows"][1]["abnormal_return"], 0.02)

    def test_runner_writes_valid_main_rows_and_all_event_audit_rows(self):
        module = load_module()
        module.FMP_API_KEY = "test-key"
        dates = pd.bdate_range("2026-01-05", periods=7)
        columns = module.PEAD_TICKERS + [module.MARKET_INDEX]
        prices = pd.DataFrame(index=dates, columns=columns, dtype=float)
        for number, column in enumerate(columns, start=1):
            prices[column] = [100 + number * day for day in range(len(dates))]

        events = [dates[1], dates[3]]
        with tempfile.TemporaryDirectory() as temp_dir:
            module.OUTPUT_PATH = Path(temp_dir) / "main.csv"
            module.AUDIT_PATH = Path(temp_dir) / "audit.csv"
            with mock.patch.object(module, "download_prices", return_value=prices), mock.patch.object(
                module, "get_earnings_events_fmp", return_value=events
            ):
                module.run_pead_test()

            main = pd.read_csv(module.OUTPUT_PATH)
            audit = pd.read_csv(module.AUDIT_PATH)
            self.assertEqual(
                list(main.columns),
                [
                    "ticker",
                    "announcement",
                    "valid_return_days",
                    "car_4day_decimal",
                    "car_4day_pct",
                ],
            )
            self.assertEqual(len(main), len(module.PEAD_TICKERS))
            self.assertEqual(set(audit["status"]), {"valid", "rejected"})
            self.assertNotIn("announcement_timing", audit.columns)

            main_fields = module.OUTPUT_PATH.read_text().splitlines()[1].split(",")
            self.assertRegex(main_fields[3], re.compile(r"^-?\d+\.\d{10}$"))
            self.assertRegex(main_fields[4], re.compile(r"^-?\d+\.\d{2}$"))

            valid_audit_line = next(
                line
                for line in module.AUDIT_PATH.read_text().splitlines()[1:]
                if ",valid," in line
            )
            audit_fields = valid_audit_line.split(",")
            self.assertRegex(audit_fields[-2], re.compile(r"^-?\d+\.\d{10}$"))
            self.assertRegex(audit_fields[-1], re.compile(r"^-?\d+\.\d{2}$"))


if __name__ == "__main__":
    unittest.main()
