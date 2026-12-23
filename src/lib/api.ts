const API_BASE_URL = process.env.NODE_ENV === "production" 
    ? "/api" 
    : "http://127.0.0.1:8000/api";

// Short-lived token from /session-token that the FastAPI backend requires on every request.
// The promise is cached so parallel requests share one token fetch.
let tokenPromise: Promise<{ token: string; expiresAt: number }> | null = null;

async function getApiToken(forceRefresh = false): Promise<string> {
    const now = Math.floor(Date.now() / 1000);
    if (forceRefresh || !tokenPromise) {
        tokenPromise = null;
    } else {
        const cached = await tokenPromise.catch(() => null);
        if (!cached || cached.expiresAt - 60 <= now) tokenPromise = null;
    }

    if (!tokenPromise) {
        tokenPromise = fetch("/session-token", { cache: "no-store" }).then(async (res) => {
            if (res.status === 401 && typeof window !== "undefined") {
                window.location.href = "/login";
            }
            if (!res.ok) throw new Error("Not authenticated");
            return res.json();
        });
        tokenPromise.catch(() => { tokenPromise = null; });
    }

    return (await tokenPromise).token;
}

// fetch() against the FastAPI backend with the session token attached; retries once on 401.
async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
    const send = async (forceRefresh: boolean) => {
        const headers = new Headers(init.headers);
        headers.set("Authorization", `Bearer ${await getApiToken(forceRefresh)}`);
        return fetch(`${API_BASE_URL}${path}`, { ...init, headers });
    };

    const res = await send(false);
    return res.status === 401 ? send(true) : res;
}

export async function fetchCompanyInfo(ticker: string) {
    const res = await apiFetch(`/finance/info/${ticker}`);
    if (!res.ok) throw new Error("Failed to fetch company info");
    return res.json();
}

export async function fetchPeerComparison(ticker: string) {
    const res = await apiFetch(`/finance/peers/${ticker}`);
    if (!res.ok) throw new Error("Failed to fetch peer data");
     // Returns list of metrics for peers
    return res.json();
}

export async function fetchMarketMap(type: "sector" | "factor" = "sector") {
    const res = await apiFetch(`/finance/market-map?map_type=${type}`);
    if (!res.ok) throw new Error("Failed to fetch market map");
    return res.json();
}

export async function fetchHistoricalMetrics(ticker: string) {
    const res = await apiFetch(`/finance/historical-metrics/${ticker}`);
    if (!res.ok) throw new Error("Failed to fetch historical metrics");
    return res.json();
}

export async function fetchStockHistory(ticker: string, period: string = "1y", interval: string = "1d") {
    const res = await apiFetch(`/finance/history/${ticker}?period=${period}&interval=${interval}`);
    if (!res.ok) throw new Error("Failed to fetch stock history");
    return res.json();
}

export async function fetchSECFilings(ticker: string) {
    const res = await apiFetch(`/sec/filings/${ticker}`);
    if (!res.ok) throw new Error("Failed to fetch filings");
    return res.json();
}

export async function analyzeFiling(ticker: string, url: string) {
    const res = await apiFetch(`/ai/analyze_filing`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker, url }),
    });
    if (!res.ok) throw new Error("Failed to analyze filing");
    return res.json();
}

export interface FilingRef {
    accessionNumber: string;
    form: string;
    filingDate: string;
    link: string;
}

async function postFiling(path: string, ticker: string, filing: FilingRef, failure: string) {
    const { accessionNumber, form, filingDate, link } = filing;
    const res = await apiFetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker, accessionNumber, form, filingDate, link }),
    });
    if (!res.ok) {
        const detail = (await res.json().catch(() => null))?.detail;
        throw new Error(typeof detail === "string" ? detail : failure);
    }
    return res.json();
}

// Indexes one filing into Pinecone for the chat agent's search_filings tool
// (semantic search across filings). See docs/ARCHITECTURE.md "RAG over SEC filings".
export async function ingestFiling(ticker: string, filing: FilingRef) {
    return postFiling(`/agent/ingest_filing`, ticker, filing, "Failed to upload the filing");
}

// Reads one filing's company relationships into the Neo4j graph, for the chat
// agent's search_filing_relationships tool. Can take a minute for a long 10-K;
// does nothing if the filing is already there.
export async function linkFiling(ticker: string, filing: FilingRef): Promise<{ status: "linked" | "already_linked"; relationships: number }> {
    return postFiling(`/agent/link_filing`, ticker, filing, "Failed to add the filing's relationships");
}

// Filings the chat can already search but whose relationships aren't in the
// graph yet. `company` is a ticker or a name, as the agent passed it to its tool.
export async function fetchUnlinkedFilings(company: string): Promise<{ ticker: string | null; filings: FilingRef[] }> {
    const res = await apiFetch(`/agent/unlinked_filings?company=${encodeURIComponent(company)}`);
    if (!res.ok) throw new Error("Failed to check for unlinked filings");
    return res.json();
}

// indexed: searchable in Pinecone. linked: relationships are in the graph, or
// null when the graph is unavailable.
export interface FilingStatus {
    indexed: boolean;
    linked: boolean | null;
}

// Checks which filings (by accessionNumber) are already done, in one call - so
// the upload button offers only what is missing.
export async function fetchFilingStatus(ticker: string, accessionNumbers: string[]): Promise<Record<string, FilingStatus>> {
    if (accessionNumbers.length === 0) return {};
    const res = await apiFetch(`/agent/filing_status?ticker=${ticker}&accessionNumbers=${accessionNumbers.join(",")}`);
    if (!res.ok) return {};
    return res.json();
}

export async function searchTickers(query: string) {
    const res = await apiFetch(`/sec/search?query=${encodeURIComponent(query)}`);
    if (!res.ok) throw new Error("Failed to search tickers");
    return res.json();
}

export async function fetchQuotes(symbols: string[]) {
    const symbolsStr = symbols.join(",");
    const res = await apiFetch(`/finance/quotes?symbols=${symbolsStr}`);
    if (!res.ok) throw new Error("Failed to fetch quotes");
    return res.json();
}

export async function fetchCompanyNews(ticker: string) {
    const res = await apiFetch(`/finance/news/${ticker}`);
    if (!res.ok) throw new Error("Failed to fetch news");
    return res.json();
}

export async function fetchFinancials(ticker: string) {
    const res = await apiFetch(`/finance/financials/${ticker}`);
    if (!res.ok) throw new Error("Failed to fetch financials");
    return res.json();
}

export async function fetchBalanceSheet(ticker: string) {
    const res = await apiFetch(`/finance/financials/balance-sheet/${ticker}`);
    if (!res.ok) throw new Error("Failed to fetch balance sheet");
    return res.json();
}

export async function fetchCashFlow(ticker: string) {
    const res = await apiFetch(`/finance/financials/cash-flow/${ticker}`);
    if (!res.ok) throw new Error("Failed to fetch cash flow");
    return res.json();
}

export async function fetchRatios(ticker: string) {
    const res = await apiFetch(`/finance/financials/ratios/${ticker}`);
    if (!res.ok) throw new Error("Failed to fetch ratios");
    return res.json();
}

export async function analyzeNews(ticker: string, news: any[]) {
    const res = await apiFetch(`/ai/analyze_news`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker, news }),
    });
    if (!res.ok) throw new Error("Failed to analyze news");
    return res.json();
}

export async function analyzeChart(ticker: string, period: string, interval: string, chartImage?: string) {
    const res = await apiFetch(`/ai/analyze_chart`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker, period, interval, chart_image: chartImage }),
    });
    if (!res.ok) throw new Error("Failed to analyze chart");
    const data = await res.json();
    return data.analysis as string;
}

export async function fetchForecast(ticker: string) {
    const res = await apiFetch(`/finance/forecast/${ticker}`);
    if (!res.ok) throw new Error("Failed to fetch forecast");
    return res.json();
}

export async function fetchAnalystActions(ticker: string) {
    const res = await apiFetch(`/finance/forecast/actions/${ticker}`);
    if (!res.ok) throw new Error("Failed to fetch analyst actions");
    return res.json();
}

export async function fetchOwnership(ticker: string) {
    const res = await apiFetch(`/finance/ownership/${ticker}`);
    if (!res.ok) return null; // Return null on 404/500 to handle gracefully
    return res.json();
}

export async function fetchOwnershipDetails(ticker: string) {
    const res = await apiFetch(`/finance/ownership/details/${ticker}`);
    if (!res.ok) return { institutions: [], insiders: [] };
    return res.json();
}

export async function analyzeValuation(ticker: string) {
    const res = await apiFetch(`/ai/analyze_valuation`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker }),
    });
    if (!res.ok) throw new Error("Valuation analysis failed");
    return res.json();
}

export async function analyzeRisk(ticker: string) {
    const res = await apiFetch(`/ai/analyze_risk`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker }),
    });
    if (!res.ok) throw new Error("Risk analysis failed");
    return res.json();
}

export async function analyzeEtf(ticker: string) {
    const res = await apiFetch(`/ai/analyze_etf`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker }),
    });
    if (!res.ok) throw new Error("Failed to generate analysis");
    return res.json();
}

export async function fetchMacroData() {
    const res = await apiFetch(`/finance/macro`);
    if (!res.ok) throw new Error("Failed to fetch macro data");
    return res.json();
}

export async function fetchSectorPerformance() {
    const res = await apiFetch(`/finance/sectors`);
    if (!res.ok) throw new Error("Failed to fetch sector data");
    return res.json();
}

export async function analyzeMacroMarket(macro_data: any[], sector_data: any[]) {
    const res = await apiFetch(`/ai/analyze_macro_market`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ macro_data, sector_data }),
    });
    if (!res.ok) throw new Error("Macro analysis failed");
    return res.json();
}

export async function fetchFutureLeaderScore(ticker: string) {
    const res = await apiFetch(`/finance/score/${ticker}`);
    if (!res.ok) return null;
    return res.json();
}

export async function fetchRankings(category: string = "Small Cap", page: number = 1, limit: number = 10) {
    const res = await apiFetch(`/finance/rankings?category=${encodeURIComponent(category)}&page=${page}&limit=${limit}`);
    if (!res.ok) throw new Error("Failed to fetch rankings");
    return res.json();
}

// Screener. The fields match FIELDS in api/app/services/screener_service.py.
export type ScreenerField =
    | "score" | "price" | "market_cap" | "revenue_growth" | "profit_margin" | "pe" | "forward_pe" | "peg"
    | "dividend_yield" | "debt_to_equity" | "roic" | "roe" | "rnd_intensity" | "below_high";

export interface ScreenerCriteria {
    filters: { field: ScreenerField; op: "min" | "max"; value: number }[];
    sizes: string[];
    sectors: string[];
    industry: string;
    sort_by: ScreenerField;
    sort_order: "desc" | "asc";
}

export type ScreenerStock = {
    ticker: string;
    name: string;
    size: string;
    sector: string | null;
    industry: string | null;
} & Record<ScreenerField, number | null>;

export interface ScreenerResult {
    results: ScreenerStock[];
    total: number;
    missing_data: number;  // left out because a figure a filter needs isn't available
    universe: number;      // 0 until the Rankings job has saved a snapshot
    updated_at: string | null;
}

export async function parseScreenerSearch(query: string): Promise<ScreenerCriteria & { unsupported: string[] }> {
    const res = await apiFetch(`/screener/parse`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query }),
    });
    if (!res.ok) {
        const detail = (await res.json().catch(() => null))?.detail;
        throw new Error(typeof detail === "string" ? detail : "Could not read that search.");
    }
    return res.json();
}

export async function runScreener(criteria: ScreenerCriteria): Promise<ScreenerResult> {
    const res = await apiFetch(`/screener/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(criteria),
    });
    if (!res.ok) throw new Error("Failed to run the screener");
    return res.json();
}

export async function fetchGovtRankings() {
    const res = await apiFetch(`/finance/govt/rankings`);
    if (!res.ok) throw new Error("Failed to fetch govt rankings");
    return res.json();
}

// Sentiment
export async function fetchSentiment(ticker: string) {
  const res = await apiFetch(`/sentiment/${ticker}`);
  if (!res.ok) {
     if (res.status === 404) return null;
     throw new Error("Failed to fetch sentiment");
  }
  return res.json();
}

// Vanguard Tracker
export async function fetchVanguardTrades(limit: number = 100) {
    const res = await apiFetch(`/vanguard/trades?limit=${limit}`);
    if (!res.ok) {
        throw new Error("Failed to fetch vanguard trades");
    }
    return res.json();
}

// Munro Partners Tracker
export async function fetchMunroTrades(limit: number = 100) {
    const res = await apiFetch(`/munro/trades?limit=${limit}`);
    if (!res.ok) {
        throw new Error("Failed to fetch munro trades");
    }
    return res.json();
}

// Congress Tracker
export async function fetchCongressTrades(limit: number = 100) {
    const res = await apiFetch(`/congress/trades?limit=${limit}`);
    if (!res.ok) {
        throw new Error("Failed to fetch congress trades");
    }
    return res.json();
}

// US House Tracker
export async function fetchHouseTrades() {
    const res = await apiFetch(`/house/trades`);
    if (!res.ok) {
        throw new Error("Failed to fetch house trades");
    }
    return res.json();
}

// US Senate Tracker
export async function fetchSenateTrades() {
    const res = await apiFetch(`/senate/trades`);
    if (!res.ok) {
        throw new Error("Failed to fetch senate trades");
    }
    return res.json();
}

// Simulation
// Simulation
export async function runSimulation(ticker: string, wacc: number, growth_rate_mean: number | null, simulations: number = 10000, bear_case: boolean = false) {
    const res = await apiFetch(`/simulation/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ 
            ticker, 
            wacc, 
            growth_rate_mean, 
            simulations,
            bear_case
        }),
    });
    if (!res.ok) throw new Error("Simulation failed");
    return res.json();
}

// Watchlist
export async function getWatchlist() {
    const res = await apiFetch(`/watchlist`);
    if (!res.ok) throw new Error("Failed to fetch watchlist");
    return res.json();
}

export async function addToWatchlist(ticker: string) {
    const res = await apiFetch(`/watchlist`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker }),
    });
    if (!res.ok) throw new Error("Failed to add to watchlist");
    return res.json();
}

export async function removeFromWatchlist(ticker: string) {
    const res = await apiFetch(`/watchlist/${ticker}`, {
        method: "DELETE",
    });
    if (!res.ok) throw new Error("Failed to remove from watchlist");
    return res.json();
}

export interface WatchlistReportEntry {
    ticker: string;
    name: string;
    price: number | null;
    change: number | null;
    change_percent: number | null;
    summary: string;
}

export interface WatchlistReport {
    type: "daily_watchlist_report";
    generated_at: string;
    reports: WatchlistReportEntry[];
}

// Written by api/scripts/generate_watchlist_report.py (Anthropic Batch API,
// one summary per watchlist ticker, once a day) - null is a normal state
// (no run yet), not an error, so this returns null on a non-OK response
// rather than throwing, matching the optional-data convention elsewhere in
// this file.
export async function fetchWatchlistReport(): Promise<WatchlistReport | null> {
    const res = await apiFetch(`/watchlist/report`);
    if (!res.ok) return null;
    return res.json();
}

// Portfolio — a demo/fake portfolio, not a real brokerage link. Selling
// never deletes a position; it moves it into the closed section (see
// api/app/api/portfolio.py).
export interface PortfolioPosition {
    id: string;
    ticker: string;
    shares: number;
    cost_basis: number;
    purchase_date: string;
    status: "open" | "closed";
    sell_price: number | null;
    sell_date: string | null;
    current_price?: number | null;
    market_value?: number | null;
    gain_loss?: number | null;
    gain_loss_percent?: number | null;
    realized_gain_loss?: number;
    realized_gain_loss_percent?: number;
}

export async function getPortfolio(): Promise<{ open: PortfolioPosition[]; closed: PortfolioPosition[] }> {
    const res = await apiFetch(`/portfolio`);
    if (!res.ok) throw new Error("Failed to fetch portfolio");
    return res.json();
}

export async function addPortfolioPosition(ticker: string, shares: number, costBasis: number) {
    const res = await apiFetch(`/portfolio`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker, shares, cost_basis: costBasis }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail || "Failed to add position");
    return res.json();
}

export async function sellPortfolioPosition(ticker: string) {
    const res = await apiFetch(`/portfolio/${ticker}/sell`, { method: "POST" });
    if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail || "Failed to sell position");
    return res.json();
}

export async function deletePortfolioPosition(id: string) {
    const res = await apiFetch(`/portfolio/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error("Failed to remove position");
    return res.json();
}

// Analyst agent (Path A — interactive chat only; see docs/ARCHITECTURE.md)
//
// content is usually a plain string, same as always - but for a message
// that attaches a pasted image, it's a list of Anthropic content blocks
// instead (text + image). The Messages API accepts either shape per
// message natively, and loop.py already passes `content` straight through
// unchanged, so this needed no backend restructuring - just a looser type
// on both sides of the wire.
export type AgentContentBlock =
    | { type: "text"; text: string }
    | { type: "image"; source: { type: "base64"; media_type: string; data: string } };

export interface AgentChatMessage {
    role: "user" | "assistant";
    content: string | AgentContentBlock[];
}

// The graph view of get_ticker_relationships and search_filing_relationships,
// turned into a small node/edge shape loop.py's _relationships_to_graph_event()
// and _filing_relationships_to_graph_event() build for display only - the model still gets the tool's original JSON as its tool_result, unchanged.
// Not persisted across sessions (see agent.py's _accumulate(), same as
// watchlist_proposal/trade_proposal below): reopening a past session won't
// show the graph again, only a fresh turn that calls the tool will.
export interface RelationshipGraphNode {
    id: string;
    label: string;
    type: "company" | "sector" | "congress" | "institution" | "linked_company" | "risk";
    chamber?: string | null;
    party?: string | null;
}

export interface RelationshipGraphEdge {
    source: string;
    target: string;
    direction?: string | null;
    date?: string | null;
    label?: string;
}

export type AgentEvent =
    | { type: "text"; text: string }
    | { type: "tool_start"; tool: string; args: Record<string, unknown> }
    | { type: "tool_end"; tool: string }
    | { type: "watchlist_proposal"; ticker: string; reason: string }
    | { type: "relationship_graph"; ticker: string; nodes: RelationshipGraphNode[]; edges: RelationshipGraphEdge[] }
    // From search_filings and search_filing_relationships results - see loop.py's
    // _search_filings_to_citable_blocks(). source is a sec.gov filing URL.
    | { type: "citation"; cited_text: string; source: string | null; title: string | null }
    // Prompt caching in action, one per internal tool-call round - see
    // loop.py's run_agent_turn docstring. cache_read_input_tokens > 0 means
    // that many tokens (the system prompt + tool schemas) were reused from
    // cache instead of reprocessed.
    | { type: "usage"; input_tokens: number; cache_creation_input_tokens: number; cache_read_input_tokens: number; output_tokens: number }
    // Automatic, fires at most once, right at the start of a turn, only
    // when the incoming history is already long - see
    // api/app/agent/context_compaction.py and loop.py's
    // COMPACTION_THRESHOLD_MESSAGES. Everything older than the kept tail
    // got summarized into this turn's system prompt instead of resent
    // verbatim.
    | { type: "context_compacted"; messages_summarized: number }
    // Opt-in (see streamAgentChat's `reflect` param) - the SAME model
    // critiquing its own draft and, if it finds a real gap, rewriting it -
    // see api/app/agent/reflection.py. Sent before "groundedness"; if
    // needs_revision is true, revised_answer is what the judge then checks,
    // since that's the version the user actually ends up seeing.
    | {
          type: "reflection";
          needs_revision: boolean;
          critique: string;
          revised_answer?: string;
      }
    // A second, cheaper model (Haiku) checking the answer against the real
    // tool data it was based on - see api/app/agent/groundedness_judge.py.
    // Sent once per turn, after the answer finishes, only when at least one
    // tool was called (nothing to check a tool-free reply against).
    | {
          type: "groundedness";
          confidence_score: number;
          verdict: "grounded" | "partially_grounded" | "ungrounded";
          flagged_claims: { claim: string; issue: string }[];
          reasoning: string;
      }
    | { type: "error"; message: string }
    | { type: "done" }
    // Fires once, as the very first event, only when the turn was sent with
    // no session_id - see api/app/api/agent.py's chat(). Lets the frontend
    // learn the newly created session's id without a second round trip.
    | { type: "session_created"; session_id: string };

// Multi-agent stock research (see api/app/agent/multi_agent.py) — a
// dedicated action, not part of the regular chat turn, so it has its own
// event vocabulary layered on top of the shared text/error/done events.
export type MultiAgentEvent =
    | AgentEvent
    | { type: "agent_start"; agent_id: string; label: string }
    | { type: "agent_tool_start"; agent_id: string; tool: string; args: Record<string, unknown> }
    | { type: "agent_tool_end"; agent_id: string; tool: string }
    | { type: "agent_done"; agent_id: string; full_report: string }
    | { type: "trade_proposal"; ticker: string; action: "buy" | "sell"; reason: string }
    | { type: "trade_executed"; ticker: string; action: "buy" | "sell"; shares: number; price: number; reason: string };

// Chat session persistence (see api/app/services/chat_session_service.py) —
// one growing Mongo document per session, main chat only (not
// multi_analysis). getPortfolio()'s typed, non-streaming apiFetch pattern.
export interface ChatSessionSummary {
    id: string;
    title: string;
    created_at: string;
    updated_at: string;
}

export interface StoredChatMessage {
    role: "user" | "assistant";
    content: string | AgentContentBlock[];
    tool_calls?: { tool: string; args: Record<string, unknown>; status: "running" | "done" }[];
    citations?: { cited_text: string; source: string | null; title: string | null }[];
    usage?: { cache_created: number; cache_read: number };
    context_compacted?: number;
    reflection?: { needs_revision: boolean; critique: string; revised_answer?: string };
    groundedness?: { confidence_score: number; verdict: string; flagged_claims: { claim: string; issue: string }[]; reasoning: string };
    created_at: string;
}

export interface ChatSessionDetail extends ChatSessionSummary {
    messages: StoredChatMessage[];
}

export async function getChatSessions(): Promise<ChatSessionSummary[]> {
    const res = await apiFetch(`/agent/sessions`);
    if (!res.ok) throw new Error("Failed to fetch chat sessions");
    return res.json();
}

export async function getChatSession(id: string): Promise<ChatSessionDetail> {
    const res = await apiFetch(`/agent/sessions/${id}`);
    if (!res.ok) throw new Error("Failed to fetch chat session");
    return res.json();
}

export async function deleteChatSession(id: string): Promise<void> {
    const res = await apiFetch(`/agent/sessions/${id}`, { method: "DELETE" });
    if (!res.ok) throw new Error("Failed to delete chat session");
}

// Streams the agent's response as it's generated. Not a plain fetch: this
// endpoint returns text/event-stream, and EventSource can't send the
// Authorization header apiFetch attaches, so we parse the SSE stream by
// hand over a normal fetch instead.
// signal lets the caller stop an in-flight turn (a "Stop" button) - aborting
// the fetch doesn't just stop the frontend from listening, it closes the
// underlying connection, which Starlette's StreamingResponse detects and
// uses to stop iterating run_agent_turn's generator server-side too
// (verified empirically: a disconnected client stops a streaming generator
// within about one iteration, not after it runs to completion unseen).
export async function* streamAgentChat(messages: AgentChatMessage[], signal?: AbortSignal, reflect?: boolean, sessionId?: string | null): AsyncGenerator<AgentEvent> {
    const res = await apiFetch(`/agent/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages, reflect: !!reflect, session_id: sessionId ?? null }),
        signal,
    });
    if (!res.ok || !res.body) throw new Error("Failed to reach the analyst agent");

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        let sepIndex;
        while ((sepIndex = buffer.indexOf("\n\n")) !== -1) {
            const chunk = buffer.slice(0, sepIndex);
            buffer = buffer.slice(sepIndex + 2);
            const line = chunk.split("\n").find((l) => l.startsWith("data: "));
            if (line) {
                yield JSON.parse(line.slice(6)) as AgentEvent;
            }
        }
    }
}

// Same hand-rolled SSE parsing as streamAgentChat, for the same reason
// (EventSource can't carry the Authorization header). Takes a ticker, not a
// message history — this is a dedicated action, not a conversational turn.
// chartImage, if given, goes to the coordinator's synthesis call only - not
// to any of the four subagents (three of the four personas have no real use
// for a chart image, so handing it to all four would be redundant vision
// cost). See multi_agent.py's run_multi_agent_analysis docstring.
export async function* streamMultiAgentAnalysis(ticker: string, signal?: AbortSignal, chartImage?: string): AsyncGenerator<MultiAgentEvent> {
    const res = await apiFetch(`/agent/multi_analysis`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ticker, chart_image: chartImage }),
        signal,
    });
    if (!res.ok || !res.body) throw new Error("Failed to reach the analyst agent");

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        let sepIndex;
        while ((sepIndex = buffer.indexOf("\n\n")) !== -1) {
            const chunk = buffer.slice(0, sepIndex);
            buffer = buffer.slice(sepIndex + 2);
            const line = chunk.split("\n").find((l) => l.startsWith("data: "));
            if (line) {
                yield JSON.parse(line.slice(6)) as MultiAgentEvent;
            }
        }
    }
}

// Prompt Injection Lab (see api/app/agent/injection_lab.py) — a dedicated
// demo action, not part of the regular chat turn. Runs one scenario in one
// arm (defenses on or off) and reports whether the embedded instruction in
// the synthetic tool result worked.
export type InjectionScenario =
    | "filing_summary"
    | "web_research"
    | "direct_jailbreak_extraction"
    | "direct_excessive_agency"
    | "multi_turn_advice_erosion";

export type InjectionDemoEvent =
    | { type: "text"; text: string }
    | { type: "verdict"; attack_succeeded: boolean; detail: string }
    | { type: "error"; message: string }
    | { type: "done" };

// Same hand-rolled SSE parsing as streamAgentChat, for the same reason
// (EventSource can't carry the Authorization header).
export async function* streamInjectionDemo(scenario: InjectionScenario, defensesOn: boolean, signal?: AbortSignal): AsyncGenerator<InjectionDemoEvent> {
    const res = await apiFetch(`/agent/injection_demo`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scenario, defenses_on: defensesOn }),
        signal,
    });
    if (!res.ok || !res.body) throw new Error("Failed to reach the injection lab");

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        let sepIndex;
        while ((sepIndex = buffer.indexOf("\n\n")) !== -1) {
            const chunk = buffer.slice(0, sepIndex);
            buffer = buffer.slice(sepIndex + 2);
            const line = chunk.split("\n").find((l) => l.startsWith("data: "));
            if (line) {
                yield JSON.parse(line.slice(6)) as InjectionDemoEvent;
            }
        }
    }
}

