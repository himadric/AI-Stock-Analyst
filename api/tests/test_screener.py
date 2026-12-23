"""
Offline tests for the stock screener: what a snapshot row holds, which stocks
match, and what is accepted from the model. No API keys, network or database.
Run from api/:

    python -m unittest discover tests
"""
import json
import os
import sys
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services import screener_service as screener_module
from app.services.screener_service import FIELDS, ScreenerError, ScreenerService, build_row, clean_criteria

INFO = {
    "longName": "Acme Corp", "sector": "Technology", "industry": "Semiconductors", "currentPrice": 80.0,
    "fiftyTwoWeekHigh": 100.0, "marketCap": 5_000_000_000, "revenueGrowth": 0.25, "profitMargins": -0.1,
    "trailingPE": "Infinity", "forwardPE": 18.0, "dividendRate": 2.0, "dividendYield": 2.5, "debtToEquity": 150.0,
    "returnOnEquity": 0.2,
}
SCORE = {"total_score": 6.5, "factors": {"roic": {"value": 0.0}, "rnd_intensity": {"value": 12.0}}}


def stock(ticker, name=None, size="Mid Cap", sector="Technology", industry="Semiconductors", **figures):
    return {"ticker": ticker, "name": name or ticker, "size": size, "sector": sector, "industry": industry,
            **dict.fromkeys(FIELDS), **figures}


STOCKS = [
    stock("FAST", revenue_growth=40.0, peg=0.8, score=7.0),
    stock("EDGE", revenue_growth=20.0, peg=1.0, score=9.0),
    stock("NOPEG", revenue_growth=30.0, score=8.0),
    stock("SLOW", revenue_growth=5.0, score=10.0),
    stock("BANK", size="Large Cap", sector="Financial Services", industry="Banks - Regional", revenue_growth=50.0, peg=0.5),
    stock("BLANK", size="Small Cap", sector=None, industry=None),
]


def run(criteria, limit=100, snapshot=None):
    snapshot = {"stocks": STOCKS, "updated_at": datetime(2026, 12, 23, 5)} if snapshot is None else snapshot
    database = {"screener": SimpleNamespace(find_one=lambda _: snapshot)}
    with mock.patch.object(screener_module.db, "get_db", return_value=database):
        return ScreenerService().run(criteria, limit)


def tickers(result):
    return [s["ticker"] for s in result["results"]]


class BuildRow(unittest.TestCase):
    def test_units(self):
        row = build_row("ACME", "Mid Cap", INFO, SCORE, 0.7)
        self.assertEqual(
            {k: row[k] for k in ("market_cap", "revenue_growth", "profit_margin", "dividend_yield", "debt_to_equity",
                                 "roe", "below_high", "score", "rnd_intensity", "peg")},
            {"market_cap": 5.0, "revenue_growth": 25.0, "profit_margin": -10.0, "dividend_yield": 2.5,
             "debt_to_equity": 1.5, "roe": 20.0, "below_high": 20.0, "score": 6.5, "rnd_intensity": 12.0, "peg": 0.7})

    def test_missing_figures_are_none_not_zero(self):
        row = build_row("ACME", "Mid Cap", {"currentPrice": 10.0, "profitMargins": float("nan")}, None, None)
        for field in set(FIELDS) - {"price", "dividend_yield"}:
            self.assertIsNone(row[field], field)
        self.assertIsNone(build_row("ACME", "Mid Cap", INFO, SCORE, None)["roic"])

    def test_meaningless_ratios_are_dropped(self):
        row = build_row("ACME", "Mid Cap", {**INFO, "forwardPE": -4.0}, SCORE, -2.0)
        self.assertEqual((row["pe"], row["forward_pe"], row["peg"]), (None, None, None))

    def test_no_price_means_no_row(self):
        self.assertIsNone(build_row("GONE", "Mid Cap", {}, None, None))

    def test_row_has_every_field(self):
        self.assertLessEqual(set(FIELDS), set(build_row("ACME", "Mid Cap", INFO, SCORE, 1)))


class Run(unittest.TestCase):
    GROWTH = {"field": "revenue_growth", "op": "min", "value": 20}
    PEG = {"field": "peg", "op": "max", "value": 1}

    def test_all_filters_apply_and_limits_are_inclusive(self):
        result = run({"filters": [self.GROWTH, self.PEG], "sizes": ["Mid Cap"]})
        self.assertEqual(tickers(result), ["EDGE", "FAST"])

    def test_counts_only_missing_stocks_that_could_match(self):
        # NOPEG and BLANK could match; SLOW also has no PEG but already fails on growth.
        result = run({"filters": [self.GROWTH, self.PEG]})
        self.assertEqual((result["total"], result["missing_data"]), (3, 2))

    def test_sector_and_industry(self):
        self.assertEqual(tickers(run({"sectors": ["Financial Services"]})), ["BANK"])
        self.assertEqual(tickers(run({"industry": "Semiconductor"})), ["SLOW", "EDGE", "NOPEG", "FAST"])

    def test_missing_sort_figure_goes_last_both_ways(self):
        for order in ("asc", "desc"):
            self.assertEqual(set(tickers(run({"sort_by": "peg", "sort_order": order}))[3:]), {"NOPEG", "SLOW", "BLANK"})
        self.assertEqual(tickers(run({"sort_by": "peg", "sort_order": "asc"}))[:3], ["BANK", "FAST", "EDGE"])

    def test_limit_does_not_change_total(self):
        result = run({}, limit=2)
        self.assertEqual((len(result["results"]), result["total"], result["universe"]), (2, 6, 6))

    def test_updated_at_carries_a_timezone(self):
        self.assertIsNotNone(run({})["updated_at"].tzinfo)

    def test_no_snapshot_yet(self):
        result = run({}, snapshot={})
        self.assertEqual((result["results"], result["universe"], result["updated_at"]), ([], 0, None))


class Parse(unittest.TestCase):
    def parse(self, message):
        service = ScreenerService()
        service._client = SimpleNamespace(messages=SimpleNamespace(create=lambda **_: message))
        return service.parse("anything")

    def test_unknown_values_are_dropped(self):
        raw = {
            "filters": [{"field": "peg", "op": "max", "value": 1}, {"field": "rsi", "op": "max", "value": 30},
                        {"field": "pe", "op": "max", "value": None}],
            "sizes": ["Mega Cap", "Mid Cap"], "sectors": ["Tech"], "industry": " bank ", "sort_by": "rsi",
            "unsupported": ["oversold on RSI"],
        }
        block = SimpleNamespace(type="tool_use", input=raw)
        self.assertEqual(self.parse(SimpleNamespace(stop_reason="tool_use", content=[block])), {
            "filters": [{"field": "peg", "op": "max", "value": 1.0}], "sizes": ["Mid Cap"], "sectors": [],
            "industry": "bank", "sort_by": "score", "sort_order": "desc", "unsupported": ["oversold on RSI"],
        })

    def test_a_cut_off_or_refused_answer_is_an_error(self):
        for reason in ("max_tokens", "refusal"):
            with self.assertRaises(ScreenerError):
                self.parse(SimpleNamespace(stop_reason=reason, content=[]))

    def test_clean_criteria_defaults(self):
        self.assertEqual(clean_criteria({}), {
            "filters": [], "sizes": [], "sectors": [], "industry": "", "sort_by": "score", "sort_order": "desc"})


class AgentTool(unittest.TestCase):
    def test_result_fits_and_shows_the_figures_asked_about(self):
        from app.agent import tools
        many = [{**stock(f"T{i}", name="A Fairly Long Company Name Incorporated"), **dict.fromkeys(FIELDS, 1234.56)}
                for i in range(50)]
        database = {"screener": SimpleNamespace(find_one=lambda _: {"stocks": many, "updated_at": datetime(2026, 1, 1)})}
        filters = [{"field": f, "op": "min", "value": 1} for f in ("peg", "roic", "roe", "revenue_growth")]
        with mock.patch.object(screener_module.db, "get_db", return_value=database):
            result = json.loads(tools.dispatch("screen_stocks", {"filters": filters, "limit": 99}))
        self.assertEqual(len(result["results"]), 20)
        self.assertIn("roic", result["results"][0])
        self.assertNotIn("forward_pe", result["results"][0])


if __name__ == "__main__":
    unittest.main()
