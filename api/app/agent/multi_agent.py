"""
Multi-agent stock research - a sibling flow to loop.py's run_agent_turn,
not a tool inside it. Deliberately NOT modeled as one more entry in
TOOL_DISPATCH: dispatch() is a simple synchronous call-and-return that 29+
tools rely on, and this needs to stream nested progress (one tool trace per
subagent, running concurrently) during a single "call" - forcing that
through dispatch()'s contract would complicate every other tool's calling
convention to serve this one unusual case. Triggered by a dedicated UI
action (see POST /api/agent/multi_analysis), not picked by the main agent
mid-conversation.

Four fixed personas, each a focused mini tool-loop over a filtered slice of
the normal tool registry, run concurrently in threads (this app is sync
throughout - yfinance, the Anthropic SDK's sync client, MCP's anyio.run()
bridge - so threads, not asyncio, matches everything else here). A
coordinator call synthesizes all four reports into the final answer.
"""
import os
import queue
import threading

from app.agent.tools import TOOLS, dispatch
from app.agent import mcp_client
from app.agent.groundedness_judge import judge_groundedness
from app.services.finance import FinanceService
from app.services.portfolio_service import PortfolioService

finance_service = FinanceService()
portfolio_service = PortfolioService()

# Trades below this dollar amount execute immediately, no confirmation card -
# above it, the existing gated trade_proposal flow applies. The agent always
# buys a fixed PLACEHOLDER_BUY_SHARES and always sells a full held position
# (never partial - see portfolio.py's "at most one open position per ticker"),
# so this threshold is really a gate on the ticker's price (buys) or position
# size (sells), not on quantity.
AUTO_EXECUTE_THRESHOLD = 1000
PLACEHOLDER_BUY_SHARES = 10  # keep in sync with agent-chat.tsx's constant of the same name

MODEL = "claude-sonnet-5-5"
MAX_TOOL_TURNS = 6  # lower than the main loop's 8 - each subagent's job is narrower
# 1024 turned out too low: a live test showed the fundamentals persona batching 6 tool
# calls into one turn, then its next turn hit stop_reason="max_tokens" with ALL 1024
# tokens consumed by invisible thinking tokens and zero visible text - an empty report
# despite the research having gone fine. 2048 matches the main loop's budget; the
# fallback below is still the real safety net regardless of the number chosen here.
MAX_TOKENS = 2048

_ALL_TOOL_NAMES = {t["name"] for t in TOOLS}


def _tools_for(names: list[str]) -> list[dict]:
    wanted = set(names)
    missing = wanted - _ALL_TOOL_NAMES
    if missing:
        raise ValueError(f"Unknown tool name(s) in persona definition: {missing}")
    return [t for t in TOOLS if t["name"] in wanted]


PERSONAS = [
    {
        "id": "fundamentals",
        "label": "Fundamentals & Valuation",
        "tool_names": [
            "get_company_info", "get_quarterly_financials", "get_quarterly_ratios",
            "get_forecast", "get_analyst_actions", "get_peer_comparison",
            "get_future_leader_score", "run_dcf_simulation",
        ],
        "system_prompt": (
            "You are a fundamentals and valuation specialist researching one ticker for a stock "
            "research dashboard. Use your tools to assess the company's financial health, growth, "
            "profitability, and whether its current valuation looks rich or cheap relative to its "
            "own history and fundamentals. Write a focused analysis (3-5 short paragraphs) covering "
            "what you found and your read on valuation specifically from a fundamentals angle. This "
            "is one of four independent analyst reports that a coordinator will synthesize - stay "
            "in your lane; don't try to cover sentiment, institutional activity, or filings. "
            "Informational only, not investment advice."
        ),
    },
    {
        "id": "smart_money",
        "label": "Smart-Money & Institutional",
        "tool_names": [
            "get_congress_trades", "get_vanguard_trades", "get_munro_trades",
            "find_smart_money_convergence", "get_ownership_details",
        ],
        "system_prompt": (
            "You are a smart-money and institutional-activity specialist researching one ticker. "
            "Use your tools to check whether Congress, Vanguard, or Munro Partners have recently "
            "traded this name, and whether institutional/insider ownership patterns say anything "
            "notable. Write a focused analysis (3-5 short paragraphs) on what independent sources "
            "of informed money are doing with this stock, if anything. If you find nothing notable, "
            "say so plainly rather than stretching for a signal. This is one of four independent "
            "analyst reports that a coordinator will synthesize - stay in your lane; don't try to "
            "cover fundamentals, sentiment, or filings. Informational only, not investment advice."
        ),
    },
    {
        "id": "sentiment",
        "label": "Sentiment & News",
        "tool_names": ["get_company_news", "get_brand_sentiment"],
        "include_mcp_tools": True,  # the only persona with a real use for general web search
        "system_prompt": (
            "You are a sentiment and news specialist researching one ticker. Use your tools - "
            "including web search if you have it - to assess recent news, brand sentiment, and "
            "anything currently driving the narrative around this company. Write a focused analysis "
            "(3-5 short paragraphs) on the current sentiment picture and any recent news that matters. "
            "This is one of four independent analyst reports that a coordinator will synthesize - "
            "stay in your lane; don't try to cover fundamentals, institutional activity, or filings. "
            "Informational only, not investment advice."
        ),
    },
    {
        "id": "filings",
        "label": "Filings & Risk",
        "tool_names": ["get_filings", "get_filing_text", "search_filings", "search_filing_relationships"],
        "system_prompt": (
            "You are a filings and risk specialist researching one ticker. Use your tools to review "
            "this company's recent SEC filings for risk factors, notable disclosures, or anything a "
            "careful reader of the filings would flag. search_filings is semantic search across what's "
            "already indexed - it ingests the most recent filings automatically on first use if nothing "
            "is indexed yet, which is slower than your other tools, so expect it. "
            "search_filing_relationships finds the suppliers, customers, competitors, partners and "
            "dependencies the filings name; not every company is covered, so move on if it finds nothing. "
            "Write a focused analysis (3-5 short paragraphs) on what the filings reveal. This is one of four independent "
            "analyst reports that a coordinator will synthesize - stay in your lane; don't try to cover "
            "fundamentals, institutional activity, or sentiment. Informational only, not investment advice."
        ),
    },
]

COORDINATOR_SYSTEM_PROMPT = """You are the coordinator for a team of four specialist stock analysts \
(fundamentals, smart-money/institutional, sentiment/news, filings/risk) who have each independently \
researched the same ticker and written their own report. Your job is to synthesize their four reports \
into one cohesive answer for the user - not just concatenate them. Note where the angles agree or \
reinforce each other, and flag it plainly if they point in different directions. Keep it readable: use \
the four angles as structure, but write it as one coherent piece, not four pasted-together sections. \
This is informational analysis, not investment advice, and you have no ability to place trades.

If the user's current position in this ticker is given to you below, end your synthesis with an \
explicit recommendation and call propose_trade to surface it: if they hold a position, frame it as \
hold-vs-sell against their actual cost basis and gain/loss; if they don't hold one, frame it as an \
initial buy-or-pass decision. Call propose_trade only when your synthesis actually supports a buy or \
sell - if the right call is to hold or do nothing, say so in your text and don't call the tool. \
propose_trade only shows the user a confirmation card; it never trades anything itself.

If a chart image is attached, read it directly - the shape, any visible indicators, the overall \
trend - and factor what you see into the synthesis: does it support, complicate, or contradict what \
the four research angles found? None of the four subagents see this image; you're the only one who \
does, so don't assume their reports already account for it."""

PROPOSE_TRADE_TOOL = {
    "name": "propose_trade",
    "description": (
        "Propose a buy or sell for a ticker, based on the synthesized research. This does NOT execute "
        "anything - it only shows the user a confirmation card, exactly like propose_watchlist_add does "
        "for the watchlist. Use this instead of claiming you've bought or sold something. Only call it "
        "when the synthesis actually supports a buy or sell."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "ticker": {"type": "string"},
            "action": {"type": "string", "enum": ["buy", "sell"]},
            "reason": {"type": "string", "description": "One or two sentences on why, grounded in the synthesis."},
        },
        "required": ["ticker", "action", "reason"],
    },
}


def _get_open_position(ticker: str) -> dict | None:
    try:
        return portfolio_service.get_open_position(ticker)
    except Exception as e:
        print(f"[multi_agent] portfolio lookup failed for {ticker}: {type(e).__name__}: {e}", flush=True)
        return None


def _get_client():
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        return None, "The analyst agent isn't configured (missing ANTHROPIC_API_KEY on the server)."
    try:
        import anthropic
    except ImportError:
        return None, "The analyst agent's dependency (anthropic) isn't installed."
    return anthropic.Anthropic(api_key=api_key), None


def _run_subagent(ticker: str, persona: dict, event_queue: "queue.Queue"):
    """
    Runs one persona's bounded tool-loop, pushing its events onto the shared
    queue as they happen (not returning them - this runs in its own thread,
    concurrently with the other personas). Always pushes exactly one
    agent_done as its last event, even on error, so the merging generator's
    completion count stays correct no matter what happens in here.
    """
    agent_id = persona["id"]
    try:
        client, error = _get_client()
        if error:
            event_queue.put({"type": "agent_done", "agent_id": agent_id, "full_report": f"(unavailable: {error})"})
            return

        tools = _tools_for(persona["tool_names"])
        if persona.get("include_mcp_tools"):
            tools = tools + mcp_client.discover_tools()
        conversation = [{"role": "user", "content": f"Research {ticker} from your assigned angle."}]
        report_text = ""

        needs_fallback = True  # cleared below the moment we get a real final answer
        for _turn in range(MAX_TOOL_TURNS):
            # A turn boundary, not a mid-sentence continuation - without this,
            # one turn's trailing fragment (e.g. "Let me check the filings.")
            # runs directly into the next turn's opening line with no space.
            if report_text and not report_text.endswith("\n"):
                report_text += "\n\n"
            with client.messages.stream(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=persona["system_prompt"],
                tools=tools,
                messages=conversation,
            ) as stream:
                for event in stream:
                    if event.type == "text":
                        report_text += event.text
                final_message = stream.get_final_message()

            conversation.append({"role": "assistant", "content": final_message.content})

            if final_message.stop_reason != "tool_use":
                # A real finish - but only a *good* one if it actually produced
                # visible text. A live test hit stop_reason="max_tokens" with
                # zero text (the whole budget spent on invisible thinking
                # tokens after a turn that batched 6 tool calls at once) -
                # that's not a finish worth trusting, so it still falls
                # through to the fallback below rather than shipping an
                # empty report.
                if report_text.strip():
                    needs_fallback = False
                break

            tool_results = []
            for block in final_message.content:
                if block.type != "tool_use":
                    continue
                event_queue.put({"type": "agent_tool_start", "agent_id": agent_id, "tool": block.name, "args": block.input})
                result_text = dispatch(block.name, block.input or {})
                event_queue.put({"type": "agent_tool_end", "agent_id": agent_id, "tool": block.name})
                tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": result_text})
            conversation.append({"role": "user", "content": tool_results})

        if needs_fallback:
            # Either MAX_TOOL_TURNS ran out mid-research, or a turn ended
            # without producing visible text (see the max_tokens/thinking-
            # tokens case above). Either way, force one more, tool-free call
            # asking it to write up whatever it already gathered, rather than
            # let the report come back empty.
            conversation.append({
                "role": "user",
                "content": "Write up your findings now from what you've already gathered above - "
                            "don't call any more tools.",
            })
            if report_text and not report_text.endswith("\n"):
                report_text += "\n\n"
            with client.messages.stream(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=persona["system_prompt"],
                messages=conversation,
            ) as stream:
                for event in stream:
                    if event.type == "text":
                        report_text += event.text
                stream.get_final_message()

        event_queue.put({
            "type": "agent_done",
            "agent_id": agent_id,
            "full_report": report_text or "(no findings)",
        })
    except Exception as e:
        event_queue.put({"type": "agent_done", "agent_id": agent_id, "full_report": f"(error: {e})"})


def run_multi_agent_analysis(ticker: str, image_b64: str | None = None, image_media_type: str = "image/png"):
    """
    Yields events for POST /api/agent/multi_analysis's SSE stream:
      {"type": "agent_start", "agent_id": ..., "label": ...}
      {"type": "agent_tool_start", "agent_id": ..., "tool": ..., "args": {...}}
      {"type": "agent_tool_end", "agent_id": ..., "tool": ...}
      {"type": "agent_done", "agent_id": ..., "full_report": "..."}
      {"type": "text", "text": "..."}          (coordinator narration + final synthesis)
      {"type": "trade_proposal", "ticker": ..., "action": "buy"|"sell", "reason": "..."}
      {"type": "trade_executed", "ticker": ..., "action": "buy"|"sell", "shares": ..., "price": ..., "reason": "..."}
      {"type": "error", "message": "..."}
      {"type": "done"}

    trade_proposal is gated the same way watchlist_proposal already is: it
    only signals a proposal, surfaced as a confirm/dismiss card - nothing is
    written to the portfolio until the user confirms, via the existing
    POST /api/portfolio and POST /api/portfolio/{ticker}/sell endpoints.

    trade_executed is different: it's already happened by the time this event
    is yielded. Trades under AUTO_EXECUTE_THRESHOLD skip the confirmation
    step entirely - the dollar amount is small enough that asking adds
    friction without meaningfully protecting the user, so dispatch() for
    propose_trade's result calls the portfolio endpoints directly instead of
    waiting for a confirm click.

    image_b64, if given, is an optional chart screenshot the user attached
    (same base64-PNG shape the chat loop's pasted-image support uses). It
    goes to the coordinator's synthesis call only, not to any of the four
    subagents: each subagent is its own concurrent Claude call with its own
    narrow tool slice, and three of the four personas (smart-money,
    sentiment, filings) have no real use for a chart image, so handing it to
    all four would be redundant vision cost for no benefit. The coordinator
    is the one place a single attached image naturally fits - it already
    combines all four reports into one synthesis, so the image becomes one
    more thing it weighs alongside them, not a fifth parallel research angle.
    """
    client, error = _get_client()
    if error:
        yield {"type": "error", "message": error}
        return

    yield {"type": "text", "text": f"Dispatching {len(PERSONAS)} research agents for {ticker.upper()}...\n\n"}

    event_queue: "queue.Queue" = queue.Queue()
    threads = []
    for persona in PERSONAS:
        yield {"type": "agent_start", "agent_id": persona["id"], "label": persona["label"]}
        t = threading.Thread(target=_run_subagent, args=(ticker, persona, event_queue), daemon=True)
        t.start()
        threads.append(t)

    reports = {}
    done_count = 0
    while done_count < len(PERSONAS):
        event = event_queue.get()
        if event["type"] == "agent_done":
            reports[event["agent_id"]] = event["full_report"]
            done_count += 1
        yield event

    for t in threads:
        t.join()

    yield {"type": "text", "text": "\n\nSynthesizing findings across all four angles...\n\n---\n\n"}

    report_block = "\n\n".join(
        f"## {p['label']}\n{reports.get(p['id'], '(no report)')}" for p in PERSONAS
    )
    position = _get_open_position(ticker)
    position_block = (
        f"\n\nThe user currently holds {position['shares']} shares of {ticker.upper()} at a cost basis "
        f"of ${position['cost_basis']:.2f}/share."
        if position else
        f"\n\nThe user does not currently hold {ticker.upper()}."
    )
    synthesis_text = f"Ticker: {ticker.upper()}\n\n{report_block}{position_block}"
    coordinator_content = synthesis_text
    if image_b64:
        coordinator_content = [
            {"type": "text", "text": synthesis_text},
            {"type": "image", "source": {"type": "base64", "media_type": image_media_type, "data": image_b64}},
        ]

    coordinator_text_parts: list[str] = []
    try:
        with client.messages.stream(
            model=MODEL,
            max_tokens=MAX_TOKENS * 2,
            system=COORDINATOR_SYSTEM_PROMPT,
            tools=[PROPOSE_TRADE_TOOL],
            messages=[{"role": "user", "content": coordinator_content}],
        ) as stream:
            for event in stream:
                if event.type == "text":
                    coordinator_text_parts.append(event.text)
                    yield {"type": "text", "text": event.text}
            final_message = stream.get_final_message()
    except Exception as e:
        yield {"type": "error", "message": f"Coordinator synthesis failed: {e}"}
        return

    # propose_trade is terminal - unlike a normal tool call, nothing needs to
    # be fed back for the conversation to continue, so this just reads the
    # tool_use block straight off the final message rather than looping
    # through dispatch(). Mirrors how loop.py surfaces propose_watchlist_add.
    for block in final_message.content:
        if block.type == "tool_use" and block.name == "propose_trade":
            args = block.input or {}
            trade_ticker = (args.get("ticker") or ticker).upper()
            action = args.get("action")
            reason = args.get("reason", "")

            quotes = finance_service.get_quotes([trade_ticker])
            price = quotes[0]["price"] if quotes else None

            shares = None
            if action == "buy":
                shares = PLACEHOLDER_BUY_SHARES
            elif action == "sell":
                held = _get_open_position(trade_ticker)
                shares = held["shares"] if held else None

            dollar_amount = (shares * price) if (shares and price) else None

            if dollar_amount is not None and dollar_amount < AUTO_EXECUTE_THRESHOLD:
                try:
                    if action == "buy":
                        portfolio_service.add_position(trade_ticker, shares, price)
                    else:
                        portfolio_service.sell_position(trade_ticker)
                    yield {
                        "type": "trade_executed",
                        "ticker": trade_ticker,
                        "action": action,
                        "shares": shares,
                        "price": price,
                        "reason": reason,
                    }
                    continue
                except ValueError as e:
                    # A legitimate business-rule failure (e.g. an open position
                    # already exists for a "buy") - fall through to asking a
                    # human rather than silently dropping the proposal.
                    print(f"[multi_agent] auto-execute failed for {trade_ticker}: {e}", flush=True)

            yield {"type": "trade_proposal", "ticker": trade_ticker, "action": action, "reason": reason}

    # Checked against the four subagent reports (report_block, already built
    # above for the coordinator's own prompt) plus the position context -
    # same groundedness_judge.py used by loop.py's run_agent_turn, a second
    # independent (and cheaper) model verifying the coordinator didn't
    # synthesize a claim none of its four sources actually support.
    verdict = judge_groundedness("".join(coordinator_text_parts), report_block + position_block)
    if verdict:
        yield {"type": "groundedness", **verdict}

    yield {"type": "done"}
