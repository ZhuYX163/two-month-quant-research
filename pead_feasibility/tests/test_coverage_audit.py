import importlib.util
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd


SCRIPT = Path(__file__).resolve().parents[1] / "coverage_audit.py"


def load_module():
    if not SCRIPT.exists():
        raise AssertionError(f"Missing deliverable: {SCRIPT}")
    spec = importlib.util.spec_from_file_location("coverage_audit", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CoverageAuditTests(unittest.TestCase):
    def test_nasdaq_trader_parser_keeps_only_real_nyse_rows(self):
        module = load_module()
        fixture = "\n".join(
            [
                "ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol",
                "IBM|International Business Machines Common Stock|N|IBM|N|100|N|IBM",
                "FUND|Example Fund ETF|N|FUND|Y|100|N|FUND",
                "TEST|Test Security|N|TEST|N|100|Y|TEST",
                "AMEX|NYSE American Company|A|AMEX|N|100|N|AMEX",
                "File Creation Time: 0717202612:00|||||||",
            ]
        )

        result = module.parse_nasdaq_trader_otherlisted(fixture)

        self.assertEqual(list(result["symbol"]), ["FUND", "IBM"])
        indexed = result.set_index("symbol")
        self.assertEqual(
            indexed.loc["FUND", "security_type_status"], "known_ineligible"
        )
        self.assertEqual(
            indexed.loc["IBM", "security_type_status"],
            "provisional_non_etf",
        )
        self.assertTrue(
            result["universe_source"]
            .eq("nasdaq_trader_current_otherlisted")
            .all()
        )

    def test_stock_list_402_uses_nasdaq_trader_current_universe(self):
        module = load_module()

        def response(status, rows=None, stop=False):
            return {
                "http_status": status,
                "rows": rows or [],
                "source": "cache",
                "error": "Payment Required" if status == 402 else "",
                "stop_run": stop,
            }

        fallback_candidates = pd.DataFrame(
            [
                {
                    "symbol": "IBM",
                    "company_name": "International Business Machines Common Stock",
                    "exchange": "NYSE",
                    "security_type": "non_etf_unconfirmed",
                    "security_type_status": "provisional_non_etf",
                    "universe_source": "nasdaq_trader_current_otherlisted",
                    "point_in_time_universe_status": "current_list_not_historical",
                }
            ]
        )

        def fake_fmp(endpoint, params, api_key, cache_path, budget):
            if endpoint == "stock-list":
                return response(402)
            if endpoint == "delisted-companies":
                return response(402)
            if endpoint == "profile":
                return response(
                    200,
                    [
                        {
                            "sector": "Technology",
                            "industry": "Information Technology Services",
                            "ipoDate": "1915-11-11",
                        }
                    ],
                )
            if endpoint == "historical-market-capitalization":
                return response(
                    200,
                    [{"date": "2025-05-30", "marketCap": 100.0}],
                )
            if endpoint == "earnings":
                return response(
                    200, [{"date": "2025-04-23", "epsActual": 1.0}]
                )
            raise AssertionError(f"Unexpected endpoint: {endpoint}")

        fallback = {
            "http_status": 200,
            "candidates": fallback_candidates,
            "source": "network",
            "error": "",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(
                module, "RAW_DIR", Path(temp_dir)
            ), mock.patch.object(
                module, "fmp_get_json", side_effect=fake_fmp
            ), mock.patch.object(
                module,
                "get_nasdaq_trader_nyse_candidates",
                return_value=fallback,
            ) as get_fallback:
                detail, manifest = module.collect_fmp_coverage(
                    "secret", module.CallBudget(20)
                )

        get_fallback.assert_called_once()
        self.assertEqual(list(detail["symbol"]), ["IBM"])
        self.assertEqual(
            detail.loc[0, "universe_source"],
            "nasdaq_trader_current_otherlisted",
        )
        self.assertIn(
            "fmp_stock_list_http_402_used_nasdaq_trader_current_fallback",
            manifest["universe_limitations"],
        )

    def test_current_candidate_builder_keeps_nyse_and_preserves_unknown_type(self):
        module = load_module()
        rows = [
            {
                "symbol": "A",
                "name": "A Co",
                "exchangeShortName": "NYSE",
                "type": "stock",
            },
            {
                "symbol": "B",
                "name": "B ETF",
                "exchangeShortName": "NYSE",
                "type": "etf",
            },
            {
                "symbol": "C",
                "name": "C Co",
                "exchangeShortName": "NASDAQ",
                "type": "stock",
            },
            {
                "symbol": "D",
                "name": "D Co",
                "exchange": "New York Stock Exchange",
                "type": None,
            },
        ]

        result = module.build_current_nyse_candidates(rows)

        self.assertEqual(list(result["symbol"]), ["A", "B", "D"])
        indexed = result.set_index("symbol")
        self.assertEqual(
            indexed.loc["B", "security_type_status"], "known_ineligible"
        )
        self.assertEqual(
            indexed.loc["D", "security_type_status"], "unconfirmed"
        )

    def test_market_cap_requires_exact_formation_trading_date(self):
        module = load_module()
        rows = [
            {"symbol": "A", "date": "2025-05-29", "marketCap": 90.0},
            {"symbol": "A", "date": "2025-05-30", "marketCap": 100.0},
        ]

        exact = module.select_exact_market_cap(
            rows, pd.Timestamp("2025-05-30")
        )
        missing = module.select_exact_market_cap(
            rows[:1], pd.Timestamp("2025-05-30")
        )

        self.assertEqual(exact["status"], "usable")
        self.assertEqual(exact["market_cap"], 100.0)
        self.assertEqual(missing["status"], "missing_exact_formation_date")

    def test_cached_response_uses_no_budget_or_network(self):
        module = load_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            cache = Path(temp_dir) / "cached.json"
            cache.write_text(
                json.dumps({"http_status": 200, "rows": [{"symbol": "A"}]})
            )
            budget = module.CallBudget(1)

            with mock.patch.object(module.urllib.request, "urlopen") as urlopen:
                result = module.fmp_get_json(
                    "stock-list", {}, "secret", cache, budget
                )

            urlopen.assert_not_called()
            self.assertEqual(budget.remaining, 1)
            self.assertEqual(result["source"], "cache")

    def test_402_is_recorded_without_key_and_does_not_stop(self):
        module = load_module()
        error = urllib.error.HTTPError(
            "safe-url", 402, "Payment Required", {}, io.BytesIO(b"{}")
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            cache = Path(temp_dir) / "a.json"

            with mock.patch.object(
                module.urllib.request, "urlopen", side_effect=error
            ):
                result = module.fmp_get_json(
                    "earnings",
                    {"symbol": "A"},
                    "secret-value",
                    cache,
                    module.CallBudget(1),
                )

            self.assertEqual(result["http_status"], 402)
            self.assertFalse(result["stop_run"])
            self.assertNotIn("secret-value", cache.read_text())

    def test_429_sets_stop_run_and_preserves_cache(self):
        module = load_module()
        error = urllib.error.HTTPError(
            "safe-url", 429, "Too Many Requests", {}, io.BytesIO(b"{}")
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            cache = Path(temp_dir) / "a.json"

            with mock.patch.object(
                module.urllib.request, "urlopen", side_effect=error
            ):
                result = module.fmp_get_json(
                    "earnings",
                    {"symbol": "A"},
                    "secret",
                    cache,
                    module.CallBudget(1),
                )

            self.assertTrue(result["stop_run"])
            self.assertTrue(cache.exists())

    def test_call_budget_stops_before_an_uncached_request(self):
        module = load_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(module.urllib.request, "urlopen") as urlopen:
                with self.assertRaises(module.RunBudgetReached):
                    module.fmp_get_json(
                        "stock-list",
                        {},
                        "secret",
                        Path(temp_dir) / "a.json",
                        module.CallBudget(0),
                    )
            urlopen.assert_not_called()

    def test_cached_transient_error_is_retried_on_the_next_run(self):
        module = load_module()
        response = mock.MagicMock()
        response.status = 200
        response.read.return_value = b'[{"symbol": "A"}]'
        response.__enter__.return_value = response
        with tempfile.TemporaryDirectory() as temp_dir:
            cache = Path(temp_dir) / "cached.json"
            cache.write_text(
                json.dumps({"http_status": 429, "rows": [], "error": "rate"})
            )
            budget = module.CallBudget(1)

            with mock.patch.object(
                module.urllib.request, "urlopen", return_value=response
            ) as urlopen:
                result = module.fmp_get_json(
                    "stock-list", {}, "secret", cache, budget
                )

            urlopen.assert_called_once()
            self.assertEqual(result["http_status"], 200)
            self.assertEqual(budget.remaining, 0)

    def test_delisted_collection_paginates_until_a_short_page(self):
        module = load_module()
        page_zero = [{"symbol": f"D{number}"} for number in range(100)]
        responses = [
            {
                "http_status": 200,
                "rows": page_zero,
                "source": "network",
                "error": "",
                "stop_run": False,
            },
            {
                "http_status": 200,
                "rows": [{"symbol": "LAST"}],
                "source": "network",
                "error": "",
                "stop_run": False,
            },
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(
                module, "RAW_DIR", Path(temp_dir)
            ), mock.patch.object(
                module, "fmp_get_json", side_effect=responses
            ) as get_json:
                result = module.collect_delisted_rows(
                    "secret", module.CallBudget(10)
                )

        self.assertTrue(result["complete"])
        self.assertEqual(len(result["rows"]), 101)
        self.assertEqual(get_json.call_args_list[0].args[1]["page"], 0)
        self.assertEqual(get_json.call_args_list[1].args[1]["page"], 1)

    def test_collector_preserves_every_candidate_and_endpoint_reason(self):
        module = load_module()

        def ok(rows):
            return {
                "http_status": 200,
                "rows": rows,
                "source": "network",
                "error": "",
                "stop_run": False,
            }

        payment_required = {
            "http_status": 402,
            "rows": [],
            "source": "network",
            "error": "Payment Required",
            "stop_run": False,
        }
        responses = {
            ("stock-list", None): ok(
                [
                    {
                        "symbol": "A",
                        "name": "A Co",
                        "exchangeShortName": "NYSE",
                        "type": "stock",
                    },
                    {
                        "symbol": "B",
                        "name": "B Co",
                        "exchangeShortName": "NYSE",
                        "type": "stock",
                    },
                ]
            ),
            ("delisted-companies", None): payment_required,
            ("profile", "A"): ok(
                [
                    {
                        "symbol": "A",
                        "sector": "Technology",
                        "industry": "Software",
                    }
                ]
            ),
            ("historical-market-capitalization", "A"): ok(
                [
                    {
                        "symbol": "A",
                        "date": "2025-05-30",
                        "marketCap": 100.0,
                    }
                ]
            ),
            ("earnings", "A"): ok(
                [{"date": "2025-05-20", "epsActual": 1.0}]
            ),
            ("profile", "B"): ok(
                [
                    {
                        "symbol": "B",
                        "sector": "Financial Services",
                        "industry": "Banks",
                    }
                ]
            ),
            ("historical-market-capitalization", "B"): payment_required,
            ("earnings", "B"): ok([]),
        }

        def fake_get(endpoint, params, api_key, cache_path, budget):
            return responses[(endpoint, params.get("symbol"))]

        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(
                module, "RAW_DIR", Path(temp_dir) / "raw"
            ), mock.patch.object(
                module, "fmp_get_json", side_effect=fake_get
            ):
                detail, manifest = module.collect_fmp_coverage(
                    "secret", module.CallBudget(20)
                )

        self.assertEqual(set(detail["symbol"]), {"A", "B"})
        indexed = detail.set_index("symbol")
        self.assertTrue(bool(indexed.loc["A", "market_cap_usable"]))
        self.assertEqual(indexed.loc["B", "exclusion_reason"], "financial_firm")
        self.assertIn(
            "delisted_endpoint_http_402", manifest["universe_limitations"]
        )

    def test_collector_marks_unprocessed_rows_after_budget_stop(self):
        module = load_module()
        stock_rows = [
            {
                "symbol": symbol,
                "name": symbol,
                "exchangeShortName": "NYSE",
                "type": "stock",
            }
            for symbol in ["A", "B"]
        ]
        calls = 0

        def fake_get(endpoint, params, api_key, cache_path, budget):
            nonlocal calls
            calls += 1
            if endpoint == "stock-list":
                return {
                    "http_status": 200,
                    "rows": stock_rows,
                    "source": "cache",
                    "error": "",
                    "stop_run": False,
                }
            if endpoint == "delisted-companies":
                return {
                    "http_status": 200,
                    "rows": [],
                    "source": "cache",
                    "error": "",
                    "stop_run": False,
                }
            raise module.RunBudgetReached("budget")

        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(
                module, "RAW_DIR", Path(temp_dir) / "raw"
            ), mock.patch.object(
                module, "fmp_get_json", side_effect=fake_get
            ):
                detail, manifest = module.collect_fmp_coverage(
                    "secret", module.CallBudget(0)
                )

        self.assertEqual(len(detail), 2)
        self.assertTrue(
            detail["coverage_status"].eq("not_processed_call_budget").all()
        )
        self.assertFalse(manifest["run_complete"])
        self.assertEqual(manifest["stopped_reason"], "fmp_call_budget_reached")
        self.assertEqual(calls, 3)

    def test_collector_stops_symbol_requests_immediately_after_429(self):
        module = load_module()
        calls = []

        def fake_get(endpoint, params, api_key, cache_path, budget):
            calls.append(endpoint)
            if endpoint == "stock-list":
                return {
                    "http_status": 200,
                    "rows": [
                        {
                            "symbol": "A",
                            "name": "A",
                            "exchangeShortName": "NYSE",
                            "type": "stock",
                        }
                    ],
                    "source": "network",
                    "error": "",
                    "stop_run": False,
                }
            if endpoint == "delisted-companies":
                return {
                    "http_status": 200,
                    "rows": [],
                    "source": "network",
                    "error": "",
                    "stop_run": False,
                }
            return {
                "http_status": 429,
                "rows": [],
                "source": "network",
                "error": "Too Many Requests",
                "stop_run": True,
            }

        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(
                module, "RAW_DIR", Path(temp_dir)
            ), mock.patch.object(
                module, "fmp_get_json", side_effect=fake_get
            ):
                detail, manifest = module.collect_fmp_coverage(
                    "secret", module.CallBudget(10)
                )

        self.assertEqual(calls, ["stock-list", "delisted-companies", "profile"])
        self.assertFalse(manifest["run_complete"])
        self.assertEqual(manifest["stopped_reason"], "fmp_http_429")
        self.assertEqual(detail.loc[0, "profile_http_status"], 429)

    def test_collector_excludes_post_cutoff_ipo_and_unconfirmed_security_type(self):
        module = load_module()

        def ok(rows):
            return {
                "http_status": 200,
                "rows": rows,
                "source": "network",
                "error": "",
                "stop_run": False,
            }

        responses = {
            ("stock-list", None): ok(
                [
                    {
                        "symbol": "NEW",
                        "name": "New Co",
                        "exchangeShortName": "NYSE",
                        "type": "stock",
                    },
                    {
                        "symbol": "UNKNOWN",
                        "name": "Unknown Co",
                        "exchangeShortName": "NYSE",
                        "type": None,
                    },
                ]
            ),
            ("delisted-companies", None): ok([]),
            ("profile", "NEW"): ok(
                [{"sector": "Technology", "industry": "Software", "ipoDate": "2025-06-01"}]
            ),
            ("profile", "UNKNOWN"): ok(
                [{"sector": "Technology", "industry": "Software", "ipoDate": "2020-01-01"}]
            ),
            ("historical-market-capitalization", "NEW"): ok(
                [{"date": "2025-05-30", "marketCap": 100.0}]
            ),
            ("historical-market-capitalization", "UNKNOWN"): ok(
                [{"date": "2025-05-30", "marketCap": 50.0}]
            ),
            ("earnings", "NEW"): ok([{"date": "2025-05-20", "epsActual": 1.0}]),
            ("earnings", "UNKNOWN"): ok([{"date": "2025-05-20", "epsActual": 1.0}]),
        }

        def fake_get(endpoint, params, api_key, cache_path, budget):
            return responses[(endpoint, params.get("symbol"))]

        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(
                module, "RAW_DIR", Path(temp_dir)
            ), mock.patch.object(module, "fmp_get_json", side_effect=fake_get):
                detail, _ = module.collect_fmp_coverage(
                    "secret", module.CallBudget(20)
                )

        indexed = detail.set_index("symbol")
        self.assertEqual(
            indexed.loc["NEW", "exclusion_reason"], "ipo_after_formation_date"
        )
        self.assertFalse(bool(indexed.loc["NEW", "listed_by_formation_date"]))
        self.assertEqual(
            indexed.loc["UNKNOWN", "exclusion_reason"],
            "security_type_unconfirmed",
        )

    def test_yahoo_coverage_requires_two_trading_days_and_two_return_pairs(self):
        module = load_module()
        calendar = pd.bdate_range("2025-05-19", "2025-05-30")
        prices = pd.DataFrame(
            {
                "A": np.arange(len(calendar), dtype=float) + 100,
                "B": np.arange(len(calendar), dtype=float) + 50,
                module.MARKET_INDEX: np.arange(len(calendar), dtype=float) + 200,
            },
            index=calendar,
        )

        def usable(symbol, announcement_date):
            row = {column: "" for column in module.DETAIL_COLUMNS}
            row.update(
                {
                    "formation_month_end": "2025-05-30",
                    "portfolio_month": "2025-06",
                    "symbol": symbol,
                    "company_name": symbol,
                    "security_type_status": "known_eligible",
                    "classification_usable": True,
                    "is_financial": False,
                    "market_cap_usable": True,
                    "earnings_usable": True,
                    "latest_announcement_as_of_cutoff": announcement_date,
                    "coverage_status": "fmp_ready",
                    "exclusion_reason": "",
                }
            )
            return row

        detail = pd.DataFrame(
            [usable("A", "2025-05-27"), usable("B", "2025-05-29")],
            columns=module.DETAIL_COLUMNS,
        )

        with mock.patch.object(
            module, "download_price_chunk", return_value=prices
        ):
            result = module.assess_yahoo_coverage(detail)

        indexed = result.set_index("symbol")
        self.assertTrue(bool(indexed.loc["A", "car_ready"]))
        self.assertGreaterEqual(indexed.loc["A", "valid_return_pairs"], 2)
        self.assertEqual(
            indexed.loc["B", "exclusion_reason"],
            "latest_announcement_too_close_to_month_end",
        )

    def test_yahoo_coverage_does_not_replace_an_ineligible_latest_event(self):
        module = load_module()
        row = {column: "" for column in module.DETAIL_COLUMNS}
        row.update(
            {
                "formation_month_end": "2025-05-30",
                "portfolio_month": "2025-06",
                "symbol": "A",
                "market_cap_usable": True,
                "earnings_usable": True,
                "latest_announcement_as_of_cutoff": "2024-11-29",
                "coverage_status": "fmp_ready",
                "exclusion_reason": "",
            }
        )

        with mock.patch.object(module, "download_price_chunk") as download:
            result = module.assess_yahoo_coverage(
                pd.DataFrame([row], columns=module.DETAIL_COLUMNS)
            )

        download.assert_not_called()
        self.assertEqual(result.loc[0, "exclusion_reason"], "latest_announcement_older_than_six_months")

    def test_summary_reconciles_candidates_and_emits_no_breakpoints(self):
        module = load_module()

        def final_row(symbol, reason):
            row = {column: "" for column in module.DETAIL_COLUMNS}
            row.update(
                {
                    "formation_month_end": "2025-05-30",
                    "portfolio_month": "2025-06",
                    "symbol": symbol,
                    "company_name": symbol,
                    "profile_http_status": 200,
                    "market_cap_http_status": 200 if symbol != "C" else 402,
                    "earnings_http_status": 200,
                    "car_ready": reason == "car_ready",
                    "coverage_status": (
                        "car_ready" if reason == "car_ready" else "excluded"
                    ),
                    "exclusion_reason": "" if reason == "car_ready" else reason,
                }
            )
            return row

        detail = pd.DataFrame(
            [
                final_row("A", "car_ready"),
                final_row("B", "financial_firm"),
                final_row("C", "market_cap_http_402"),
            ],
            columns=module.DETAIL_COLUMNS,
        )
        manifest = {
            "candidate_count": 3,
            "processed_count": 3,
            "run_complete": True,
            "stopped_reason": "",
        }

        summary = module.build_summary(detail, manifest)

        self.assertEqual(
            int(
                summary.loc[
                    summary["metric"] == "candidate_count", "count"
                ].iloc[0]
            ),
            3,
        )
        self.assertEqual(
            int(
                summary.loc[
                    summary["metric"] == "accounted_candidate_count", "count"
                ].iloc[0]
            ),
            3,
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            with mock.patch.object(module, "OUTPUT_DIR", Path(temp_dir)):
                module.write_outputs(detail, summary, manifest)
            output_root = Path(temp_dir)
            self.assertTrue(
                (output_root / "nyse_coverage_detail_2025-05-30.csv").exists()
            )
            saved_manifest = json.loads(
                (output_root / "run_manifest_2025-05-30.json").read_text()
            )
            self.assertFalse(saved_manifest["breakpoints_calculated"])
            self.assertFalse(saved_manifest["formal_dhs_replication"])
            self.assertFalse(list(output_root.rglob("*breakpoint*")))

    def test_missing_key_stops_before_fmp_collection(self):
        module = load_module()
        with mock.patch.dict(module.os.environ, {}, clear=True), mock.patch.object(
            module, "collect_fmp_coverage"
        ) as collect:
            with self.assertRaisesRegex(SystemExit, "FMP_API_KEY not found"):
                module.run_coverage_audit()
        collect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
