"""
Tool registry for the conversational analyst agent (Path A).

Every tool here wraps an EXISTING service method — no new data-fetching
logic lives here. Adding one is: write its schema, write a one-line
dispatch function that calls the service and (if the payload is large)
trims it, add both to TOOLS / TOOL_DISPATCH. See CLAUDE.md "Adding an
agent tool".

`propose_watchlist_add` is the one exception: it never touches the
database. It only signals a proposal, which the chat endpoint surfaces to
the frontend as a distinct event; the actual write happens when the user
clicks Confirm, through the existing, already-authenticated
POST /api/watchlist endpoint. The agent loop has no code path that can
write to the watchlist on its own.

This module's TOOLS/TOOL_DISPATCH are not the model's complete toolset,
though - agent/loop.py appends agent/mcp_client.py's discover_tools() to
TOOLS before every turn, and dispatch() below falls through to
mcp_client.call_tool() for any name it doesn't recognize. Those tools
aren't written here at all; they come from whatever an external MCP
server currently exposes.
"""
import json
import traceback
from app.services.finance import FinanceService
from app.services.sec import SECService, is_sec_url
from app.services.sentiment_service import SentimentService
from app.services.institution_service import InstitutionService
from app.services.congress_service import CongressService
from app.services.simulation import SimulationService
from app.services.filing_search_service import FilingSearchService
from app.services.smart_money_service import SmartMoneyService
from app.services.screener_service import CRITERIA_PROPERTIES, ScreenerService
from app.services.graph_service import GraphService
from app.services.filing_graph_service import FilingGraphService
from app.services.filing_graph_writer import FilingGraphWriter
from app.services.filing_relationship_extractor import RELATIONSHIP_TYPES, FilingRelationshipExtractor
from app.agent import mcp_client
from app.agent import skills
from app.db import db

finance_service = FinanceService()
sec_service = SECService()
sentiment_service = SentimentService()
institution_service = InstitutionService()
congress_service = CongressService()
simulation_service = SimulationService()
filing_search_service = FilingSearchService()
smart_money_service = SmartMoneyService()
screener_service = ScreenerService()
graph_service = GraphService()
filing_graph_service = FilingGraphService(graph_service, filing_search_service, sec_service)
filing_graph_writer = FilingGraphWriter(
    filing_search_service, graph_service, FilingRelationshipExtractor(filing_graph_service.resolver)
)


def _cap_list(items, limit, label="items"):
    if isinstance(items, list) and len(items) > limit:
        return items[:limit] + [{"_note": f"truncated to {limit} of {len(items)} {label}"}]
    return items


# ---- dispatch functions -----------------------------------------------

def _search_tickers(query: str):
    return sec_service.search_tickers(query)


def _get_company_info(ticker: str):
    return finance_service.get_company_info(ticker)


def _get_quotes(tickers: list):
    return finance_service.get_quotes(tickers)


def _get_stock_history(ticker: str, period: str = "3mo", interval: str = "1d"):
    data = finance_service.get_stock_history(ticker, period, interval)
    if isinstance(data, list) and len(data) > 60:
        data = data[-60:]
        data[0]["_note"] = "showing the most recent 60 bars only"
    return data


def _get_quarterly_financials(ticker: str):
    return finance_service.get_quarterly_financials(ticker)


def _get_quarterly_balance_sheet(ticker: str):
    return finance_service.get_quarterly_balance_sheet(ticker)


def _get_quarterly_cash_flow(ticker: str):
    return finance_service.get_quarterly_cash_flow(ticker)


def _get_quarterly_ratios(ticker: str):
    return finance_service.get_quarterly_ratios(ticker)


def _get_forecast(ticker: str):
    return finance_service.get_forecast(ticker)


def _get_analyst_actions(ticker: str):
    return _cap_list(finance_service.get_analyst_actions(ticker), 15, "actions")


def _get_ownership_details(ticker: str):
    return finance_service.get_ownership_details(ticker)


def _get_peer_comparison(ticker: str):
    return finance_service.get_peer_comparison(ticker)


def _get_future_leader_score(ticker: str):
    return finance_service.get_future_leader_score(ticker)


def _get_rankings(category: str = "Small Cap", limit: int = 10):
    return finance_service.get_rankings(category, page=1, limit=min(limit, 25))


def _screen_stocks(limit: int = 10, **criteria):
    result = screener_service.run(criteria, limit=max(1, min(limit, 20)))
    # Only the figures the question is about, so 20 stocks fit in one tool result.
    shown = {"score", "price", "market_cap", criteria.get("sort_by"), *(f["field"] for f in criteria.get("filters") or [])}
    keep = {"ticker", "name", "size", "sector", *shown}
    result["results"] = [{k: v for k, v in s.items() if k in keep} for s in result["results"]]
    if not result["universe"]:
        result["note"] = "The screener has no data yet. It fills when the Update Leaderboard job next runs."
    return result


def _get_company_news(ticker: str):
    return _cap_list(finance_service.get_company_news(ticker), 10, "articles")


def _get_brand_sentiment(ticker: str):
    return sentiment_service.get_brand_sentiment(ticker)


def _get_vanguard_trades(limit: int = 10):
    return institution_service.get_vanguard_trades(limit=min(limit, 20))


def _get_munro_trades(limit: int = 10):
    return institution_service.get_munro_trades(limit=min(limit, 20))


def _get_congress_trades(limit: int = 20):
    return congress_service.get_recent_trades(limit=min(limit, 50))


def _get_macro_indicators():
    return finance_service.get_macro_indicators()


def _get_sector_performance():
    return finance_service.get_sector_performance()


def _run_dcf_simulation(ticker: str, wacc: float = 0.09, bear_case: bool = False):
    result = simulation_service.run_dcf_simulation(ticker, wacc=wacc, bear_case=bear_case)
    if isinstance(result, dict):
        result = {k: v for k, v in result.items() if k != "histogram"}
    return result


def _get_filings(ticker: str):
    return _cap_list(sec_service.get_filings(ticker), 10, "filings")


def _get_filing_text(url: str):
    # Restrict to sec.gov: `url` is effectively model-chosen (from filing/news
    # content it has read), so this needs a real allow-list, not just trust in
    # the tool description, to stay closed against indirect prompt injection.
    if not is_sec_url(url):
        return {"error": "get_filing_text only fetches sec.gov URLs (use a URL from get_filings)."}
    text = sec_service.get_filing_text(url)
    if not text:
        return {"error": "Could not fetch that filing"}
    truncated = len(text) > 15000
    return {"text": text[:15000], "truncated": truncated}


def _search_filings(ticker: str, query: str, limit: int = 5):
    return filing_search_service.search_filings(ticker, query, limit=limit)


def _find_smart_money_convergence(limit: int = 10):
    return smart_money_service.find_convergence(limit=limit)


def _get_investment_verdict(ticker: str):
    """
    Gathers everything needed for a Buy/Hold/Sell judgment in one call,
    instead of leaving the model to chain 6+ separate tool calls (slower,
    costlier, and not guaranteed to cover the same ground every time).
    Deliberately excludes the DCF simulation - that's slow (several
    seconds on its own) and the model can still call run_dcf_simulation
    separately if a deeper valuation model is actually wanted.

    Each piece is trimmed to what a verdict needs, not the full raw
    service response - company_info alone has ~35 fields including long
    business-summary text and an executive list that would otherwise
    bloat this well past dispatch()'s truncation cap before the model
    ever sees the smart-money or sentiment signal at the end.
    """
    info = finance_service.get_company_info(ticker) or {}
    fundamentals = {
        k: info.get(k)
        for k in (
            "name", "sector", "industry", "current_price", "market_cap",
            "pe_ratio", "forward_pe", "peg_ratio", "price_to_sales",
            "profit_margin", "roe", "free_cash_flow", "debt_to_equity",
            "current_ratio", "dividend_yield", "beta",
            "fifty_two_week_low", "fifty_two_week_high", "revenue_growth", "is_etf",
        )
    }

    quarterly = finance_service.get_quarterly_financials(ticker) or []
    quarterly_trend = [
        {k: q.get(k) for k in ("date", "revenue", "net_income", "operating_income", "diluted_eps")}
        for q in quarterly
    ]

    sentiment = sentiment_service.get_brand_sentiment(ticker) or {}

    return {
        "ticker": ticker,
        "fundamentals": fundamentals,
        "quarterly_trend": quarterly_trend,
        "analyst_forecast": finance_service.get_forecast(ticker),
        "recent_analyst_actions": _get_analyst_actions(ticker)[:5],
        "future_leader_score": finance_service.get_future_leader_score(ticker),
        "smart_money_signal": smart_money_service.get_ticker_signal(ticker),
        "brand_sentiment": sentiment.get("analysis"),
    }


def _get_ticker_relationships(ticker: str):
    result = graph_service.get_relationships(ticker)
    if not result:
        return {"ticker": ticker.upper(), "note": "Relationship graph unavailable or has no data for this ticker."}
    return result


def _search_filing_relationships(
    company: str, query: str, relationship_types: list | None = None, include_indirect: bool = False, limit: int = 6
):
    return filing_graph_service.search(company, query, relationship_types, include_indirect, limit)


def _get_watchlist():
    return list(db.get_db().watchlist.find({}, {"_id": 0}))


def _propose_watchlist_add(ticker: str, reason: str):
    # Deliberately does NOT write anything. See module docstring.
    return {"status": "proposed", "ticker": ticker.upper(), "note": "Shown to the user for confirmation; not added yet."}


def _load_skill(skill_id: str):
    # Returns a plain string, not a dict - the markdown IS the payload,
    # not data to wrap. json.dumps() in dispatch() still makes it a valid
    # tool_result string either way.
    return skills.load_skill(skill_id)


TOOL_DISPATCH = {
    "search_tickers": _search_tickers,
    "get_company_info": _get_company_info,
    "get_quotes": _get_quotes,
    "get_stock_history": _get_stock_history,
    "get_quarterly_financials": _get_quarterly_financials,
    "get_quarterly_balance_sheet": _get_quarterly_balance_sheet,
    "get_quarterly_cash_flow": _get_quarterly_cash_flow,
    "get_quarterly_ratios": _get_quarterly_ratios,
    "get_forecast": _get_forecast,
    "get_analyst_actions": _get_analyst_actions,
    "get_ownership_details": _get_ownership_details,
    "get_peer_comparison": _get_peer_comparison,
    "get_future_leader_score": _get_future_leader_score,
    "get_rankings": _get_rankings,
    "screen_stocks": _screen_stocks,
    "get_company_news": _get_company_news,
    "get_brand_sentiment": _get_brand_sentiment,
    "get_vanguard_trades": _get_vanguard_trades,
    "get_munro_trades": _get_munro_trades,
    "get_congress_trades": _get_congress_trades,
    "get_macro_indicators": _get_macro_indicators,
    "get_sector_performance": _get_sector_performance,
    "run_dcf_simulation": _run_dcf_simulation,
    "get_filings": _get_filings,
    "get_filing_text": _get_filing_text,
    "search_filings": _search_filings,
    "find_smart_money_convergence": _find_smart_money_convergence,
    "get_investment_verdict": _get_investment_verdict,
    "get_ticker_relationships": _get_ticker_relationships,
    "search_filing_relationships": _search_filing_relationships,
    "get_watchlist": _get_watchlist,
    "propose_watchlist_add": _propose_watchlist_add,
    "load_skill": _load_skill,
}

# ---- Anthropic tool schemas ---------------------------------------------
# name/description/input_schema per the Messages API tool-use format.

TOOLS = [
    {
        "name": "search_tickers",
        "description": "Resolve a company name or partial ticker to real ticker symbols, e.g. 'nvidia' -> NVDA. Use this first when the user names a company rather than a ticker.",
        "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    {
        "name": "get_company_info",
        "description": "Company/ETF profile and key metrics: sector, market cap, P/E, PEG, margins, ROE, FCF, debt/equity, dividend yield, beta, 52-week range. Start here for any single-ticker question.",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_quotes",
        "description": "Live price and day change for one or more tickers.",
        "input_schema": {"type": "object", "properties": {"tickers": {"type": "array", "items": {"type": "string"}}}, "required": ["tickers"]},
    },
    {
        "name": "get_stock_history",
        "description": "Historical OHLCV price bars for a ticker. Defaults to 3 months daily; use a shorter period unless the user asks for a longer trend.",
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "period": {"type": "string", "description": "e.g. 5d, 1mo, 3mo, 1y", "default": "3mo"},
                "interval": {"type": "string", "description": "e.g. 1d, 1wk", "default": "1d"},
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "get_quarterly_financials",
        "description": "Last four quarters of the income statement (revenue, net income, margins).",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_quarterly_balance_sheet",
        "description": "Last four quarters of the balance sheet (assets, liabilities, debt, cash).",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_quarterly_cash_flow",
        "description": "Last four quarters of cash flow (operating cash flow, capex, free cash flow).",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_quarterly_ratios",
        "description": "Derived valuation and efficiency ratios by quarter.",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_forecast",
        "description": "Analyst price targets and recommendation consensus for a ticker.",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_analyst_actions",
        "description": "Recent analyst upgrades/downgrades and price-target changes for a ticker.",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_ownership_details",
        "description": "Top institutional holders and recent insider transactions for a ticker.",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_peer_comparison",
        "description": "Key metrics for a ticker's closest competitors, side by side.",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_future_leader_score",
        "description": "This app's proprietary 0-10 score (growth efficiency, R&D intensity, scalability, PEG, ROIC) for a ticker.",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_rankings",
        "description": "Top-ranked tickers by Future Leader score in one market-cap category.",
        "input_schema": {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": ["Small Cap", "Mid Cap", "Large Cap"], "default": "Small Cap"},
                "limit": {"type": "integer", "default": 10},
            },
        },
    },
    {
        "name": "screen_stocks",
        "description": "Find stocks that meet criteria (growth, valuation, dividend, sector, size and so on) across the "
                       "S&P 1500. Use this when the user wants a list of stocks matching conditions, not data on a stock "
                       "they named. Figures are refreshed every 12 hours; percentages are in percent and market_cap in "
                       "billions of dollars. missing_data counts stocks left out because a figure a filter needs isn't "
                       "available. If the user asks for something no field covers, say so instead of substituting one.",
        "input_schema": {
            "type": "object",
            "properties": {**CRITERIA_PROPERTIES, "limit": {"type": "integer", "default": 10, "description": "At most 20"}},
        },
    },
    {
        "name": "get_company_news",
        "description": "Recent news headlines for a ticker.",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_brand_sentiment",
        "description": "Aggregated brand sentiment score and trending keywords for a ticker, from news and YouTube.",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_vanguard_trades",
        "description": "Vanguard's recent top buys/sells from its latest 13F filing.",
        "input_schema": {"type": "object", "properties": {"limit": {"type": "integer", "default": 10}}},
    },
    {
        "name": "get_munro_trades",
        "description": "Munro Partners' recent top buys/sells from its latest 13F filing.",
        "input_schema": {"type": "object", "properties": {"limit": {"type": "integer", "default": 10}}},
    },
    {
        "name": "get_congress_trades",
        "description": "Recent stock trades disclosed by US Congress members (House and Senate).",
        "input_schema": {"type": "object", "properties": {"limit": {"type": "integer", "default": 20}}},
    },
    {
        "name": "get_macro_indicators",
        "description": "Major indices, rates, currencies, commodities, and economic indicators.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_sector_performance",
        "description": "Performance of the 11 GICS sectors via their SPDR ETFs.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "run_dcf_simulation",
        "description": "Runs a Monte Carlo DCF valuation for a ticker (slow — several seconds; use it deliberately, not for every ticker in a broad screen). Returns expected intrinsic value, a buy-zone price, win probability, and drawdown risk.",
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "wacc": {"type": "number", "default": 0.09},
                "bear_case": {"type": "boolean", "default": False},
            },
            "required": ["ticker"],
        },
    },
    {
        "name": "get_filings",
        "description": "Recent SEC filings (10-K, 10-Q, 20-F, 6-K) for a ticker, with URLs.",
        "input_schema": {"type": "object", "properties": {"ticker": {"type": "string"}}, "required": ["ticker"]},
    },
    {
        "name": "get_filing_text",
        "description": "Fetches the text of one SEC filing by URL (from get_filings). Truncated to ~15,000 characters.",
        "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
    },
    {
        "name": "search_filings",
        "description": (
            "Semantic search across a ticker's SEC filings for a topic or question, e.g. 'margin pressure "
            "guidance' or 'risk factors about competition'. Use this instead of get_filing_text when you need "
            "to find something across filings rather than read one you already have a URL for. If nothing has "
            "been searched for this ticker yet, its latest 10-K and 10-Q are fetched and indexed automatically "
            "on first use, which takes longer than other tools."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "query": {"type": "string"},
                "limit": {"type": "integer", "default": 5},
            },
            "required": ["ticker", "query"],
        },
    },
    {
        "name": "find_smart_money_convergence",
        "description": (
            "Market-wide scan (not scoped to one ticker) that cross-references three independent signals - "
            "Congress trades, Vanguard's latest 13F moves, and Munro Partners' latest 13F moves - for tickers "
            "where at least 2 of the 3 agree on the same direction (buy or sell). Each result also includes the "
            "ticker's Future Leader score and its sector's current performance, so you can see whether the "
            "convergence is happening in a hot or cold sector. Slow (10+ seconds) - use it deliberately when "
            "asked something like 'where does smart money agree' or 'any convergence on my watchlist names', "
            "not for every question."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "default": 10, "description": "Max number of converged tickers to return"},
            },
        },
    },
    {
        "name": "get_investment_verdict",
        "description": (
            "One-call bundle of everything needed to judge whether a ticker looks like a Buy, Hold, or Sell: "
            "key fundamentals and valuation ratios, a 4-quarter revenue/earnings trend, analyst price-target "
            "consensus and recent upgrades/downgrades, this app's Future Leader score, whether this specific "
            "ticker shows up in recent Congress/Vanguard/Munro activity, and brand sentiment. Use this - not a "
            "string of separate calls - whenever asked for an overall verdict, recommendation, or 'should I buy "
            "this' on one ticker. Deliberately excludes the DCF simulation (that's much slower); call "
            "run_dcf_simulation separately if a deeper intrinsic-value estimate is specifically wanted too."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"ticker": {"type": "string"}},
            "required": ["ticker"],
        },
    },
    {
        "name": "get_ticker_relationships",
        "description": (
            "Fast, single-ticker lookup from a daily-synced relationship graph: the ticker's sector, which "
            "Congress members traded it (buy/sell direction and transaction date), and which tracked "
            "institutions (Vanguard, Munro Partners) moved it in their latest 13F. Use this for 'who has been "
            "trading X' questions about one ticker. Unlike find_smart_money_convergence (a slow, market-wide "
            "scan for tickers where several sources agree), this only looks at the one ticker you name and "
            "returns quickly. Data is as of the last daily sync, not live."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"ticker": {"type": "string"}},
            "required": ["ticker"],
        },
    },
    {
        "name": "search_filing_relationships",
        "description": (
            "Finds what SEC filings say about how companies are connected: who supplies or manufactures for a "
            "company, its customers, named competitors, partners and license deals, and the risks and dependencies "
            "it discloses. Returns the filing passages to cite, each tagged with the relationships it supports. "
            "Prefer this over search_filings for questions about links between companies or supply-chain and "
            "customer dependence; use search_filings for anything else in a filing, or if this finds nothing. "
            "Also works from the other side: pass a supplier to see which filings name it. Only some companies' "
            "filings have been read so far, and each passage gives only that filer's side. If a "
            "passage doesn't name a party ('one direct customer'), tell the user the filing doesn't name it and "
            "don't guess. Not for trading activity; that's get_ticker_relationships."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "company": {"type": "string", "description": "Ticker (NVDA), or a name for a company with no US ticker (Samsung)"},
                "query": {"type": "string", "description": "What to find, in words a filing would use"},
                "relationship_types": {
                    "type": "array",
                    "items": {"type": "string", "enum": list(RELATIONSHIP_TYPES)},
                    "description": "Limit to these types. Omit unless the question is clearly about only some of them.",
                },
                "include_indirect": {
                    "type": "boolean",
                    "default": False,
                    "description": "Also follow one more link, e.g. the other companies linked to this company's customer.",
                },
                "limit": {"type": "integer", "default": 6, "description": "Max passages, up to 10"},
            },
            "required": ["company", "query"],
        },
    },
    {
        "name": "get_watchlist",
        "description": "The user's current watchlist (tickers and names).",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "propose_watchlist_add",
        "description": (
            "Propose adding a ticker to the user's watchlist. This does NOT add it — it only shows the user a "
            "confirmation card. Use this instead of claiming you've added something. Only propose a ticker you've "
            "actually looked into in this conversation."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string"},
                "reason": {"type": "string", "description": "One sentence on why this ticker is worth adding."},
            },
            "required": ["ticker", "reason"],
        },
    },
    {
        "name": "load_skill",
        "description": (
            "Loads the full step-by-step guidance for one of this app's skills (see the Skills list in your "
            "system prompt for what each one covers). Call this before you start researching once you've decided "
            "a skill matches the question — it returns a short playbook, not ticker data, so it doesn't replace "
            "any of your data tools, just guides how to use them."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"skill_id": {"type": "string", "enum": skills.SKILL_IDS}},
            "required": ["skill_id"],
        },
    },
]


def dispatch(name: str, arguments: dict):
    fn = TOOL_DISPATCH.get(name)
    try:
        if fn:
            result = fn(**arguments)
        else:
            # Not one of this file's static tools - try the MCP server,
            # which is where any dynamically-discovered tool actually lives
            # (see agent/mcp_client.py; loop.py appends discover_tools()'s
            # result to the model's tool list before every turn). Wrapped in
            # a dict so every tool_result has the same JSON-object shape,
            # regardless of whether it came from here or from an MCP call.
            result = {"result": mcp_client.call_tool(name, arguments)}
    except TypeError as e:
        return json.dumps({"error": f"Bad arguments for {name}: {e}"})
    except Exception as e:
        # A tool failure shouldn't crash the chat turn (the model just sees
        # the error and explains it to the user), but the full traceback is
        # worth having server-side - tool_result content only ever carries
        # str(e), which is too thin to diagnose anything environment-specific.
        # One print() to stdout, not two calls split across stdout/stderr
        # (print() + traceback.print_exc()) - that split has previously lost
        # the actual traceback in Vercel's log capture, which only reliably
        # kept one side.
        print(f"[agent tool error] {name}({arguments}): {type(e).__name__}: {e}\n{traceback.format_exc()}", flush=True)
        return json.dumps({"error": f"{name} failed: {e}"})
    # Anthropic tool_result content must be a string. Slicing raw JSON text
    # can cut mid-structure, handing the model malformed data with no signal
    # it's incomplete - wrap it instead of silently truncating.
    serialized = json.dumps(result, default=str)
    if len(serialized) > 8000:
        return json.dumps({
            "truncated": True,
            "note": f"{name}'s result was too large ({len(serialized)} chars) and has been cut short. "
                    "Treat partial_json as incomplete - ask a narrower question, a shorter period, or a smaller limit instead.",
            "partial_json": serialized[:7500],
        })
    return serialized
