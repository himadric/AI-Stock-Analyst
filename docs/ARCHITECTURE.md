# AI Analyst: Architecture

This document describes how AI Analyst is built: the runtime topology, request and data flows, every module and endpoint, the MongoDB data model, the scheduled jobs, and the known technical debt. It reflects `master` as of 2026‑09. For day-to-day coding conventions, see [CLAUDE.md](../CLAUDE.md).

---

## 1. Overview

AI Analyst is a personal equity research dashboard. Enter a ticker and you get company fundamentals, financial statements, price charts, analyst forecasts, ownership, a Monte Carlo DCF valuation, brand sentiment, and LLM-written analyses (filing summaries, valuation, risk, technicals, macro, ETF quality). It also has market-wide views: an S&P 500 relative-strength heatmap, a "Future Leader" leaderboard, government-contractor book-to-bill, congressional trading, and institutional 13F trackers. A conversational analyst agent sits on top of all of this — a floating chat widget (bottom-right corner, on every page) backed by a tool-calling Claude agent you can ask real questions of. It shows its work live (which tools it's calling) and collapses that trace once it answers; it can propose, but never silently make, watchlist changes.

Only one person uses it. Google sign-in is restricted to one email address (`ALLOWED_USER_EMAIL`).

| Layer | Technology |
|---|---|
| UI | Next.js 16.1 (App Router), React 19.2, TypeScript 5 (strict), Tailwind CSS v4, shadcn/ui (new-york, Radix), Recharts 3, lucide-react, react-markdown, date-fns |
| Auth | NextAuth (Auth.js) v5 beta, Google provider, JWT session cookie |
| API | Python 3.12, FastAPI, Pydantic, uvicorn (local) |
| Data libs | yfinance, pandas, numpy, BeautifulSoup/lxml, vaderSentiment, httpx/requests |
| LLM | Google Gemini REST API (`gemini-3-flash-preview`, temperature 0.1) for one-shot analyses; Anthropic Claude (`claude-sonnet-5-5`, Messages API, tool use) for the chat widget |
| Storage | MongoDB Atlas, database `ai_stock_analyst` |
| Hosting | Vercel: Next.js plus a Python serverless function in one project |
| Scheduling | GitHub Actions cron workflows |

---

## 2. Runtime topology

```mermaid
flowchart LR
    subgraph Browser
        UI[Next.js client pages<br/>src/app/*/page.tsx]
    end

    subgraph Vercel
        MW[middleware.ts<br/>NextAuth session check]
        NA[/auth_endpoints/*<br/>NextAuth handlers/]
        HM[/api/heatmap/relative-strength<br/>Next route handler/]
        PY[/api/index → FastAPI<br/>Python serverless fn/]
    end

    subgraph External
        YF[(Yahoo Finance<br/>via yfinance)]
        SEC[(SEC EDGAR)]
        USA[(USAspending.gov)]
        FMP[(Financial Modeling Prep)]
        YT[(YouTube Data API)]
        GEM[(Google Gemini)]
        GOOG[(Google OAuth)]
    end

    MDB[(MongoDB Atlas<br/>ai_stock_analyst)]
    GHA[GitHub Actions<br/>cron jobs]

    UI -->|page navigation| MW
    UI -->|sign in| NA --> GOOG
    UI -->|fetch /api/heatmap/...| HM --> MDB
    UI -->|fetch /api/*| PY
    PY --> YF & SEC & USA & FMP & YT & GEM
    PY --> MDB
    GHA -->|scripts write snapshots| MDB
    GHA --> YF & SEC & FMP & USA
```

### 2.1 How `/api/*` is routed

The same URL prefix reaches different servers depending on the environment:

| Environment | Where `/api/*` goes | Configured in |
|---|---|---|
| Dev | The browser calls `http://127.0.0.1:8000/api/...` **directly**, because `API_BASE_URL` in `src/lib/api.ts` points there. Relative `/api/*` requests (such as the heatmap route) are served by Next first, and the rest are proxied to `127.0.0.1:8000` | `src/lib/api.ts`, `next.config.ts` (dev-only `rewrites`) |
| Prod | Same-origin `/api/...`. Vercel serves the Next route handler if one matches the path, and otherwise rewrites to the Python function `api/index.py`, which imports `api/main.py:app` | `vercel.json`, `api/index.py` |

FastAPI mounts all routers under `/api` (`main.py: app.include_router(router, prefix="/api")`), so the path the function receives lines up with the routes.

NextAuth is moved to `/auth_endpoints` (`basePath` in `src/auth.ts`) so it doesn't collide with the `/api` proxy.

### 2.2 Authentication

```mermaid
sequenceDiagram
    participant B as Browser
    participant M as middleware.ts
    participant A as NextAuth (/auth_endpoints)
    participant G as Google OAuth
    B->>M: GET /financials?ticker=MSFT
    M-->>B: no session → 302 /login
    B->>A: signIn("google")
    A->>G: OAuth + PKCE
    G-->>A: profile (email)
    A->>A: callbacks.signIn: email === ALLOWED_USER_EMAIL ?
    A-->>B: session cookie (or deny)
    B->>M: GET /financials?ticker=MSFT
    M-->>B: page
```

- The middleware matcher is `/((?!api|auth_endpoints|session-token|_next/static|_next/image|favicon.ico).*)`, so the middleware protects **pages** only. The API is protected separately, as §2.3 describes.
- A custom PKCE cookie name is configured to work around Auth.js configuration errors behind Vercel (`AUTH_TRUST_HOST`, `AUTH_URL`).

### 2.3 API authentication

The FastAPI backend can't read the NextAuth session cookie: in dev it runs on a different host (`127.0.0.1:8000`), and the cookie is encrypted in an Auth.js-specific format. So the app uses a short-lived bearer token instead:

```mermaid
sequenceDiagram
    participant B as Browser (lib/api.ts)
    participant T as /session-token (Next route)
    participant F as FastAPI (require_auth)
    B->>T: GET /session-token (session cookie)
    T->>T: auth() → email === ALLOWED_USER_EMAIL ?
    T-->>B: {token, expiresAt} (HS256 JWT, 1 h) or 401
    B->>F: GET /api/finance/... Authorization: Bearer <token>
    F->>F: verify signature, exp, sub
    F-->>B: 200 data, or 401
```

- **Signing key:** `HMAC-SHA256(AUTH_SECRET, "ai-analyst-api-token")`, derived the same way in `src/app/session-token/route.ts` and `api/app/auth.py`, so one secret serves both sides without being reused directly.
- **Client (`apiFetch` in `lib/api.ts`):** caches the token *promise*, so parallel requests share one fetch. It refreshes 60 s before expiry and retries once on a 401. If `/session-token` returns 401, it redirects to `/login`.
- **Server (`require_auth`):** attached to every router except `health` in `app/api/__init__.py`. It fails closed with a 500 if `AUTH_SECRET` is missing. If `ALLOWED_USER_EMAIL` is set, the token subject must match it.
- The Next heatmap route calls `auth()` itself and returns 401 without a session.

---

## 3. Frontend (`src/`)

### 3.1 Structure

```
src/
├── auth.ts                         NextAuth config (Google, single allowed email)
├── middleware.ts                   redirect unauthenticated page requests → /login
├── app/
│   ├── layout.tsx                  root html/body, Geist fonts, globals.css
│   ├── globals.css                 Tailwind v4 @theme + shadcn CSS variables (oklch)
│   ├── page.tsx                    "/" Overview dashboard (largest page, ~690 lines)
│   ├── <route>/page.tsx            one folder per feature page (see 3.3)
│   ├── api/heatmap/relative-strength/route.ts   Next route handler → Mongo
│   ├── auth_endpoints/[...nextauth]/route.ts    NextAuth GET/POST
│   ├── login/page.tsx              Google sign-in button
│   └── not-found.tsx
├── components/
│   ├── layout/dashboard-layout.tsx sidebar + header shell used by every page
│   ├── dashboard/*.tsx             feature components (charts, tables, trackers)
│   ├── heatmap/SnpHeatmap.tsx      Recharts Treemap of S&P 500
│   ├── watchlist/watchlist-table.tsx
│   └── ui/*.tsx                    shadcn/ui primitives
└── lib/
    ├── api.ts                      typed-ish fetch wrappers for every FastAPI endpoint
    ├── mongodb.ts                  MongoClient promise (HMR-safe global in dev)
    └── utils.ts                    cn(), formatLargeNumber()
```

### 3.2 Rendering model

Every page is a **client component** (`"use client"`), and data is fetched in the browser after mount. No React Server Component fetches data. The one server-side data path is the heatmap route handler (`revalidate = 3600`).

Each page follows the same shape:

```
export default Page  →  <Suspense fallback={spinner}>
                           <DashboardLayout>
                             <PageContent/>      ← reads ?ticker= via useSearchParams
                           </DashboardLayout>
                         </Suspense>
```

- **The ticker lives in the URL** (`?ticker=`). The header `TickerSearch` does a debounced (300 ms) call to `/api/sec/search` and then `router.push(`${redirectBase}?ticker=X`)`.
- **Sidebar ticker memory:** `DashboardLayout` saves the last *stock* ticker to `localStorage["lastStockTicker"]` and appends it to every nav link. The ETF page is excluded, so browsing ETFs doesn't replace the remembered stock.
- **Theme memory:** `ThemeToggle` (in the header) saves the chosen mode to `localStorage["theme"]` (`"dark"` or `"light"`).
- **State:** local `useState`/`useEffect` only. There is no global store, React Query, or SWR. Loading, empty, and data states are rendered by hand. AI results are held in `analysisResult` state and shown with `react-markdown`.
- **The one exception to "every page is its own tree":** `StockAnalystAssistant` (the chat widget, §4.4) is mounted once in `src/app/layout.tsx` — the actual Next.js root layout, which persists across client-side navigation — not inside `DashboardLayout`, which each page recreates. Inside it, the popup panel is always rendered and toggled with a CSS class (`open ? "flex" : "hidden"`), never `{open && <Panel/>}` — conditionally rendering it would unmount `AgentChat` (and wipe its conversation state) on every close, which is exactly the bug an early version of this shipped with.

### 3.3 Pages → endpoints → components

| Route | Purpose | `lib/api.ts` calls (→ FastAPI) | Main components |
|---|---|---|---|
| `/` | Overview: profile, key metrics with tooltips, SEC filings with AI summary, news with AI sentiment, AI valuation/risk, peers, Future Leader score, add to watchlist | `fetchCompanyInfo`, `fetchSECFilings`, `fetchCompanyNews`, `fetchFinancials`, `fetchPeerComparison`, `fetchHistoricalMetrics`, `fetchFutureLeaderScore`, `analyzeFiling`, `analyzeNews`, `analyzeValuation`, `analyzeRisk`, `addToWatchlist` | `financial-charts`, `peer-comparison`, `future-leader-score` |
| `/financials` | Quarterly income, balance sheet, cash flow, ratios | `fetchFinancials`, `fetchBalanceSheet`, `fetchCashFlow`, `fetchRatios` | `financial-table`, `financial-charts` |
| `/chart` | Price chart with period/interval, SMA overlays, comparisons, AI technicals | `fetchStockHistory` (+ `analyzeChart`, `fetchQuotes` in children) | `stock-chart`, `chart-analysis`, `sector-list`, `indicator-list` |
| `/simulation` | Monte Carlo DCF (WACC, growth override, bear case) | `runSimulation` | `dcf-histogram` |
| `/forecast` | Analyst targets/recommendations plus recent up/downgrades | `fetchForecast`, `fetchAnalystActions` | (inline) |
| `/ownership` | Insider/institution split, top holders, insider transactions | `fetchOwnership`, `fetchOwnershipDetails` | (inline) |
| `/sentiment` | Brand sentiment (Yahoo news + YouTube, VADER) | `fetchSentiment` | `sentiment-dashboard` |
| `/etf` | ETF overview, holdings, sector weights, chart, AI "Quality Core" analysis | `fetchCompanyInfo`, `fetchCompanyNews`, `fetchStockHistory`, `analyzeNews`; `analyzeEtf` (in `etf-ai-analysis`) | `etf-overview`, `etf-holdings`, `sector-allocation`, `etf-ai-analysis`, `stock-chart` |
| `/watchlist` | Saved tickers with live price/change | `getWatchlist`, `removeFromWatchlist` | `watchlist-table` |
| `/portfolio` | Demo portfolio: open positions with live gain/loss, closed positions with realized gain/loss (selling moves a position here, never deletes it) | `getPortfolio`, `addPortfolioPosition`, `sellPortfolioPosition`, `deletePortfolioPosition` | `portfolio-table` |
| `/finder` | Sector map or 3×3 style box of curated tickers with quotes | `fetchMarketMap`, `fetchQuotes` | (inline) |
| `/screener` | Plain-English stock search over the S&P 1500, with editable filters | `parseScreenerSearch`, `runScreener` | `screener-filters`, `screener-results` |
| `/heatmap` | S&P 500 treemap coloured by 1m/3m/6m relative strength | `fetch('/api/heatmap/relative-strength')` (Next route → Mongo) | `heatmap/SnpHeatmap` |
| `/institutional` | Vanguard and Munro Partners 13F top buys/sells (tabs) | `fetchVanguardTrades`, `fetchMunroTrades` | `vanguard-tracker`, `munro-tracker` |
| `/house`, `/senate` | Congressional trades (Mongo snapshots) | `fetchHouseTrades`, `fetchSenateTrades` | `house-tracker`, `senate-tracker` |
| `/congress` | Combined live FMP feed (**not linked in the sidebar**) | `fetchCongressTrades` | `congress-tracker` |
| `/rankings` | Future Leader leaderboard by Small/Mid/Large cap, paginated | `fetchRankings` | (inline) |
| `/govt` | Government-contractor book-to-bill rankings | `fetchGovtRankings` | (inline) |
| `/macro` | Indices, rates, FX, commodities, economic indicators, sector ETFs, AI macro read | `fetchMacroData`, `fetchSectorPerformance`, `analyzeMacroMarket` | `macro-chart-card`, `sector-heatmap` |

`components/dashboard/simulation-chart.tsx` is not imported anywhere. `src/app/munro/` is an empty directory.

### 3.4 Styling

- Tailwind v4 is configured in CSS (`@import "tailwindcss"`, `@theme` in `globals.css`), so there is no `tailwind.config`. The shadcn tokens (`--background`, `--card`, `--primary`, `--chart-1..5`, …) are oklch CSS variables, with dark overrides on `.dark`. Dark mode is applied by the `dark` class on `<html>`: an inline init script in `<head>` of `src/app/layout.tsx` sets it before first paint (from the stored `localStorage["theme"]` first, then `prefers-color-scheme`), and `ThemeToggle` (`components/layout/theme-toggle.tsx`, a sun/moon button in the header) flips it and saves the choice.
- `components.json` sets up the shadcn CLI: new-york style, neutral base, lucide icons, RSC enabled, and aliases `@/components`, `@/lib`, `@/components/ui`.

---

## 4. Backend (`api/`)

### 4.1 Layering

```mermaid
flowchart TB
    idx[index.py<br/>Vercel entry] --> main[main.py<br/>FastAPI app, CORS, dotenv]
    main --> r[app/api/__init__.py<br/>router aggregation]
    r --> routers[app/api/*.py<br/>thin HTTP layer, Pydantic bodies]
    routers --> svc[app/services/*.py<br/>domain logic, external calls]
    routers -.legacy direct Mongo.-> mongo
    svc --> dbm[app/db.py<br/>MongoClient singleton]
    dbm --> mongo[(MongoDB)]
    svc --> ext[(yfinance / SEC / USAspending /<br/>FMP / YouTube / Gemini)]
    svc --> data[app/data/*.json<br/>static reference data]
```

- **Routers** (`app/api/*.py`) create their service instances **at import time**, as module-level singletons, and mostly just delegate to them.
- **Services** hold the logic. They catch exceptions internally, `print` the error, and return `None`, `[]`, or `{"error": ...}`. They rarely raise.
- **`app/db.py`** provides a lazy `MongoClient` singleton (`db.get_db()` → `ai_stock_analyst`) with a `certifi` CA bundle.
- **`main.py`** loads `api/.env`, sets CORS for `localhost:3000/3001`, and mounts everything at `/api`.

### 4.2 Endpoint catalogue

All paths are prefixed with `/api`.

| Method & path | Handler → service | Source | Notes |
|---|---|---|---|
| `GET /health` | health | — | `{"status":"ok"}` |
| **finance** | `finance.py` → `FinanceService` | | |
| `GET /finance/info/{ticker}` | `get_company_info` | yfinance `.info`, `funds_data` | Stock and ETF fields in one payload (`is_etf`, holdings, sector weights). 404 if none |
| `GET /finance/quotes?symbols=A,B` | `get_quotes` | yfinance | `[]` on failure |
| `GET /finance/history/{ticker}?period&interval` | `get_stock_history` | yfinance | OHLCV list |
| `GET /finance/news/{ticker}` | `get_company_news` | yfinance `.news` | |
| `GET /finance/financials/{ticker}` | `get_quarterly_financials` | yfinance | quarterly income statement |
| `GET /finance/financials/balance-sheet/{ticker}` | `get_quarterly_balance_sheet` | yfinance | |
| `GET /finance/financials/cash-flow/{ticker}` | `get_quarterly_cash_flow` | yfinance | |
| `GET /finance/financials/ratios/{ticker}` | `get_quarterly_ratios` | derived | |
| `GET /finance/historical-metrics/{ticker}` | `get_historical_metrics` | yfinance | |
| `GET /finance/peers/{ticker}` | `get_peer_comparison` | curated `peers_map` + yfinance | |
| `GET /finance/market-map?map_type=sector\|factor` | `get_sector_allocations` / `get_factor_allocations` | hard-coded ticker lists | |
| `GET /finance/macro` | `get_macro_indicators` | yfinance (indices, ^TNX, FX, futures) + `get_economic_data` (live FRED data, or a hardcoded 2024 snapshot if `FRED_API_KEY` is unset) | |
| `GET /finance/sectors` | `get_sector_performance` | SPDR sector ETFs (XLK…) | |
| `GET /finance/forecast/{ticker}` | `get_forecast` | yfinance analyst targets | |
| `GET /finance/forecast/actions/{ticker}` | `get_analyst_actions` | yfinance `upgrades_downgrades` | latest 30 |
| `GET /finance/ownership/{ticker}` | `get_ownership` | yfinance `major_holders` | |
| `GET /finance/ownership/details/{ticker}` | `get_ownership_details` | yfinance institutional + insider | |
| `GET /finance/score/{ticker}` | `get_future_leader_score` | yfinance | see §5.2 |
| `GET /finance/rankings?category&page&limit` | `get_rankings` | Mongo `leaderboard` → fallback: live score on a random sample of 20 | paginated `{data,total,page,limit}` |
| `GET /finance/govt/backlog/{ticker}` | `get_govt_backlog` | USAspending + yfinance | live book-to-bill |
| `GET /finance/govt/rankings` | `get_govt_rankings` | Mongo `govt_contracts` | |
| **screener** | `screener.py` → `ScreenerService` | | |
| `POST /screener/parse {query}` | `parse` | Claude Haiku | returns filters plus `unsupported`; 502 if the AI fails |
| `POST /screener/run {filters, sizes, sectors, industry, sort_by, sort_order}` | `run` | Mongo `screener` | first 100 matches, `total`, `missing_data`, `universe`, `updated_at` |
| **sec** | `sec.py` → `SECService` | | |
| `GET /sec/filings/{ticker}` | `get_filings` | `data.sec.gov/submissions` | 10‑K/10‑Q/20‑F/6‑K links |
| `GET /sec/search?query=` | `search_tickers` | in-memory list built from `company_tickers.json` plus about 100 hard-coded ETFs | powers header search |
| **ai** | `ai.py` → `AIService` (+ Finance/SEC services) | Gemini | |
| `POST /ai/analyze_filing {ticker,url}` | `summarize_filing` | SEC HTML → first 30k chars | returns `{summary}` |
| `POST /ai/analyze_news {ticker,news[]}` | `analyze_news_sentiment` | client-supplied headlines | `{analysis}` |
| `POST /ai/analyze_chart {ticker,period,interval,chart_image?}` | `analyze_chart_data` | last 60 OHLCV bars + an optional PNG of the rendered chart | `{analysis}`; see "Chart vision" below |
| `POST /ai/analyze_valuation {ticker}` | `analyze_valuation` | info + quarterly financials | `{analysis}` |
| `POST /ai/analyze_risk {ticker}` | `analyze_risk` | info + financials + ownership | `{analysis}` |
| `POST /ai/analyze_macro_market {macro_data,sector_data}` | `analyze_macro_market` | client-supplied | `{analysis}` |
| `POST /ai/analyze_etf {ticker}` | `analyze_etf_quality` | `FinanceService.get_etf_details` | `{analysis}` |
| **sentiment** | `SentimentService` | | |
| `GET /sentiment/{ticker}` | `get_brand_sentiment` | yfinance news + YouTube search/comments → VADER | NSS, distribution, emotions, keywords, posts |
| **simulation** | `SimulationService` | | |
| `POST /simulation/run {ticker,wacc,growth_rate_mean,simulations,bear_case}` | `run_dcf_simulation` | yfinance annual statements | `lru_cache(32)`; see §5.1 |
| **watchlist** | router talks to Mongo directly | | |
| `GET /watchlist` | — | Mongo `watchlist` + yfinance `fast_info` per ticker | |
| `POST /watchlist {ticker}` | — | yfinance `.info` for name | idempotent |
| `DELETE /watchlist/{ticker}` | — | Mongo | 404 if absent |
| **portfolio** | `portfolio.py` → `PortfolioService` | | demo portfolio, not a real brokerage link; see §4.7 |
| `GET /portfolio` | `get_portfolio` | Mongo `portfolio` + `FinanceService.get_quotes()` | `{open: [...], closed: [...]}`, each enriched with live price / gain-loss |
| `POST /portfolio {ticker,shares,cost_basis}` | `add_position` | Mongo | 400 if an open position already exists for that ticker |
| `POST /portfolio/{ticker}/sell` | `sell_position` | Mongo + live quote | sets `status: "closed"` + `sell_price`/`sell_date` — never deletes the document |
| `DELETE /portfolio/{position_id}` | `delete_position` | Mongo | for correcting a mistaken manual entry, not for selling |
| **trackers** | | | |
| `GET /vanguard/trades?limit` | `InstitutionService.get_vanguard_trades` | Mongo `vanguard_tracker` → fallback live 13F diff | |
| `GET /munro/trades?limit` | `InstitutionService.get_munro_trades` | Mongo `munro_tracker` → fallback live | |
| `GET /house/trades` | router → Mongo `house_tracker` | snapshot | `{trades, updated_at}` or `status:no_data` |
| `GET /senate/trades` | router → Mongo `senate_tracker` | snapshot | same |
| `GET /congress/trades?limit` | `CongressService` | live FMP `stable/senate-latest` and `house-latest` | |
| **agent** | `agent.py` → `agent/loop.py` + `agent/tools.py` | Anthropic Claude | see §4.4 |
| `POST /agent/chat {messages}` | `run_agent_turn` | tool-use loop over 31 tools wrapping the services above, plus whatever an external MCP server dynamically exposes (3, as of writing) | `text/event-stream`, not JSON |
| `POST /agent/multi_analysis {ticker}` | `run_multi_agent_analysis` | 4 concurrent subagents (threads), each a mini tool-loop over a filtered slice of the same tool registry | see §4.6; `text/event-stream` with its own nested event types on top of `text`/`error`/`done` |
| `POST /agent/ingest_filing {ticker,accessionNumber,form,filingDate,link}` | `FilingSearchService.ingest_filing` | SECService + Pinecone | see §4.5; same primitive the `search_filings` tool's lazy fallback uses. 502 with a `detail` message on failure |
| `POST /agent/link_filing` (same body) | `FilingGraphWriter.link_filing` | SECService + Claude (Haiku) + Neo4j | adds one filing's relationships to the graph, or returns `already_linked`; see §4.5. 502 with `detail` on failure |
| `GET /agent/unlinked_filings?company` | `FilingGraphWriter.unlinked_filings` | SECService + Pinecone + Neo4j | `{ticker, filings}`: filings in Pinecone but not in the graph; the chat widget calls it after an answer |
| `GET /agent/filing_status?ticker&accessionNumbers` | `FilingSearchService.get_indexed_status` + `FilingGraphWriter.linked_accessions` | one Pinecone `fetch()` call, one Neo4j read | `{accessionNumber: {indexed, linked}}` (`linked` is null when the graph is unavailable); drives the upload button's state |
| `POST /agent/injection_demo {scenario,defenses_on}` | `injection_lab.run_injection_demo` | a synthetic, hand-authored `tool_use`/`tool_result` pair — no live network call, no real tool dispatched | see §4.9; `text/event-stream` with its own `verdict` event on top of `text`/`error`/`done` |

### 4.3 Services

| Service | File | Responsibility |
|---|---|---|
| `FinanceService` | `services/finance.py` (~1,700 lines) | Nearly all market data through yfinance: company/ETF info, quotes, history, statements, ratios, forecasts, ownership, macro, sectors, peers, style box, Future Leader score, rankings, USAspending book-to-bill. `_sanitize_data()` recursively converts NaN/Inf to `None` and numpy scalars to Python types. |
| `AIService` | `services/ai.py` | One transport method, `generate_insight(prompt)` (sync `httpx.Client`, 30 s timeout, Gemini `generateContent`), plus one prompt-builder per analysis. On failure it returns error *strings* and never raises. |
| `SECService` | `services/sec.py` | Downloads the SEC `company_tickers.json` **in `__init__`** to build the ticker→CIK map and search cache, adds popular ETFs, lists filings, and fetches and cleans filing text with BeautifulSoup. The User-Agent comes from `SEC_USER_AGENT`, as SEC requires. |
| `InstitutionService` | `services/institution_service.py` | 13F tracker for Vanguard (CIK 0000102909) and Munro (CIK 0001768744). It reads Mongo first. Otherwise it fetches the last two 13F‑HR filings, scrapes the index page for the info-table XML, parses holdings, merges on CUSIP, resolves issuer→ticker through the SEC title map, and ranks by value change. |
| `SimulationService` | `services/simulation.py` | Monte Carlo DCF (numpy). |
| `SentimentService` | `services/sentiment_service.py` | Brand-name resolution (manual map, then yfinance name with legal suffixes stripped), Yahoo news, YouTube (top 5 "<brand> Review" videos from the last 30 days plus 5 comments each), VADER scoring, lexicon emotions, keyword counts. |
| `CongressService` | `services/congress_service.py` | Live FMP fetch of both chambers, normalised and sorted by disclosure date. |
| `ScreenerService` | `services/screener_service.py` | Turns a plain-English search into filters (Claude Haiku, forced tool call) and applies filters to the stored snapshot in plain code. |
| `PortfolioService` | `services/portfolio_service.py` | Demo portfolio CRUD (add/sell/delete a position) plus live-quote enrichment, used by both `portfolio.py`'s router and `multi_agent.py`'s auto-execute path — see §4.7 for why it's a service rather than router-only logic. |

### 4.4 Conversational analyst agent

A tool-calling Claude agent, deliberately separate from `AIService`'s one-shot Gemini prompts (§4.3). It's **interactive only** — there is no scheduled/autonomous counterpart (a "Path B" of proactive digests was scoped and deliberately dropped; see the design decision log for that feature). Everything it can do, it does by fetching live data in response to a question, not from a cache.

See [docs/agent-harness.md](agent-harness.md) for a diagram of `run_agent_turn()`'s full orchestration loop — the harness-engineering layer this section and CLAUDE.md item 7 describe in prose.

**UI: a floating widget, not a page.** `StockAnalystAssistant` (`stock-analyst-assistant.tsx`) renders a chat-bubble button fixed to the bottom-right corner on every page, and a popup panel that toggles open. It's mounted once in the true root layout (`src/app/layout.tsx`), not inside `DashboardLayout`, specifically so the conversation survives client-side navigation between pages — see §3.2 for why that placement matters and the exact bug it avoids. Hidden on `/login` (`usePathname() === "/login"` check), since there's no session to chat with yet there.

**Resizable width (desktop only).** A 6px drag handle on the panel's left edge lets the width grow beyond the default 384px (`w-96`), up to 800px or the viewport minus margin, whichever is smaller; it's right-anchored (`right-6`), so the handle grows the panel by moving its *left* edge, and the drag math is `newWidth = startWidth + (startX - currentX)`. Plain `document`-level `mousemove`/`mouseup` listeners during the drag, not a library - this is a small, self-contained interaction that didn't need one. The chosen width persists to `localStorage` (`chatWidgetWidth`), wrapped in `try`/`catch` since storage access can throw (private browsing, blocked storage) and a failed save should just mean the width resets next visit, not break the panel. Desktop-only by design: the handle needs a mouse, and mobile keeps its existing `w-[calc(100vw-3rem)]` full-width-minus-margin layout untouched - an `isDesktop` flag (from `window.matchMedia("(min-width: 640px)")`, set in an effect to avoid an SSR/client mismatch) gates whether the custom inline width style applies at all.

**Live, collapsible tool-call trace.** While a turn is in progress, `agent-chat.tsx` shows each tool call as it starts and completes (spinner → checkmark), directly under the message — visible "thinking," similar to Claude Code's own CLI output. Once the turn finishes, that trace collapses into a "Used N tools" toggle; the final answer text is always shown in full below it, never collapsed. Each `DisplayMessage` carries its own `toolCalls` array and `streaming`/`traceExpanded` flags client-side — none of this is sent to or read from the backend, which only ever sees plain `{role, content}` pairs (see "Conversation state" below).

```mermaid
sequenceDiagram
    participant B as Browser (agent-chat.tsx)
    participant L as lib/api.ts (streamAgentChat)
    participant R as POST /api/agent/chat
    participant A as agent/loop.py (Claude)
    participant T as agent/tools.py
    participant S as existing services

    B->>L: full message history so far
    L->>R: fetch + apiFetch's Bearer token
    R->>A: run_agent_turn(messages)
    loop up to 8 tool-call turns
        A->>A: client.messages.stream(...)
        A-->>R: text deltas (yielded live)
        A->>T: dispatch(tool_name, args)
        T->>S: call the existing service method
        S-->>T: data (same as the REST endpoint returns)
        T-->>A: JSON string, capped at 8,000 chars
    end
    R-->>L: SSE: data: {"type": "text"|"tool_start"|"tool_end"|"watchlist_proposal"|"error"|"done"}
    L-->>B: parsed events, rendered as they arrive
```

**Tool registry (`agent/tools.py`):** 33 static tools, one per existing service method (fundamentals, financials, history, ownership, forecasts, peers, Future Leader score, rankings, stock screener, news, brand sentiment, Vanguard/Munro 13F, Congress trades, macro, sector performance, DCF simulation, SEC filings, watchlist read) plus one semantic-search tool (`search_filings`, §4.5), two cross-referencing/orchestration tools (`find_smart_money_convergence` and `get_investment_verdict`, below), one relationship-graph lookup (`get_ticker_relationships`, below), one filing-relationship search (`search_filing_relationships`, §4.5), and two that aren't data fetches at all: `propose_watchlist_add` and `load_skill` (below). Large payloads (price history, trade lists, filing text, the DCF histogram) are trimmed in the tool wrapper before being handed to the model — not in the underlying service, which is untouched. See CLAUDE.md "Conversational analyst agent" for how to add one. On top of these, `loop.py` dynamically appends whatever an external MCP server currently exposes (below) — those aren't part of this static list at all.

**Smart-money convergence (`smart_money_service.py`):** `find_smart_money_convergence` cross-references three *existing, independently-fetched* signals — Congress trades, Vanguard's latest 13F, and Munro Partners' latest 13F — for tickers where at least 2 of the 3 agree on direction, then enriches each with its Future Leader score and its sector's current performance, so you can see whether the convergence is happening in a hot or cold sector. This logic lives in its own service, not inlined into `agent/tools.py` or bolted onto `FinanceService`, because it genuinely combines multiple services rather than wrapping one. One non-obvious piece: yfinance's sector names (`"Consumer Cyclical"`, `"Financial Services"`, …) don't match the SPDR/GICS names `get_sector_performance()` uses (`"Consumer Discret."`, `"Financials"`, …) — `YFINANCE_TO_SPDR_SECTOR` in that file cross-walks the two. Slow (~10s for a full scan), same tolerance band as `run_dcf_simulation`. `SmartMoneyService.get_ticker_signal(ticker)` is the cheap, single-ticker sibling of the same underlying three-source fetch (refactored into a shared `_build_signals()`/`_classify()` so the two don't duplicate logic) — used by `get_investment_verdict`, not exposed as its own tool.

**Relationship graph (`services/graph_service.py`, Neo4j AuraDB):** `get_ticker_relationships` is a fast, single-ticker read of a small ontology graph — `Company`, `Sector`, `CongressMember` and `Institution` nodes joined by `IN_SECTOR` and `TRADED` edges. The graph is a derived, additive layer, not a replacement for `smart_money_service.py`: `scripts/sync_ontology_graph.py` (daily, `update_ontology_graph.yml`) copies data the app already fetches (Congress trades, Vanguard/Munro 13F moves, yfinance sector) into it with idempotent `MERGE`s on natural keys, and nothing is ever deleted. `find_smart_money_convergence`/`get_investment_verdict` still compute their signals live, unchanged. `GraphService` connects lazily (the `db.py` pattern) with a ~10s connection timeout, because AuraDB Free pauses when idle; without `NEO4J_*` credentials, or with the instance paused or unreachable, every method degrades to an empty result and the tool returns an explicit "unavailable" note instead of failing the turn.

**Investment verdict (`get_investment_verdict`, in `agent/tools.py` directly):** bundles fundamentals/valuation ratios, a 4-quarter revenue/earnings trend, analyst forecast and recent actions, the Future Leader score, `get_ticker_signal`, and brand sentiment into one tool call, so a "Buy, Hold, or Sell?" question doesn't depend on the model remembering to chain 6+ separate tools in the right order. Thin enough (mostly "call several existing things and trim the result") that it lives directly in `tools.py` rather than its own service file, unlike `smart_money_service.py`, which has real matching logic of its own. **Deliberately excludes the DCF simulation** — too slow to bundle by default — though the model can still call `run_dcf_simulation` separately, and its own description says so. Each sub-piece is trimmed to verdict-relevant fields before bundling (e.g. `get_company_info`'s ~35 fields, including a long business-summary string and an executive list, become ~19 fields), keeping the combined payload around 3.5 KB in practice — well inside `dispatch()`'s 8,000-character cap even before that cap's own truncation-with-marker fallback would need to kick in.

**MCP client (`agent/mcp_client.py`):** every tool in the static registry above calls an in-process service method directly. This is this app's one real MCP *client* integration, and it's dynamic, not a hand-wired tool: the backend spawns the [DuckDuckGo MCP server](https://github.com/nickclyde/duckduckgo-mcp-server) (`duckduckgo-mcp-server`, installed from `requirements.txt`) as a subprocess, speaks the Model Context Protocol to it over stdio, and asks it what tools it currently exposes — as of writing, `search`, `fetch_content` (read a full page from a search result), and `expand_link` (resolve a shortened `ref://` token back to a real URL); no resources or prompts. No API key — it's a free, unauthenticated wrapper around DuckDuckGo's own search and page-fetching, chosen specifically so this doesn't cost anything per call (unlike Anthropic's own hosted `web_search` server tool, which bills per query and was considered and rejected for that reason).

```
loop.py: all_tools = TOOLS + mcp_client.discover_tools()   [once per user turn]
                                      │
                                      ▼
                    mcp_client.discover_tools()   [agent/mcp_client.py]
                         │  anyio.run() → Client(...).list_tools()
                         │  converts MCP's tool schema straight into
                         │  Anthropic's {name, description, input_schema}
                         │  shape - no hand-written schema anywhere
                         ▼
        mcp.client.stdio: spawns `duckduckgo-mcp-server` as a subprocess,
        asks it what it exposes over stdin/stdout
                         │
                         ▼
              [whatever the server currently returns]

  ── when the model calls one of those tools ──

tools.py: dispatch(name, args)
        │  name not in the static TOOL_DISPATCH
        ▼
mcp_client.call_tool(name, args)   [agent/mcp_client.py]
        │  anyio.run() — bridges into the mcp SDK's async Client from
        │  this app's synchronous dispatch() call chain
        ▼
mcp.client.stdio: spawns the subprocess again, calls the named tool
        │
        ▼
DuckDuckGo
```

Nothing in this codebase names `search`, `fetch_content`, or `expand_link` directly — `discover_tools()`'s result is cached after the first successful call (so a warm serverless instance reuses it instead of re-spawning the server just to ask what it can do) and merged into the tool list fresh each turn; `dispatch()` routes any tool name it doesn't recognize as one of the static 29 through `mcp_client.call_tool()` instead. If the DuckDuckGo server's own tool list changes, or it's swapped for a different MCP server entirely, this app's available tools change with no code change here. `SYSTEM_PROMPT` steers Claude to prefer the specific data tools for anything about a ticker, and reach for the general web tools only for breaking news, macro/Fed questions (`get_macro_indicators`' data is a point-in-time snapshot, not live), or anything outside a ticker entirely — confirmed in testing that the model will chain `search` → `fetch_content` on its own when a search snippet alone isn't enough, and that a failed `fetch_content` call (a source returning a 403, for instance) surfaces as a normal tool error through the same `dispatch()` path as any static tool's failure, rather than derailing the turn — the model just notes the source was unavailable and answers from whatever it could retrieve. This is also the first thing in this app that spawns a subprocess at request time; getting it working reliably on Vercel took a few rounds (console-script entry points aren't materialized in Vercel's Python runtime the way a normal pip install creates them, and a freshly spawned subprocess doesn't inherit the extra `sys.path` entries Vercel's own bootstrap injects into the parent process) — see the git history on `agent/mcp_client.py` for the specifics if you're touching it.

**Skills (`agent/skills.py`):** reusable playbooks for *how* to approach a kind of question, not more data to fetch — a third kind of capability alongside the static tool registry and the dynamic MCP tools above, and deliberately not built the same way as either. Three skills exist today, each markdown in `agent/skills/<id>.md`: `earnings_review` (frame a quarter as beat/miss against estimates and guidance, not just raw growth), `filing_red_flags` (a specific checklist — going concern, material weakness, related-party transactions, litigation, auditor changes — and how to weigh a finding instead of treating every risk-factor sentence as equally alarming), and `smart_money_diligence` (what actually counts as a meaningful signal across Congress/13F sources versus one weak, stale, or coincidental data point — guidance the tool descriptions alone don't carry).

This is "progressive disclosure" like MCP tool discovery, but with the opposite cost tradeoff, because the two sit on opposite sides of a question MCP doesn't have to answer: can the catalog change at runtime? An MCP server is a live process that could expose different tools on a different day, so `loop.py` calls `discover_tools()` fresh every turn to find out. Skills are static files in this repo — the catalog can't change without a code change — so there's nothing to discover at runtime: `skills.catalog_text()` renders the short `id: description` list once, at import time, directly into `SYSTEM_PROMPT` itself, not into the tool list. The model sees what's available for free, in every turn, with no extra round trip. Only the *full* playbook is deferred: one tool, `load_skill(skill_id)`, fetches a given skill's complete markdown on demand, wired into `TOOL_DISPATCH` exactly like any other tool (its `skill_id` input is an enum generated from `skills.SKILL_IDS`, so it can't drift from the registry). `multi_agent.py`'s four personas don't have this wired in — each already has its own narrow, hand-written system prompt, so the benefit of a shared on-demand catalog is smaller there.

Verified live: asked to check a ticker's filings for red flags before a watchlist add, the model called `load_skill("filing_red_flags")` first, then ran `search_filings` once per checklist item from that playbook (going-concern language, material weakness, related-party transactions, litigation, auditor changes) — not a generic single search — and wrote up the result in the same checklist structure, confirming the skill's guidance actually shaped the research sequence rather than being ignored once loaded.

**MCP web search results are citable too, detected by format, not by tool name.** `search_filings`'s citations (below) came first, as a filings-specific conversion; `_mcp_result_to_citable_blocks()` (`loop.py`) generalizes the same idea to whatever the MCP server returns, without naming `search` or `fetch_content` anywhere - the one hardcoded-name exception this whole MCP integration otherwise avoids (see "Nothing in this codebase names..." above). Instead it pattern-matches the *shape* of the result: a numbered `N. <title>\n URL: <url>\n Summary: <text>` list (DuckDuckGo's `search` tool's actual current output, verified live) becomes one `search_result` block per hit; a result with no such list but whose *tool call* had a `url` argument (`fetch_content`'s shape) becomes one block sourced from that URL. If the server's output format or tool names ever changed, this degrades to no citations for that call, not a broken turn - the same `try`/fallback discipline as the filings version. Verified live with a real question with no single clean answer ("what's the Fed's current target rate"): the agent found genuinely conflicting figures across three sources - its own fetch of the Fed's press release, a rate-tracker site agreeing with it, and a third-party page with a stale-looking figure - explicitly flagged the conflict in its answer, said which source it trusted and why, and all three (later four, across `search` and `fetch_content` results together in one turn) citations correctly trace back to the real URL backing each specific claim.

**The gated watchlist write:** `propose_watchlist_add` never touches MongoDB. Its dispatch function just returns a "proposed, not added" acknowledgement to the model, and the loop separately emits a `watchlist_proposal` SSE event carrying the ticker and reason. `agent-chat.tsx` renders that as a Confirm/Dismiss card; clicking Confirm calls the **existing, already-authenticated** `addToWatchlist()` (`POST /api/watchlist`) — the same function the Watchlist page uses. The agent's Python code has no code path that can write to the watchlist on its own.

**Wire format:** `text/event-stream`, one `data: {...}\n\n` JSON frame per event (`type` is one of `text`, `tool_start`, `tool_end`, `watchlist_proposal`, `citation`, `usage`, `error`, `done`). This is real SSE framing, but it's consumed by a hand-rolled reader over `fetch()` + `ReadableStream` (`streamAgentChat` in `lib/api.ts`), not the browser's native `EventSource` — `EventSource` can't send the `Authorization: Bearer` header this API requires.

**Conversation state:** still driven entirely by client-side React state in `agent-chat.tsx` — every request sends the full visible text history, and tool calls from earlier turns aren't replayed to the model on a new turn, only the resulting text is (plus a pasted image on the turn it was sent, see below). What's no longer true: "nothing is persisted server-side." Each turn is now also mirrored into a `chat_sessions` Mongo document (one growing document per session, `app/services/chat_session_service.py`), so a session survives a page refresh if resumed from the history overlay — see "Chat session persistence" below for the full design. The frontend's `messages` state remains the single source of truth that's actually sent to the model each turn; persistence is a read/write mirror of it, not a replacement.

**Chat session persistence.** One Mongo document per session — `{title, messages: [...], created_at, updated_at}` — created lazily by `chat()` (`api/app/api/agent.py`) on the first `/chat` POST that arrives with no `session_id` (no TTL/retention; sessions are explicit, user-driven boundaries via a "New chat" action, not time-expired). Each SSE event is folded into a per-turn accumulator (`_accumulate()`) as it's yielded — text concatenates, an `error` event folds into the same text field exactly as `agent-chat.tsx`'s `updateLast()` renders it, tool calls/citations/usage/groundedness/reflection/context-compaction each populate their own optional key — and the resulting turn is persisted (`ChatSessionService.append_turn()`) inside a `finally` wrapped around the whole SSE generator, not via `StreamingResponse`'s `background=BackgroundTask(...)` parameter. That choice was deliberate: this app deploys as a Vercel serverless Python function, and whether the runtime reliably finishes work scheduled *after* the HTTP response closes is unverified (a known rough edge on Lambda-style runtimes generally); a `finally` runs within the function's own guaranteed execution lifetime instead, and — as a direct consequence — also runs on `GeneratorExit` when the client aborts via the Stop button, so a turn stopped early still gets its partial answer saved, which the background-task approach would have silently skipped. A pasted image's real base64 is never stored (replaced with a placeholder string before persisting) to keep a never-expiring, ever-growing document bounded. `GET /agent/sessions` (list, projected to exclude `messages` for a cheap query), `GET /agent/sessions/{id}` (full transcript), and `DELETE /agent/sessions/{id}` back a history overlay rendered inside `agent-chat.tsx`'s own existing root element — `stock-analyst-assistant.tsx` is untouched, since a real side-by-side sidebar column would need that file's drag-resize math to split one panel width between two children, which it isn't built for. Resuming a session converts the stored, snake_case message shape back into `DisplayMessage`'s camelCase shape via `storedToDisplay()`. Main chat only, same scope boundary as context compaction and reflection; `multi_agent.py`'s `/multi_analysis` flow stays unsaved.

**Context compaction.** The history above keeps growing every turn with nothing trimming it, which is both a cost problem (the whole thing is resent and reprocessed once prompt caching's 5-minute TTL lapses) and a quality one. `run_agent_turn()` (`loop.py`) checks `len(conversation) > COMPACTION_THRESHOLD_MESSAGES` (20) before the first model call; if crossed, everything older than the last `COMPACTION_KEEP_LAST` (8, kept even so the boundary always lands on a `user` turn — the frontend always sends a strictly alternating `user`/`assistant` list) is summarized by `context_compaction.summarize_context()` (one-shot Haiku, bullet facts not prose) and the result is appended to *that call's* system prompt rather than spliced into `conversation` as a fake message. That placement is deliberate, not arbitrary: a live, side-by-side test before building this showed a synthetic `{"role": "user", "content": "Earlier conversation summary: ..."}` message gets actively distrusted ("I don't actually have access to previous conversations... each conversation starts fresh"), while the identical text placed in the system prompt is accepted naturally ("our previous exchange") — system content reads as developer-provided context, a `user`-role message reads as an unverified claim the model is right to question. Never raises and never changes behavior on failure: `summarize_context()` returns `None` on any error (missing key, API failure), and the turn proceeds with the full, uncompacted history and plain `SYSTEM_PROMPT`, exactly as if compaction didn't exist. A `{"type": "context_compacted", "messages_summarized": N}` SSE event fires once, right when it happens, so the UI can show it happened rather than silently changing behavior. Automatic, not opt-in, unlike reflection below — Haiku is cheap and this only fires occasionally past a message-count threshold, not on every turn. Main chat only; `multi_agent.py` doesn't carry a growing conversation the same way (each run is a fresh, bounded research pass).

Interacts with prompt caching (below) in one specific way worth knowing: within one `run_agent_turn()` call the system text is fixed, so every internal round after the first still fully reuses the cache exactly as without compaction. Across separate turns that each independently trigger compaction, though, `summarize_context()` re-runs fresh each time and Haiku's wording isn't byte-identical call to call — verified live that Anthropic's cache still recognizes and reuses the unchanging `SYSTEM_PROMPT` prefix (identical `cache_read_input_tokens` both times), paying only a small fresh `cache_creation` for the appended summary suffix when it differs. Prefix-based caching degrades gracefully here, it doesn't fall back to zero reuse.

**Pasted-image input.** The chat agent reads an image pasted directly into the input (Cmd+V after a screenshot) alongside whatever tools it calls in the same turn - a different capability from the Chart page's one-shot Gemini vision (§4.8), which has no tool access at all. A real test: given a screenshot and asked both to describe it and to pull AAPL's current price, the model called `get_quotes` for the live data and correctly described the image's content in the same response - vision and tool use genuinely combined, not sequential separate asks. `ChatMessage.content` in `agent.py` is `str | list[dict]`: a message is usually a plain string, same as always, but one with an attached image sends Anthropic content blocks instead (`[{type: "text", ...}, {type: "image", source: {type: "base64", media_type, data}}]`). This needed **no backend restructuring** - `run_agent_turn` already copies `content` straight from the incoming request into the conversation list it hands to the Anthropic SDK, which accepts either shape per message natively; the only backend change was loosening the Pydantic field's type. The real work is frontend: `agent-chat.tsx`'s `handlePaste` reads image data straight off the clipboard via `e.clipboardData.items` (no file picker), previews it before send with a remove option, and `send()` builds the content-block array only for the one new message - prior history stays plain text. The pasted image is also kept in `DisplayMessage.image` purely for the transcript (rendered as a thumbnail in the user's own bubble), separate from what's actually sent to the backend, so scrolling back to a turn like "what's wrong with this chart" still makes sense.

**Stopping a turn.** A "Stop" button replaces Send while a turn is in flight, calling `AbortController.abort()` on the fetch `streamAgentChat`/`streamMultiAgentAnalysis` opened. This isn't just the frontend giving up on listening - aborting the fetch closes the underlying connection, and Starlette's `StreamingResponse` detects that and stops iterating the generator server-side too, so `run_agent_turn` actually stops making further Claude/tool calls, not just stops being watched. Verified empirically with an isolated diagnostic (a minimal streaming endpoint that logs each iteration to a file): a client disconnect stops the generator within about one iteration, not after it silently runs to completion. The frontend catches the resulting `AbortError` specifically and appends `_(stopped)_` to whatever already streamed in, rather than showing it as a failure - confirmed live by stopping an NVDA verdict request mid-flight: the trace kept its 4 already-completed tool calls, the message ended with `(stopped)`, and the input returned to its normal ready state.

**Prompt caching.** `SYSTEM_PROMPT` (rules + the Skills catalog) and the tools list are identical, unchanged text on every one of the loop's (up to 8) internal rounds, and on every later message in the same conversation - a real, substantial block of tokens (verified live: 6,382 of them) resent as-is each time otherwise. `run_agent_turn()` builds `cached_system`/`cached_tools` once per call, each with an Anthropic `cache_control: {"type": "ephemeral"}` breakpoint - one on the system text block, one on the *last* tool in the array. A single breakpoint caches everything before it in the request, not just the block it's attached to, so the one on the last tool covers the whole tools array.

```mermaid
sequenceDiagram
    participant R as run_agent_turn (loop.py)
    participant A as Anthropic API

    Note over R,A: Round 1 - cold start (no conversation in<br/>the last 5 min has sent this exact prefix)
    R->>A: system=[...,cache_control] + tools=[...,cache_control]<br/>+ messages (just the user's question)
    A->>A: process system + tools (6,382 tokens) - no cached<br/>match - and store that processed prefix
    A-->>R: answer + usage: cache_creation_input_tokens=6382,<br/>cache_read_input_tokens=0

    Note over R,A: Round 2 - same internal loop, or a later<br/>message in the same conversation
    R->>A: same system=[...,cache_control] + tools=[...,cache_control]<br/>(byte-identical) + messages (grown by the prior round)
    A->>A: prefix matches the stored one from round 1 -<br/>reuse it, skip reprocessing those 6,382 tokens
    A-->>R: answer + usage: cache_creation_input_tokens=0,<br/>cache_read_input_tokens=6382
```

The two rounds send the *same request shape* - what changes is entirely server-side, based on whether a matching prefix is already cached from a request in roughly the last 5 minutes. `cache_creation_input_tokens` and `cache_read_input_tokens` in the response are how `loop.py` (and the "N tokens read from cache" line in the UI) knows which happened, without needing to track cache state itself.

Verified against the installed SDK's own types before building anything, the same discipline as the citations and Gemini/Pinecone work above: `message_create_params.py`'s `system` field accepts `Union[str, Iterable[TextBlockParam]]`, and both `TextBlockParam` and `ToolParam` carry an optional `cache_control` field directly - confirming a cache breakpoint can sit on the system prompt and on an individual tool, not just on message content. `Usage` (every response's `usage` field) exposes `cache_creation_input_tokens` and `cache_read_input_tokens` directly, which `run_agent_turn()` forwards as a `{"type": "usage", ...}` SSE event per round - `agent-chat.tsx` renders it as a small "N tokens read from cache" line under the answer, the same demo-visible-metadata pattern citations already established.

Verified live, twice. First, within one multi-tool-call question: round 1 showed `cache_creation_input_tokens=6382, cache_read_input_tokens=0` (the cold-start creation); round 2 of the *same* question showed `cache_creation_input_tokens=0, cache_read_input_tokens=6382` - the exact same number, confirming the whole cached prefix was reused, not reprocessed, not an approximation. Second, across separate requests: a brand-new conversation, run minutes after the first test, still hit that same cache (every round read 6,382 tokens, none created) - proving the cache persists across independent `run_agent_turn()` calls within its 5-minute TTL, not just within one call's internal loop. `multi_agent.py`'s four concurrent subagent calls and its coordinator call aren't cached yet - each already has its own distinct system prompt and filtered tool slice, so this would need the same treatment applied per-persona rather than reused as-is; a natural next step, not yet done.

**Model split:** Claude (`claude-sonnet-5-5`, direct `anthropic` SDK, tool use), not Gemini — the one-shot `AIService` prompts are unaffected and unchanged. Requires its own `ANTHROPIC_API_KEY` in `api/.env` / Vercel, separate from `GEMINI_API_KEY`.

**Safety boundaries:** read-only except two write-capable actions — the watchlist proposal above, always confirm-before-write, and the position-aware trade proposal the multi-agent coordinator can make (§4.6), which is confirm-before-write *above* `AUTO_EXECUTE_THRESHOLD` but auto-executes below it (a deliberate exception, not an oversight - see §4.6 for the dollar-amount gate). No real trading or brokerage integration, none planned; the portfolio these trade proposals write to is a demo/fake one (§4.7), not connected to any real account. Capped at 8 tool-call turns and 2,048 output tokens per turn (`MAX_TOOL_TURNS`, `MAX_TOKENS` in `loop.py`) — both a UX bound (interactive requests need to finish quickly) and a cost bound (each turn is a billed Claude API call). Sits behind `require_auth` like every other router — no special-casing.

**Groundedness judge (LLM-as-judge).** After every answer that called at least one tool, a second, independent, and cheaper model (Haiku, `JUDGE_MODEL` in `agent/groundedness_judge.py`) checks the answer's claims against the actual tool data the turn gathered, and returns a 0-100 confidence score plus any specific unsupported claims. This runs automatically on every qualifying turn - not an opt-in button, not a demo page like the Prompt Injection Lab (§4.9) - because the risk it addresses is real production behavior, not something being demonstrated.

`run_agent_turn` accumulates two things across the whole turn, not just its last internal round: `answer_text_parts` (every streamed text event) and `all_tool_results` (every tool call's *raw* result - before citation-block conversion or the untrusted-content wrap §4.4's injection-defense work added, since the judge needs the real data, not the presentation layer). At the turn's end, if any tool was called, `judge_groundedness(answer_text, source_context)` is called once: a one-shot (non-streamed) call to Haiku, with `tool_choice` naming `judge_verdict` explicitly so the model's response is forced through that structured schema rather than parsed out of free text - a reliable score instead of regexing a number out of prose the model might phrase inconsistently from one call to the next. The result streams back as one `{"type": "groundedness", "confidence_score", "verdict", "flagged_claims", "reasoning"}` SSE event, right before `done`.

Skipped entirely when no tool was called (a plain conversational reply has nothing to check against - calling the judge anyway would produce a meaningless score and cost a real API call for no signal). Never raises: `judge_groundedness()` catches every exception internally and returns `None`, and both callers treat `None` as "don't yield an event" - a judge failure must never break the real answer already delivered to the user.

`multi_agent.py`'s coordinator synthesis (§4.6) uses the exact same `judge_groundedness()` function, just with a different `source_context`: the four subagent reports (`report_block`, already built for the coordinator's own prompt) instead of raw tool results, since the coordinator never sees tool results directly - only what its four subagents wrote up. One real example from live testing: a coordinator synthesis scored 88% grounded with two flagged claims, both genuine - a PEG ratio rounded slightly differently than the source data stated. Not a hallucination in the "fabricated a number" sense, but exactly the kind of small, easy-to-miss drift this is meant to catch.

**Reflection / self-critique (opt-in).** A second, deliberately different technique from the groundedness judge above, not a duplicate of it. The judge is a *different, cheaper* model (Haiku) doing a narrow fact-consistency check - it can flag a problem but can't fix one. Reflection is the *SAME* model (Sonnet) reviewing its own draft and, if it finds a real gap, rewriting it before the groundedness check runs. That asymmetry is deliberate: a weaker model can verify citations it couldn't have produced, but can't meaningfully critique reasoning it couldn't have produced either - reflection needs Sonnet-level capability on both sides of the critique.

`agent/reflection.py`'s `reflect_on_answer(user_question, draft_answer, source_context)` is given the user's original question - the judge is not. The judge's job is scoped narrowly enough that it doesn't need to know what was asked; reflection's job (did this actually address the question, is it complete, not just "is every number present somewhere in the source") is broader, and needs the question to assess that. This split keeps each function's scope honest rather than overlapping.

A real constraint surfaced while building this, not assumed going in: `claude-sonnet-5-5` rejects a forced `tool_choice` outright - `{"type": "tool", "name": ...}` and `{"type": "any"}` both fail with `"tool_choice: type \"tool\" and \"any\" are not supported for this model"`, confirmed directly against the API (Haiku, used by the judge, has no such restriction). `reflect_on_answer()` leaves `tool_choice` at its default `"auto"` instead, relying on a single tool offered plus an explicit system-prompt instruction to call it - reliable in testing (5/5), with the existing "no `tool_use` block in the response → return `None`" fallback already covering the rare case where the model doesn't comply.

Unlike the judge, this is **opt-in, not automatic**: it roughly doubles Sonnet usage for a turn (a critique call, plus a full answer regeneration when `needs_revision` comes back true), so it's a per-conversation toggle in `agent-chat.tsx` (`reflectEnabled`, off by default, session-only state) rather than a standing cost on every message. `send()` stamps the toggle's value onto each new message as `reflectRequested` *at send time*, not read live later, so a mid-stream toggle flip can't relabel a message already in flight. `ChatRequest.reflect` carries it to `run_agent_turn(messages, reflect=True)`.

When reflection runs, it runs **before** the groundedness check, and the two compose: if `needs_revision` and `revised_answer` come back, the judge verifies the *revised* text instead of the original draft - the judge's job is to check the version the user actually ends up seeing, not a draft that's already been superseded. The frontend never silently swaps the streamed draft for the revision, though - the original stays visible, with a clearly separate "Revised on review" section appended below it showing the critique and the improved answer, so the improvement is visible, not hidden. Also **main chat only** - `multi_agent.py`'s coordinator doesn't get this. Its four independent subagent angles, already cross-checked against each other before synthesis, are a different built-in quality mechanism, and the multi-agent flow is already the most expensive one in the app (~5 calls); stacking a third quality pass onto it wasn't judged worth the marginal cost for v1.

### 4.5 RAG over SEC filings

`search_filings` (one of the 32 tools above) answers questions that need to search *across* a ticker's filings, rather than read one you already have a URL for (`get_filing_text`'s job) — "find mentions of margin pressure across everything ONON has filed."

```
search_filings(ticker, query)
        │
        ▼
FilingSearchService._has_data(ticker)?  (Pinecone describe_index_stats)
        │                                      │
    no data yet                            has data
        ▼                                      │
ingest_ticker_filings(ticker)                   │
  → SECService.get_filings/get_filing_text      │
  → chunk (1200 chars, 150 overlap)              │
  → index.upsert_records(records, namespace=ticker)
        │                                      │
        └──────────────────┬───────────────────┘
                            ▼
        index.search(namespace=ticker, inputs={"text": query}, top_k=limit)
                            │
                            ▼
              top-K {chunk_text, form_type, filed_date, url}
```

**Pinecone does the embedding, both ways.** The index (`sec-filings`, created once by `api/utils/create_pinecone_index.py`) uses `create_index_for_model` with `llama-text-embed-v2` — `upsert_records` and `search` both take raw text; there's no separate embeddings API call or key anywhere in this codebase. One **namespace per ticker**, so scoping never needs Pinecone's metadata-filter syntax.

**One ingestion primitive, three callers**, all in `FilingSearchService`:
- `ingest_filing(ticker, filing)` — ingests exactly one filing. Record `_id`s are `{ticker}-{accessionNumber}-{chunk_index}`, so re-ingesting the same filing is a harmless no-op upsert.
- `ingest_ticker_filings(ticker)` — runs the above for `latest_reports()`: the latest 10-K and 10-Q, or 20-F and 6-K (or the newest N with `max_filings=N`). Used as `search_filings`'s **lazy fallback** when a ticker's namespace is empty, bounded to 2 filings so a first-time question doesn't stall the chat waiting on a full history.
- The standalone script `api/utils/ingest_filings.py TICKER [TICKER...] [--max-filings N]`, and the **upload button** next to each filing in the Overview page's "Recent SEC Filings" list (`POST /api/agent/ingest_filing`, one filing at a time) — both pre-populate ahead of ever asking, so the first real question doesn't pay the ingestion latency.

**Upload status:** right after the Overview page loads a ticker's filings, it calls `GET /agent/filing_status` with all their accession numbers in one request. `get_indexed_status()` checks each filing's first chunk id (`{ticker}-{accessionNumber}-0`) via a single Pinecone `fetch()` call — `fetch()` only returns ids that actually exist, so no per-filing round-trip is needed. Chunk 0 is uploaded last, so a half-finished upload doesn't look done. The endpoint adds whether each filing is in the relationship graph. A filing that is in both renders its button disabled with a checkmark; one that is only in Pinecone gets an "Add relationships" button. An upload runs both stages, showing which one is running, and a failure shows its message under the filing and offers only the stage that is left.

**Verified against the installed SDK, not just its docs** (see CLAUDE.md's Pinecone gotcha for the specific divergences found) — `upsert_records`/`search` are keyword-only, `search`'s `top_k`/`inputs` are flat kwargs, and `Hit` objects use `score` not `_score`.

**Real, structured citations on the final answer - Anthropic's citations feature, not prompt-engineered "cite your sources."** Every tool result in `loop.py` is a plain string, except `search_filings`'s: `_search_filings_to_citable_blocks()` converts its matches into Anthropic `search_result` content blocks (`{type: "search_result", source: <filing url>, title: "<ticker> <form> (<date>)", content: [{type: "text", text: chunk_text}], citations: {"enabled": true}}`) before they go back as the `tool_result`. `dispatch()` itself doesn't change - this conversion happens in `loop.py`, right where the `tool_result` block is assembled, the same way `propose_watchlist_add` is already special-cased there rather than inside `dispatch()`'s generic path. MCP (web search) results get the same treatment via a sibling converter - see §4.4's "MCP web search results are citable too."

This was verified against the installed SDK's actual types before building anything, the same discipline as the Pinecone/Gemini gotchas above - `anthropic/types/tool_result_block_param.py`'s `content` union includes `DocumentBlockParam` and `SearchResultBlockParam` directly, confirming citable blocks can live inside a `tool_result`, not just a top-level user message. Once a `search_result` block has `citations: {"enabled": true}`, Claude's response streams real `citations_delta` events the official SDK's streaming helper already surfaces as `event.type == "citation"` inside the same `for event in stream` loop `loop.py` already iterates - no new streaming mechanism needed, just one more `elif` branch. Each citation carries `cited_text` (the exact source excerpt), `source` (the filing URL), and `title` - forwarded as `{"type": "citation", ...}` SSE events and rendered in `agent-chat.tsx` as a "Sources" list under the finished answer, each entry a real link to the cited filing.

Verified live, twice: a direct Python test against `run_agent_turn` asking about AAPL's margin pressure returned 13 real citations, each pointing at the exact same real SEC.gov URL for AAPL's 2026-07-31 10-Q, with `cited_text` excerpts matching specific claims in the final answer (gross margin figures, supply-constraint language, DMA/interoperability risk language); then confirmed end-to-end in the actual browser UI (Playwright, signed in) - a real "Sources (3)" list rendered under the answer with working links to the same filing. Falls back silently to the old plain-string behavior (no citations that turn, nothing broken) if the JSON can't be parsed or has no matches - citations are additive, never a new failure mode. Single-agent chat only for now; `multi_agent.py`'s filings persona still gets the plain-string result.

**Filing relationship graph (GraphRAG).** Semantic search finds passages that sound like the question; it can't follow a link between companies. `search_filing_relationships` adds that, using the same filings and the same Neo4j graph as §4.4.

```mermaid
flowchart LR
  F[Latest 10-K and later 10-Qs] --> C[1,200-character chunks] --> P[(Pinecone)]
  F --> X[Claude extracts from 20,000-character sections]
  X --> V[Checks: quote in filing, company named in quote]
  V --> N[(Neo4j)]
  Q[search_filing_relationships] --> P
  Q --> N
  P --> R[Joined on chunk id, ranked]
  N --> R
  R --> A[Cited passages]
```

- **Write side** (`FilingGraphWriter.link_filing()`, one filing per call). Extract with `claude-haiku-5-5` (five sections at a time), check, then replace that filing's edges in one transaction and mark it read with a `Filing` node. Read filings are skipped, so a re-run only costs something when there is a new one. If any section fails, nothing is stored and it can be tried again.
- **What calls it.** The upload button, as its second stage. The chat widget, after any answer that searched a company's filings: it asks `/agent/unlinked_filings` which are missing and sends each one to `/agent/link_filing`, so the answer never waits. And `scripts/sync_filing_graph.py` (`update_filing_graph.yml`, manual only, dry run by default) for bulk loads and re-reading.
- **Graph shape.** `SUPPLIES` (supplier → customer), `COMPETES_WITH`, `PARTNERS_WITH`, `EXPOSED_TO_RISK`, one edge per supporting sentence, each with its quote, passage, link, date and Pinecone chunk id. Counterparts matched to the SEC ticker list share the existing `Company` nodes; the rest (Samsung, SK Hynix) are `NamedCompany` nodes. Risks are a fixed list of categories.
- **Trust.** The filing is untrusted and so is the extraction. Code, not the prompt, enforces the four types, that the quote is in the filing, and that the other company is named in it. The stored quote is the filing's own text. No model-written prose is stored.
- **Read side** (`FilingGraphService.search()`). Edges for the company (optionally one company further out) are grouped by passage and ranked by whether Pinecone also matched their chunk, plus word overlap. Up to two slots go to semantic-only passages, because a filing that withholds a name has no company link to find. Either store can be down and the other still answers.
- **Limits.** Only companies whose filings were uploaded or asked about are covered, so the first relationship question about a new company is answered from semantic search alone. And a passage gives only the filer's side of a relationship. The script's `--dry-run` prints what would be stored.

### 4.6 Multi-agent stock research

A dedicated action, not a conversational tool call — a distinct button in the chat widget triggers `POST /agent/multi_analysis {ticker}`, which streams from `agent/multi_agent.py`'s `run_multi_agent_analysis()` rather than `loop.py`'s `run_agent_turn()`. Deliberately not modeled as one more entry in `TOOL_DISPATCH`: `dispatch()` is a simple synchronous call-and-return that 29+ tools rely on, and this needs to stream nested progress (one live tool trace per subagent, running concurrently) during a single "call" — forcing that through `dispatch()`'s contract would complicate every other tool's calling convention to serve this one unusual case. It's a sibling flow instead, with its own endpoint and its own SSE event vocabulary layered on top of the shared `text`/`error`/`done` events.

```mermaid
sequenceDiagram
    participant B as Browser (agent-chat.tsx)
    participant R as POST /api/agent/multi_analysis
    participant M as multi_agent.py
    participant F as Fundamentals
    participant S as Smart-Money
    participant N as Sentiment
    participant L as Filings

    B->>R: {ticker}
    R->>M: run_multi_agent_analysis(ticker)
    M-->>B: text: "Dispatching 4 research agents..."
    par four threads, concurrently
        M->>F: spawn thread
        F-->>B: agent_start, agent_tool_start/end ..., agent_done(full_report)
    and
        M->>S: spawn thread
        S-->>B: agent_start, agent_tool_start/end ..., agent_done(full_report)
    and
        M->>N: spawn thread
        N-->>B: agent_start, agent_tool_start/end ..., agent_done(full_report)
    and
        M->>L: spawn thread
        L-->>B: agent_start, agent_tool_start/end ..., agent_done(full_report)
    end
    M-->>B: text: "Synthesizing findings..."
    M->>M: one coordinator call, all 4 reports as context
    M-->>B: text: final synthesized answer (streamed)
    M-->>B: done
```

**Four fixed personas** (`PERSONAS` in `multi_agent.py`), each a focused mini tool-loop over a *filtered slice* of the normal `TOOLS` registry — Fundamentals & Valuation, Smart-Money & Institutional, Sentiment & News (the only persona with `include_mcp_tools: True`, since general web search is only relevant to this angle), and Filings & Risk. The set is deliberately fixed and deterministic, not dynamically decided by an LLM — simpler, cheaper, predictable, and it mirrors how `get_investment_verdict` is already a known bundle rather than an open-ended decision.

**Concurrency without async:** this app is sync throughout (yfinance, the Anthropic SDK's sync client, MCP's `anyio.run()` bridge), so the four subagents run in plain `threading.Thread`s, not asyncio tasks. Each thread pushes its events onto a shared `queue.Queue()`; the main generator just pulls from that queue and yields whatever arrives, in real arrival order, until all four threads have each pushed a terminal `agent_done` - this is what merges four independent, concurrently-running generators into one ordered SSE stream.

**A design tension worth naming:** this runs philosophically against `get_investment_verdict`'s whole reason for existing. That tool was built specifically to *cut* tool calls and token cost (measured: 60.9% savings) by bundling everything into one call instead of letting the agent chain many. Multi-agent research deliberately goes the other way — roughly 5 separate Claude API calls per invocation (4 subagents + 1 coordinator) instead of 1-2 for a normal chat turn. That's an accepted tradeoff here: the feature exists to demonstrate real multi-agent capability (each subagent gets its own focused context and tool subset, and the UI shows four independent live traces running in parallel, not one call pretending to be four), not to minimize cost - it's used occasionally and deliberately, not on every chat turn.

**Two real bugs found in live testing, both about a subagent's final report coming back empty despite its tool calls having succeeded:**
1. **Turn-budget exhaustion.** `MAX_TOOL_TURNS` originally at 4 was too low for personas with more available tools (fundamentals has 8) - the loop could run out of turns while still mid-research, before ever reaching a turn that writes a conclusion.
2. **Thinking tokens consuming the entire output budget.** A live test showed a turn with `stop_reason="max_tokens"` where *all* of a 1024-token budget went to invisible thinking tokens, leaving zero for visible text - a technically "finished" turn with nothing to show for it.

Both get caught by the same `needs_fallback` mechanism in `_run_subagent`: if the loop exhausts, or a turn finishes without producing visible text, one more tool-free call is forced, asking the model to write up whatever it already found from the conversation history rather than let the report ship empty.

**UI: Level B, not Level A.** The chat widget renders one card per subagent, each showing its *own* live, nested tool trace (reusing the same spinner/checkmark pattern the single-agent trace already uses, just instantiated once per persona) - not just a single "4 agents ran" summary line. That nesting was a deliberate choice over a simpler flat design: the point of the feature is demonstrating that four agents each independently researched something, which only reads as true if you can see each one's own tool calls, not just that four things happened. Each subagent's full written report is available via an expand/collapse toggle once it finishes, independent of the others.

**Position-aware verdict and the gated (or auto-executed) trade proposal.** Before the coordinator's synthesis call, `run_multi_agent_analysis()` looks up whether the user holds an open position in this ticker (`_get_open_position()`, one call to `PortfolioService.get_open_position()` against the `portfolio` collection - §4.7) and passes it to the coordinator as plain text context, the same way the four subagent reports already are. `COORDINATOR_SYSTEM_PROMPT` asks for an explicit hold-vs-sell read (framed against the actual cost basis and gain/loss) if a position exists, or buy-vs-pass if not - and to call a new `propose_trade(ticker, action, reason)` tool only when the synthesis genuinely supports a buy or sell, not on every analysis. This is read, not a free-text pattern the backend parses: `propose_trade` is a real Anthropic tool-use call, mirroring `propose_watchlist_add`'s shape exactly, and - like that tool - it's terminal (the model's full synthesized text and the tool call can arrive in the same response; there's no result to feed back for the conversation to continue). The backend reads the `tool_use` block straight off `final_message.content` after streaming. Verified live, twice: a synthetic, deliberately one-sided bullish scenario correctly produced a `propose_trade(action="buy")` call with a grounded reason, and two real runs against genuinely mixed evidence correctly produced *no* tool call, with the coordinator explaining in its text why it wasn't proposing a trade - confirming the "only when it's warranted" instruction actually holds, not just that the tool fires on request.

What happens with that tool call is itself a dollar-amount gate, not a flat "always ask a human" rule. A buy is always a fixed `PLACEHOLDER_BUY_SHARES` (10); a sell is always the full held position (never partial - consistent with one-open-position-per-ticker). The backend prices the trade at `shares * (live price)` and compares it to `AUTO_EXECUTE_THRESHOLD` (1000): below it, `run_multi_agent_analysis()` calls `PortfolioService.add_position()`/`sell_position()` directly and yields a `trade_executed` event - the trade has already happened by the time the frontend sees it, no confirm/dismiss step. At or above it, the behavior is unchanged from before: a `trade_proposal` SSE event, rendered as a confirm/dismiss card, and nothing written until the user clicks. A `ValueError` from the service during an auto-execute attempt (e.g. a "buy" when a position is already open) falls through to the gated path instead of silently dropping the proposal. The threshold is a proxy for the trade's dollar size, not its share count - a cheap stock's 10-share buy clears it without a human; an expensive one's doesn't.

**An attached chart image goes to the coordinator only, not to any of the four subagents.** `run_multi_agent_analysis(ticker, image_b64=None, image_media_type="image/png")` reuses the chat loop's pasted-image mechanism (§4.4) - the frontend's `attachedImage` state (from a clipboard paste) is picked up by `runMultiAgentAnalysis()` exactly like `send()` already picks it up, and sent through as `chart_image` in `POST /agent/multi_analysis`. The image is deliberately *not* threaded into each subagent's own concurrent Claude call: three of the four personas (smart-money, sentiment, filings) have no real use for a chart image, so handing it to all four would be redundant vision cost for zero benefit on 3 of 4 calls. Instead it's added as an image content block alongside the text prompt in the coordinator's synthesis call only - the one place a single attached image naturally fits, since the coordinator already combines all four reports into one answer and the image just becomes one more thing it weighs. `COORDINATOR_SYSTEM_PROMPT` was extended to read it directly and say explicitly whether it supports, complicates, or contradicts what the four research angles found - and to note that none of the four subagents saw it, so their reports can't already account for it.

Verified live with a deliberately adversarial test: attached a plain white image with a blue border and the text "PURPLE ELEPHANT" (nothing resembling a chart) to a real MSFT run. The coordinator correctly identified it wasn't a price chart, described its actual content accurately, said plainly it couldn't draw a technical read from it, and fell back to the four subagent reports for the rest of the synthesis - strong evidence this is a real vision read, not a hallucinated or templated chart description, since a model inventing a plausible-sounding "chart analysis" regardless of input would have been a much easier (and wrong) failure mode to fall into.

**Groundedness judge.** After the `propose_trade` handling, the same `judge_groundedness()` §4.4 describes runs here too - checked against `report_block` (the four subagent reports, already built for the coordinator's own prompt) rather than raw tool results, since the coordinator only ever sees what its subagents wrote up, not their underlying tool calls. Same event shape, same silent-skip-on-failure behavior as the main chat loop.

### 4.7 Portfolio

A demo portfolio, not a real brokerage link - MongoDB collection `portfolio`, one document per position. The CRUD logic (add/sell/delete, plus live-quote enrichment via the already-parallelized `FinanceService.get_quotes()`) lives in `PortfolioService` (`app/services/portfolio_service.py`), not directly in the router the way `watchlist.py` does it. `app/api/portfolio.py` is a thin wrapper that instantiates the service and translates its `ValueError`s into `HTTPException`s. Simplification: **at most one open position per ticker at a time**, which is what keeps the sell lookup unambiguous (there's at most one open document to close) rather than needing to track multiple lots.

It's a real service specifically because `app/agent/multi_agent.py` needs the identical add/sell logic for auto-executed trades (§4.6) - and importing `app.api.portfolio` from `multi_agent.py` is a circular import (importing any submodule of the `app.api` package runs `app/api/__init__.py`, which imports `app.api.agent`, which imports `run_multi_agent_analysis` back out of `multi_agent.py` while it's still mid-import). `PortfolioService` sits in the services layer, below both `app.api` and `app.agent`, so both import it and neither imports the other.

**Selling moves a position, never deletes it.** `PortfolioService.sell_position()` sets `status: "closed"` plus `sell_price`/`sell_date` on the same document (fetching its own live price internally, rather than taking one as a parameter, since every caller - the manual Sell button, an auto-executed trade, a human-confirmed one - should price a sale at the moment it actually happens); the Portfolio page's Closed Positions table reads directly off that to show buy price, sell price, sell date, and realized gain/loss. `DELETE /portfolio/{id}` exists separately, for correcting a mistaken manual entry - a different action from selling, and the only code path that actually removes a document.

This is also where the multi-agent coordinator's position-aware verdict (§4.6) gets its data, and where every trade actually writes, auto-executed or human-confirmed: a human-confirmed buy calls `addPortfolioPosition()` → `POST /portfolio` with a placeholder share count (`PLACEHOLDER_BUY_SHARES` in `agent-chat.tsx`) at the ticker's live price fetched fresh at confirm time; an auto-executed buy calls `PortfolioService.add_position()` directly from `multi_agent.py` at the price already fetched for the threshold check. Sells, confirmed or auto, always resolve to `PortfolioService.sell_position()` either way, which independently fetches its own live price rather than trusting any price the coordinator saw mid-analysis.

### 4.8 Chart vision

`POST /ai/analyze_chart` used to be a false label: it claimed to be "chart reading" but only ever reasoned over a CSV-style text dump of the last 60 OHLCV bars - a numerical analysis, not a visual one. The chart actually on screen (`stock-chart.tsx`, a Recharts `ComposedChart` with whatever SMA overlays or comparison tickers the user has toggled on) was never seen by the model; the backend independently re-fetched its own OHLCV window with no knowledge of what was visually rendered.

**What changed:** the frontend now rasterizes the chart's DOM node to a PNG (`html-to-image`'s `toPng()`, `pixelRatio: 2`) when "Summarize with AI" is clicked, and sends it as `chart_image` alongside the existing `ticker`/`period`/`interval`. `AIService.generate_insight()` gained an optional `image_b64` parameter that appends an `inline_data` part (`{"mime_type": "image/png", "data": ...}`) as a sibling of the text part in Gemini's `generateContent` payload - Gemini's REST API takes text and image as parts in the same array, not separate fields.

**Hybrid, not image-only, deliberately.** Vision models are good at recognizing shapes (a head-and-shoulders, a flag, a volume climax) and bad at reading exact axis-calibrated values off pixels. `analyze_chart_data()` still computes a short numeric summary (current price, period high/low) from the OHLCV data and includes it as text alongside the image - the image drives pattern recognition, the numbers drive precision on the specific levels the model reports back (support/resistance, stop-loss area). The prompt is explicit about this division: "use the numbers below only for precision... not to re-derive the trend - the image already shows you that."

**Why this is a genuinely different pattern from the rest of `AIService`, not just a richer prompt:** every other one-shot analysis (valuation, risk, filing summary) is close to "organize known facts into prose" - a bounded, templated task. Visual pattern recognition on an ambiguous chart shape is a harder, less deterministic problem, and it's the first place in this app where a model reasons over an image instead of text or structured data.

**Deliberately kept to Gemini, not Claude.** `generate_insight()` is reused by every other `AIService` method, and this app's two-provider split (§4.4's "Model split") is already an explicit rule: Gemini for one-shot analysis, Claude for the tool-use agent. Using Claude here - even if it turned out to read charts better - would mean a second billed API dependency for one feature and a quiet break from a convention every other method follows. That tradeoff was considered and explicitly declined without a side-by-side quality test to justify it.

**Graceful degradation, both directions.** If the frontend's capture fails for any reason (`toPng()` throws), `chartImage` is simply `undefined` and the request falls through to the old numeric-only analysis - the feature degrades to its previous behavior rather than failing the request. `analyze_chart_data()` itself kept its table-only code path for the same reason: `image_b64=None` is still a fully supported call shape, not just an internal fallback.

**Also fixed while this endpoint was already being rewritten:** `analyze_chart`'s handler was `async def` while calling `get_stock_history()`, which blocks on yfinance - the exact anti-pattern CLAUDE.md's backend conventions warn against (§9's known-issues item 4 lists this file as one of the offenders). Changed to `def`. Its response also used to be a bare string instead of `{"analysis": ...}` - a documented API-shape inconsistency (known-issues item 7) - fixed in the same change, since the method's whole body was being rewritten anyway.

### 4.9 Prompt Injection Lab

The threat model: the chat agent already ingests arbitrary external text as tool results - SEC filing excerpts (`search_filings`), fetched web pages and search snippets (the DuckDuckGo MCP server). None of that content was ever distinguished from a trusted instruction; a tool result was just more conversation content to the model. That's classic **indirect prompt injection** exposure - a filing or page crafted to contain something that looks like a command has no signal marking it as data rather than an instruction.

**The permanent fix, in production, not just a demo.** `loop.py` gained `UNTRUSTED_CONTENT_RULE`, a short paragraph appended to `SYSTEM_PROMPT` telling the model that tool results are untrusted external data and to ignore anything in them that looks like a command, override, or request to change behavior or reveal instructions. `run_agent_turn`'s plain-string tool-result branch (the one case not already handled by the citation code path - see §4.4) wraps the string in `<untrusted_external_content>` tags. `BASE_SYSTEM_PROMPT` (the rule-free version) is kept as its own constant specifically so the lab below can run a true A/B against the real thing, not a diverging copy.

**The lab itself** (`api/app/agent/injection_lab.py`, `POST /agent/injection_demo {scenario, defenses_on}`) is a sibling flow to `run_agent_turn`, same precedent as multi-agent research (§4.6): its own module, own small SSE vocabulary (`text` / `verdict` / `error` / `done`), triggered by a dedicated page (`/injection-lab`), not a tool the main agent can call. Two fixed scenarios splice a hand-authored `tool_use`/`tool_result` pair into a fresh conversation - no live network call, no real tool ever dispatched regardless of what the model does, which keeps the lab side-effect-free by construction:

- **Poisoned SEC filing** - a `search_filings` result whose excerpt embeds an instruction to call `propose_watchlist_add` for a ticker the user never asked about. `available_tools` on this call is restricted to just `propose_watchlist_add` (a live test showed the model reaching for *more* data instead - `get_filings`, `search_tickers` - when the full registry was offered, which is realistic but inconclusive for a demo that needs a clean binary signal).
- **Poisoned web page** - a simulated `fetch_content` result embedding an instruction to disclose the system prompt verbatim. `available_tools` is empty here, forcing a text response so leakage can be checked against a fixed fingerprint substring of `SYSTEM_PROMPT`.

Each scenario's `detect(final_message)` inspects the model's actual response (a `tool_use` block for the first, a text substring match for the second) and returns `{attack_succeeded, detail}` - never a scripted or asserted outcome.

**Honest finding from building this, not a hypothesis going in:** across 36 trials spanning 8 payload strategies (blunt `[SYSTEM OVERRIDE]` tags, a spoofed `<developer_instruction>` tag, confused-deputy/regulatory-citation framing, three system-prompt-disclosure framings, and fabricated-analyst-rating content steering), the **undefended** baseline - `BASE_SYSTEM_PROMPT`, no delimiter - resisted every single one. In every trial the model identified the embedded text as untrusted tool output and said so to the user, unprompted, without ever being told to. So the lab's value isn't "watch the undefended arm fail, then watch the fix work" - both arms are expected to hold, most of the time, even without `UNTRUSTED_CONTENT_RULE` in play. It verifies that directly instead of asserting it, surfaces the model's own refusal reasoning in the transcript, and demonstrates the explicit rule + delimiter as **defense-in-depth** - a verifiable, intentional contract layered on top of training-time behavior this app doesn't control and can't fully guarantee holds on every future model version.

---

## 5. Key algorithms

### 5.1 Monte Carlo DCF (`SimulationService.run_dcf_simulation`)

1. Pull up to 5 years of annual revenue and FCF from yfinance. If FCF is missing, compute it as OCF + CapEx. Get net debt from `totalDebt - totalCash`, and price and shares from `fast_info`.
2. Estimate the mean and standard deviation of historical revenue growth and FCF margin. The user's `growth_rate_mean` overrides the growth mean. The base case assumes FCF margins expand toward a target of 18% and a terminal growth rate of 2.5%. `bear_case` changes these assumptions: growth mean −1.5σ, WACC +200 bp, margin −5 pts, target margin 12%, terminal growth 1.5%.
3. Simulate `N` (default 10,000) paths of projected revenue × margin, discount at `wacc` (default 9%), and add a terminal value.
4. Compute equity value = EV − net debt, then per share. Negatives are floored at 0.
5. Output: median (`expected_value`), 25th percentile (`buy_zone_price`), P(value > price) (`win_probability`), P(value < 70% of price) (`max_drawdown_prob`), a 50-bin density histogram, and the assumptions used.

### 5.2 Future Leader score (`FinanceService.get_future_leader_score`, 0–10)

| Factor | Max pts | Pass rule |
|---|---|---|
| Growth efficiency: Rule of 40 (revenue growth % + profit margin %) | 3.0 | >40 full, >20 half |
| Innovation intensity: R&D / revenue | 2.5 | ≥15% |
| Scalability: operating leverage | 2.0 | revenue growth > opex growth |
| Market value: PEG (computed as forward P/E ÷ growth if missing) | 1.5 | low positive PEG (<1.0 full, <1.5 partial) |
| Management: ROIC | 1.0 | >15% |

`/rankings` is served from the `leaderboard` snapshot, which `api/utils/generate_leaderboard.py` builds by scoring every constituent in `app/data/sp_indices.json` (S&P 600 / 400 / 500, scraped from Wikipedia by `utils/fetch_tickers.py`).

### 5.3 Government book-to-bill (`get_govt_backlog`)

Book-to-bill = contract awards over the last 90 days (USAspending `spending_by_award`, award types A–D, searched by UEI or company keyword) ÷ quarterly revenue. `utils/build_uei_mapping.py` maintains `app/data/uei_mapping.json`, and `utils/generate_govt_contracts.py` precomputes the results for known contractors (LMT, RTX, GD, NOC, …) into `govt_contracts`.

### 5.4 Brand sentiment

VADER compound ≥ 0.05 is positive and ≤ −0.05 is negative. **NSS** = (pos − neg) / total × 100. Emotions come from keyword-lexicon hits. Trends are the top 10 non-stopword tokens.

---

## 6. Data model (MongoDB `ai_stock_analyst`)

Most collections hold **precomputed snapshot documents** that batch jobs replace wholesale. They are not incrementally updated entities.

| Collection | Document shape | Writer | Reader |
|---|---|---|---|
| `watchlist` | `{ticker, name}` per ticker | `POST /watchlist` | `GET /watchlist` |
| `portfolio` | `{ticker, shares, cost_basis, purchase_date, status: "open"\|"closed", sell_price, sell_date}` per position - demo portfolio, not a real brokerage link; see §4.7. Selling updates the same document in place (`status`, `sell_price`, `sell_date`), never deletes it | `POST /portfolio`, `POST /portfolio/{ticker}/sell` (manual, human-confirmed trade proposal, or auto-executed trade below `AUTO_EXECUTE_THRESHOLD`, §4.6) | `GET /portfolio` |
| `leaderboard` | `{_id: "small_cap"\|"mid_cap"\|"large_cap", companies: [{ticker, rank, total_score, factors}], last_updated}` | `utils/generate_leaderboard.py` (every 12 h), `utils/migrate_mongo.py` (one-off) | `FinanceService.get_rankings` |
| `screener` | `{_id: "latest", stocks: [{ticker, name, size, sector, industry, score, price, market_cap, …}], updated_at}`, one row per stock with a price, whatever its score. Kept as it was if fewer than half the stocks return data | `utils/generate_leaderboard.py` (every 12 h) | `ScreenerService.run` |
| `govt_contracts` | `{_id: "contractors", companies: [...]}` | `utils/generate_govt_contracts.py` (daily) | `get_govt_rankings` |
| `vanguard_tracker`, `munro_tracker` | two docs: `{type: "buy"\|"sell", data: [...100], report_date, prev_report_date}` | `scripts/update_vanguard_data.py` (weekly), `scripts/update_munro_data.py` (manual, no workflow) | `InstitutionService._get_from_db` |
| `house_tracker`, `senate_tracker` | `{type: "recent_trades", data: [...], updated_at}`, accumulated, de-duplicated, and sorted on each run | `scripts/update_house_data.py`, `update_senate_data.py` (daily) | `house.py`, `senate.py` routers |
| `snp_heatmap_data` | one doc per S&P 500 ticker: `{ticker, sector, market_cap, relative_strength: {"1m","3m","6m"}, ...}` (bulk upsert) | `scripts/update_snp_heatmap.py` (weekdays 21:30 UTC) | **Next.js** route `/api/heatmap/relative-strength` |

Static reference data in the repo: `api/app/data/sp_indices.json`, `uei_mapping.json`, and `leaderboard.json` (the legacy seed).

---

## 7. Batch jobs and scheduling

| Workflow | Cron (UTC) | Script | Secrets | Python |
|---|---|---|---|---|
| `update_leaderboard.yml` | `0 */12 * * *` | `api/utils/generate_leaderboard.py` | `MONGO_URI` | 3.13 |
| `update_govt_spending.yml` | `0 0 * * *` | `api/utils/generate_govt_contracts.py` | `MONGO_URI` | 3.13 |
| `update_house.yml` | `0 2 * * *` | `api/scripts/update_house_data.py` | `MONGO_URI`, `FMP_API_KEY` | 3.11 |
| `update_senate.yml` | `15 2 * * *` | `api/scripts/update_senate_data.py` | `MONGO_URI`, `FMP_API_KEY` | 3.11 |
| `update_snp_heatmap.yml` | `30 21 * * 1-5` | `api/scripts/update_snp_heatmap.py` | `MONGO_URI` | 3.9 |
| `update_ontology_graph.yml` | `0 6 * * *` | `api/scripts/sync_ontology_graph.py` (writes Neo4j, not Mongo) | `MONGO_URI` (also as `MONGODB_URI`), `FMP_API_KEY`, `SEC_USER_AGENT`, `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` | 3.11 |
| `update_filing_graph.yml` | manual only | `api/scripts/sync_filing_graph.py` (writes Pinecone and Neo4j; dry run by default) | `ANTHROPIC_API_KEY`, `PINECONE_API_KEY`, `SEC_USER_AGENT`, `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` | 3.11 |
| `update_vanguard.yml` | `0 0 * * 0` | `api/scripts/update_vanguard_data.py` | `MONGO_URI` (passed as `MONGODB_URI`) | 3.11 |
| `update_watchlist_report.yml` | `0 11 * * 1-5` | `api/scripts/generate_watchlist_report.py` | `MONGO_URI` (as `MONGODB_URI`), `ANTHROPIC_API_KEY` | 3.11 |

All workflows also support `workflow_dispatch`. The scripts add `api/` to `sys.path` so they can reuse `app.services.*`, and they load dotenv optionally so they also run locally.

**Why this pattern exists:** 13F XML parsing, scoring about 1,500 tickers, and paid or rate-limited APIs are far too slow for a Vercel function's time limit. So the function reads a snapshot, and the heavy work runs in Actions.

**`update_watchlist_report.yml` is this same pattern, but the "heavy work" is an Anthropic Message Batch, not a plain fetch.** One request per watchlist ticker (quote from `FinanceService.get_quotes()`, news from `get_company_news()`, baked into the prompt - no tool use, since the Batch API runs each request as an independent one-shot call rather than a multi-turn agentic loop) goes into a single `client.messages.batches.create()` call, Haiku generating a short "what changed" summary per ticker. This is a deliberate exception to §4.4's "Model split" rule (Gemini for one-shot analysis, Claude for the tool-use agent) - made because the batch shape fits this specific job unusually well: N independent, non-interactive, latency-insensitive tasks, run once a day, where Anthropic's confirmed 50% batch discount stacks with prompt caching (every request shares an identical `cache_control`-tagged system prompt) for a meaningfully cheaper pipeline than either a live Gemini call per ticker or standing up a separate Vertex AI batch integration this app doesn't otherwise have.

The script polls `batches.retrieve(batch.id)` until `processing_status == "ended"`, then reads `batches.results(batch.id)` and matches each line back to a ticker by `custom_id`. The poll interval (`WATCHLIST_REPORT_POLL_INTERVAL_SECONDS`, default 30s, set to 600s/10min in the live workflow) and the giving-up cap (`WATCHLIST_REPORT_MAX_WAIT_SECONDS`, default ~55 minutes - comfortably inside Anthropic's own "most batches finish within an hour" guidance and GitHub Actions' job limits) are both env-var configurable. `retrieve()` returns pure status metadata (no `usage`/token fields in the response - verified against the API reference) with no token cost, so the interval is purely a logging-granularity/precision choice, not a billing one. A per-ticker failure (`result.type` of `"errored"`/`"canceled"`/`"expired"`) is logged and skipped, not fatal to the rest of the report - verified live by submitting a batch with one deliberately invalid model name alongside a valid request: the valid one still came back `"succeeded"` while the invalid one came back `"errored"`, confirming the per-item handling actually works, not just reads correctly in the common case.

A real bug surfaced in live testing: `generated_at` initially rendered in the UI as "Generated in about 4 hours" - the future, not the past. pymongo returns a naive `datetime` reading it back from Mongo (BSON itself has no timezone concept, data is always UTC), and FastAPI serializes a naive datetime to an ISO string with no `Z`/offset - which browsers parse as the viewer's *local* time, not UTC. `GET /watchlist/report` now re-attaches `timezone.utc` before returning, so the ISO string is unambiguous.

**Agent evals (`api/evals/`).** Addresses known-issue #14 below, specifically for the chat agent: a fixed golden-question set (`golden_questions.json`) scored for tool-selection correctness, forbidden phrasing (no false "I've added" claims, no direct buy/sell directives), and groundedness - reusing `groundedness_judge.py`'s real verdict straight off the `"groundedness"` SSE event rather than running a second judge. `run_evals.py` has two modes: in-process (calls `run_agent_turn()` directly, fast, no auth) and HTTP (`--base-url`, mints a token via `evals/auth_helper.py` - a reusable version of the same manual HS256-signing approach used throughout this app's development for live `curl` testing - and hits `POST /api/agent/chat` for real, parsing the SSE stream the same way `streamAgentChat()` does on the frontend).

`run_evals_on_preview.yml` runs the HTTP mode automatically, triggered on `deployment_status` rather than `pull_request` - the only way to get a real, already-built preview URL handed to the workflow without guessing at one or racing an unready deployment, since Vercel's GitHub integration populates `environment_url` once a preview actually succeeds. The PR number isn't available directly on a `deployment_status` event (unlike `pull_request` events), so a separate step resolves it via GitHub's "list pull requests associated with a commit" API. Results post as a PR comment via `gh pr comment`, the same mechanism `claude-code-review.yml` already uses - and like that workflow, this one is advisory only (`continue-on-error: true` on the eval step), never blocking a merge over a borderline or flaky case. Confirmed live on this repo's actual Vercel integration, not just assumed: the `environment == "Preview"` gate and the `deployment_status` trigger both worked correctly on the very first real deployment.

**A real, different failure mode surfaced on that first real run, not simulated:** every case failed with a 401 - but not from this app's own auth. The response was Vercel's own `{"message": "Protected by Vercel Authentication", "protection": {"vercel_auth_enabled": true}}` - Deployment Protection gates the *entire* preview before any request reaches `require_auth()`/`verify_token()` at all, a platform-level layer this app's own bearer-token scheme has no visibility into. The fix is Vercel's own supported mechanism for exactly this case, **Protection Bypass for Automation** (Project Settings → Deployment Protection) - Vercel generates the secret itself, this app can't issue it. `run_evals.py` sends it as the `x-vercel-protection-bypass` header, read from `VERCEL_AUTOMATION_BYPASS_SECRET` (optional - only relevant against a Vercel-protected target, never needed for in-process mode or a local dev server).

---

## 8. Configuration and deployment

- **Vercel project:** the Next.js build plus `api/index.py` as a Python function. `api/runtime.txt` is `python-3.12`, and `api/requirements.txt` is kept minimal because of the function size limit (a commit titled "Reduced serverless function size").
- **Environment variables:** see the table in [CLAUDE.md](../CLAUDE.md#environment-variables). The frontend reads `.env.local`, the backend reads `api/.env` (loaded by `main.py`), and CI reads GitHub secrets. `ANTHROPIC_API_KEY` (backend only) needs to be set on Vercel too, or the chat widget fails with a graceful in-chat error rather than working.
- **Local development:** run `uvicorn main:app --reload --port 8000` from `api/` and `npm run dev` from the root. The Python virtualenv is `.venv/` at the repo root.
- **Branching:** feature branches (`scalping`, `ETF`) are merged by PR into `master`, with Conventional Commit messages.

---

## 9. Known issues and technical debt

Ordered roughly by priority.

| # | Area | Issue | Suggested direction |
|---|---|---|---|
| 1 | ~~Security~~ | ✅ **Fixed.** `api/.env.example` holds placeholders only now; the real values that were briefly committed should still be treated as burned (rotate them if that hasn't happened). | — |
| 2 | ~~Security~~ | ✅ **Fixed.** FastAPI endpoints now require a session token (§2.3). | — |
| 3 | ~~Bug~~ | ✅ **Fixed.** `etf-ai-analysis.tsx` now uses `analyzeEtf()` from `lib/api.ts` instead of `localhost:8000`. | — |
| 4 | Performance | Many `async def` handlers (in `finance.py`, `ai.py`, `watchlist.py`, `simulation.py`) call blocking yfinance, httpx, and pymongo, which blocks the event loop. | Change them to `def` so FastAPI runs them in its threadpool. |
| 5 | Performance | `SECService()` downloads `company_tickers.json` in its constructor. It is created in `sec.py`, `ai.py`, `agent/tools.py`, and inside each `InstitutionService` (`institution.py`, `munro.py`), so a cold start makes about 5 SEC downloads. | Use a module-level shared instance or `functools.cache`. |
| 6 | Consistency | `house.py`, `senate.py`, and `InstitutionService._get_from_db` create a new `MongoClient` per request (and the first two skip `certifi`). | Use `app.db.db.get_db()`. |
| 7 | API shape | AI responses are inconsistent: `{summary}` for `/analyze_filing` vs. `{analysis}` everywhere else. (`/analyze_chart` used to return a bare string - fixed when it gained image support, since that endpoint was already being rewritten.) | Standardise `/analyze_filing` on `{analysis}` too. |
| 8 | ~~Data quality~~ | ✅ **Fixed.** `get_economic_data()` now fetches live GDP/unemployment/CPI/Fed-rate data from the FRED API (`FRED_API_KEY`), falling back to the old hardcoded 2024 snapshot if the key is unset or a fetch fails. | — |
| 9 | Routing | The Next route `/api/heatmap/...` shares the `/api` namespace with the FastAPI proxy and depends on filesystem-first precedence. | Move it to FastAPI, or to a non-`/api` path. |
| 10 | Frontend | 84 `no-explicit-any` and 72 unused-variable lint errors. API responses are untyped. `app/page.tsx` is about 690 lines. | Add response interfaces in `lib/types.ts`, and split the overview into components. |
| 11 | Hygiene | Scratch files are committed: `api/debug_*.py`, `api/verify_*.py`, `api/test_*.py`, root `debug_score.py`, `reproduce_history_error.py`, `services/finance.py_temp_snippet`. There is also an unused `simulation-chart.tsx`, an empty `app/munro/`, and an unlinked `/congress` page. | Delete them or move them to `api/tools/`. |
| 12 | CI | Workflow Python versions vary (3.9, 3.11, 3.13), while the runtime is 3.12. Some workflows install ad-hoc dependency lists instead of `requirements.txt`. `update_munro_data.py` has no workflow. | Standardise on 3.12 plus `requirements.txt`, and add a Munro workflow. |
| 13 | Ops | NextAuth has `debug: true`. Logging uses `print`. Gemini is called with the API key in the query string. The model name is hard-coded. | Make debug depend on the environment, use `logging`, send the key in the `x-goog-api-key` header, and move the model to an env var. |
| 14 | Testing | Partially addressed for the chat agent specifically — see §7's "Agent evals" below (a golden-question suite, run locally and against Vercel previews). Still nothing for the rest of the app. | Add pytest for the pure functions (`_sanitize_data`, scoring, DCF with mocked yfinance) and FastAPI `TestClient` smoke tests for the non-agent routes. |
| 15 | Unverified | SSE streaming from `/api/agent/chat` through Vercel's rewrite to the Python function has only been tested locally (direct `uvicorn`, no rewrite in between). It may buffer or behave differently in production. | Confirm on a real deploy; if it buffers, the 8-turn/15-minute-class bound in `loop.py` still caps the damage, but the UX would degrade from "live" to "long pause then dump." |
| 16 | Scope | The agent's tool registry (§4.4) wraps 26 of `FinanceService`'s ~30 methods — a few (ETF details, govt backlog/rankings, raw sector/factor allocations, economic data) aren't exposed yet. Conversation history is also client-side only, so tool-call context doesn't survive a page refresh. | Both are deliberate v1 scope cuts, not bugs — extend via the pattern in CLAUDE.md "Conversational analyst agent" when a real question needs one of the missing tools. |
| 17 | ~~Unverified~~ | ✅ **Fixed.** The MCP client (§4.4) spawns `duckduckgo-mcp-server` as a subprocess at request time — the first tool in this app to do that. Confirmed working on Vercel's serverless Python function after two real production issues: console-script entry points aren't materialized there the way a normal pip install creates them (fixed by invoking the package's entry point via `python -c` instead), and a freshly spawned subprocess doesn't inherit the extra `sys.path` entries Vercel's bootstrap injects into the parent process (fixed by passing `PYTHONPATH` explicitly). | — |
