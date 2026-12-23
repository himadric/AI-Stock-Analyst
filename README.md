# AI Analyst

AI-powered stock and ETF research dashboard.

## Demo

[Watch the full playlist on YouTube](https://www.youtube.com/playlist?list=PLYjBru27ycng)

**Full walkthrough**

[![Watch the AI Analyst demo on YouTube](docs/media/demo-thumbnail.png)](https://youtu.be/b412Drb1zYM)

*Click the image to watch the 7-minute walkthrough on YouTube. To open it in a new tab, Ctrl-click it (Windows/Linux) or ⌘-click it (Mac).*

**Stock Analyst Assistant (chat agent)**

[![Watch the Stock Analyst Assistant demo on YouTube](docs/media/chat-demo-thumbnail.png)](https://youtu.be/rlcHrS3WdBg)

*Click the image to watch the chat assistant research a ticker and answer questions, live, on YouTube.*

**RAG over SEC filings**

[![Watch the RAG demo on YouTube](docs/media/rag-demo-thumbnail.png)](https://youtu.be/0DaXzz-paNE)

*Click the image to watch semantic search across SEC filings in action — indexing a filing and the chat agent searching it — on YouTube.*

**Investment verdict (Buy / Hold / Sell)**

[![Watch the investment verdict demo on YouTube](docs/media/verdict-demo-thumbnail.png)](https://youtu.be/JJ7ZjgA9amc)

*Click the image to watch the chat assistant weigh fundamentals, analyst ratings, smart-money activity, and sentiment into one verdict — on YouTube.*

**MCP integration (dynamic tool discovery)**

[![Watch the MCP integration demo on YouTube](docs/media/mcp-demo-thumbnail.png)](https://youtu.be/15DC-Cexlek)

*Click the image to watch the chat assistant use a connected MCP server's tools — discovered dynamically, not hand-wired — to chain a web search and a page fetch on its own and answer a live Fed-rate question, on YouTube.*

**Multi-agent stock research**

[![Watch the multi-agent research demo on YouTube](docs/media/multi-agent-demo-thumbnail.png)](https://youtu.be/3CLZooMyi1I)

*Click the image to watch four specialist agents — fundamentals, smart-money, sentiment, filings — research the same ticker independently and concurrently, live, then get synthesized into one answer by a coordinator agent, on YouTube.*

**Skills (on-demand playbooks)**

[![Watch the Skills demo on YouTube](docs/media/skills-demo-thumbnail.png)](https://youtu.be/XidEiU_zf9I)

*Click the image to watch the chat assistant pull in a step-by-step playbook — a filing red-flags checklist — only when a question actually calls for it, then follow it one checklist item at a time, on YouTube.*

**AI Multimodal Demo**

[![Watch the AI Multimodal demo on YouTube](docs/media/multimodal-demo-thumbnail.png)](https://youtu.be/iLSzacFndAo)

*Click the image to watch a multimodal agent take more than one kind of input and combine them to answer a question — here, a chart screenshot plus a text prompt asking for a trend analysis — on YouTube.*

**AI Citation Demo**

[![Watch the AI Citation demo on YouTube](docs/media/citation-demo-thumbnail.png)](https://youtu.be/f6gaLyAR5UE)

*Click the image to watch citations from RAG over SEC filings, and from an MCP-powered web search, show exactly which documents an answer came from — a signal the model isn't hallucinating — on YouTube.*

**AI Prompt Caching Demo**

[![Watch the AI Prompt Caching demo on YouTube](docs/media/prompt-caching-demo-thumbnail.png)](https://youtu.be/0bY0Sh3cNdg)

*Click the image to watch prompt caching in action — the first call creates the cache, every call after reads the same system prompt and tool definitions back at a fraction of the cost and latency — on YouTube.*

**AI Prompt Injection Demo**

[![Watch the AI Prompt Injection demo on YouTube](docs/media/prompt-injection-demo-thumbnail.png)](https://youtu.be/hgX2n09o5rE)

*Click the image to watch a side-by-side test of poisoned tool content — a filing excerpt and a fetched webpage, each trying to hijack the agent — undefended and defended, to see whether the model can tell untrusted data apart from real instructions — on YouTube.*

**AI LLM-as-Judge Demo**

[![Watch the AI LLM-as-Judge demo on YouTube](docs/media/llm-judge-demo-thumbnail.png)](https://youtu.be/HVJ4xU9G1Lg)

*Click the image to watch a cheaper judge model check a more expensive model's answer against the raw tool data behind it, returning a confidence score and any specific claims it can't verify — on YouTube.*

**AI Reflection Demo**

[![Watch the AI Reflection demo on YouTube](docs/media/reflection-demo-thumbnail.png)](https://youtu.be/TrOuZ1LkQe4)

*Click the image to watch the Reflection pattern catch its own incomplete answer — the same model reviews its draft, decides the token/tool-turn limits cut it off too early, and revises it — on YouTube.*

**AI Context Compaction Demo**

[![Watch the AI Context Compaction demo on YouTube](docs/media/context-compaction-demo-thumbnail.png)](https://youtu.be/0EY5pm0ofls)

*Click the image to watch a long conversation get summarized into a compact set of facts once it passes a message threshold, and see the chat agent still recall a fact from the summarized — not verbatim — portion — on YouTube.*

## About

AI Analyst puts fundamental data, market data and AI-written analysis for a stock or ETF on one dashboard. Search for a ticker to see its key metrics, quarterly financial statements, price charts with technical indicators, analyst forecasts and ownership. You can also run a Monte Carlo DCF valuation, or have Google Gemini summarize SEC filings, flag valuation and risk red flags, and read price charts and macro conditions. A **Stock Analyst Assistant** — a chat bubble in the bottom-right corner of every page (Claude, with real tool access to this app's data) — answers open-ended questions, showing its work as it looks things up. It can search across a ticker's SEC filings semantically, not just read one you point it at, and can suggest watchlist additions, but only ever adds one with your explicit confirmation.

Beyond single stocks, the app tracks the wider market too — see the full breakdown in [Features](#features) below.

**Built with:** Next.js, React, TypeScript, Tailwind CSS and shadcn/ui on the frontend; Python FastAPI on the backend. Data comes from Yahoo Finance, SEC EDGAR, USAspending.gov and Financial Modeling Prep. Google Gemini writes the AI analysis, MongoDB stores precomputed data, and the app is deployed on Vercel.

Every pull request also gets an automated, advisory-only code review from Claude Code (`.github/workflows/claude-code-review.yml`); see the "Code review checklist" it follows in [CLAUDE.md](CLAUDE.md).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for how it's built and [CLAUDE.md](CLAUDE.md) for development conventions.

## Features

### Per-stock research

- **Overview** — company profile and key metrics (with plain-English tooltips), a financial performance chart, the Future Leader score, recent SEC filings (open, AI-summarize, or upload for the chat assistant's search and relationship graph), recent news with AI sentiment, peer comparison, and AI valuation/risk red-flag analysis. Add the ticker to your watchlist from here.
- **Financials** — quarterly income statement, balance sheet, cash flow, and derived ratios.
- **Chart** — price history with period/interval controls, SMA overlays, ticker comparisons, and an AI read on trend/support/resistance. The AI actually looks at the rendered chart image — indicators and comparisons included — not just a table of the underlying numbers.
- **Simulation** — a Monte Carlo DCF valuation: thousands of simulated paths from historical growth/margin volatility, with adjustable WACC, a growth override, and a bear-case toggle.
- **Forecast** — analyst price targets, consensus rating, and recent upgrades/downgrades.
- **Ownership** — the insider/institution/public split, top institutional holders, and recent insider transactions.
- **Brand Sentiment** — sentiment scored from news and YouTube reviews (VADER), with a net sentiment score, pos/neu/neg breakdown, emotion tags, and trending keywords.
- **ETF Analysis** — holdings, sector weightings, and an AI "Quality Core" assessment for a 10-year horizon.
- **Watchlist** — your saved tickers with live price and day change, plus a daily AI digest: once a day, before market open, a short "what changed, anything notable" summary is generated per ticker from that day's price move and headlines. Built on Anthropic's Message Batches API (one batched request per ticker, run overnight) rather than a live call per ticker — a deliberate choice for a job that's inherently non-interactive, where the 50% batch discount and prompt caching stack for a meaningfully cheaper pipeline than generating each summary synchronously.
- **Portfolio** — a demo portfolio (not a real brokerage link): open positions with live gain/loss against your cost basis, and closed positions showing buy price, sell price, and realized gain/loss (selling moves a position here, it's never deleted).

### Stock Analyst Assistant (AI chat)

A chat bubble in the bottom-right corner of every page, backed by a tool-calling Claude agent with real-time access to this app's data — not a canned chatbot. It shows its work live as a collapsible trace (which tools it called, in order) while it researches, then gives its answer. Capabilities include:

- Pulling any of the data above — fundamentals, financials, ownership, forecasts, peer comparisons, the Future Leader score, brand sentiment, and the DCF simulation — for any ticker, on request.
- **Semantic search across a ticker's SEC filings** (RAG, via Pinecone) — "find mentions of margin pressure across everything ONON has filed" — not just reading one filing you point it at. Filings index automatically the first time they're needed, or you can index one ahead of time with the upload button on the Overview page. Answers built from a filing search come with real, verifiable citations — a "Sources" list under the answer, each one a link to the exact filing the claim came from, not just the model's own say-so.
- **Company relationships from SEC filings** (GraphRAG, via Neo4j and Pinecone) — "who supplies Nvidia, and which customers does it depend on?" Answers cite the filing passages behind each link, and a small graph of the links appears in the chat. See [how the filing graph works](#how-the-filing-graph-works).
- **Smart-money convergence** — scans Congress trades, Vanguard's and Munro Partners' latest 13F filings, and sector performance together, and flags tickers where multiple independent sources agree on the same direction.
- **A full investment verdict** — one request bundles fundamentals, the earnings trend, analyst ratings, the Future Leader score, smart-money activity, and sentiment into a single Buy/Hold/Sell judgment with reasoning (the DCF simulation stays a separate, explicit request, since it's much slower).
- **Web search** — for anything the data above doesn't cover (breaking news, current macro/Fed questions), it can search the web and read full pages, via a free [DuckDuckGo MCP server](https://github.com/nickclyde/duckduckgo-mcp-server) it runs as its own process over the Model Context Protocol. These tools aren't hand-wired into the app — the agent asks the MCP server what it currently exposes and picks from whatever comes back, so its web capabilities grow automatically if the server's own tools change. In practice it chains them on its own (search, then fetch a full page when a snippet isn't enough), and moves on gracefully if one source fails. These results come with real citations too — tested live on a Fed rate question where sources actually disagreed, and the agent flagged the conflict and cited exactly which source backed which figure.
- **Watchlist additions** — it can propose adding a ticker, but an addition only happens after you explicitly confirm it.
- **Skills** — a small library of on-demand playbooks (earnings review, SEC filing red flags, smart-money signal diligence) that aren't always loaded into the conversation. The agent sees a short description of each one up front and pulls in the full step-by-step guidance only when a question actually matches, instead of every answer paying for every playbook's instructions.
- **Paste an image straight into the chat** — a screenshot of a chart from anywhere, not just this app's own Chart page — and the agent reads it natively alongside whatever tools it calls in the same turn (e.g. describing what's in the image while also pulling a ticker's live price). Different from the Chart page's own AI analysis, which is a tool-free, one-shot read of the chart already on screen.
- **Prompt caching** — the system prompt and tool definitions (thousands of tokens, identical on every turn) are cached instead of resent from scratch each time. A small "N tokens read from cache" line under an answer shows it happening — verified live, the exact same token count created on one turn showed up read from cache on the next.
- **Multi-agent research** — a dedicated action that dispatches four specialist analysts (fundamentals & valuation, smart-money & institutional, sentiment & news, filings & risk) at once, each independently researching the ticker with its own focused tool access. You can watch all four work in parallel, live, each with its own tool trace, then a coordinator synthesizes their findings — including where they agree or point in different directions — into one answer. Paste a chart screenshot beforehand and the coordinator reads it directly as part of that synthesis, weighing it against the four reports. If you hold a position in the ticker, the synthesis weighs it against your actual cost basis and can propose a buy (a fixed 10 shares) or sell (your full position). Below $1,000, the trade executes immediately and shows up already completed; at or above $1,000, it's a confirm/dismiss card instead, exactly like the watchlist proposal, and nothing trades until you confirm it.
- **Prompt Injection Lab** (`/injection-lab`) — a standalone page that demonstrates and tests indirect prompt injection: a synthetic, adversarial tool result (a poisoned filing excerpt or web page) is spliced into a fresh conversation and run against the real model, once undefended and once with the defense this app actually ships (an untrusted-content rule and delimiter, permanently part of the real chat agent's system prompt too, not just this demo). Built and tested across 36 trials and 8 payload strategies — Claude already resists this class of injection reliably even without the extra rule, so the lab's real value is verifying that directly rather than assuming it, and showing the defense as an added layer of certainty on top of behavior this app doesn't itself control.
- **Groundedness judge** — a second, independent, cheaper model (Haiku) automatically fact-checks every answer that used a tool, comparing its claims against the actual data it was given and scoring it 0-100% grounded, with any specific unsupported claim called out by name. Runs on every answer, in both the regular chat and the multi-agent coordinator's synthesis — not a demo you have to trigger. A real run already caught something genuinely useful: an 88%-grounded coordinator synthesis with a PEG ratio rounded slightly off from the source data — not a fabrication, but exactly the kind of small drift easy to miss by eye.
- **Reflection (self-critique)** — a different technique from the groundedness judge above: instead of a second, cheaper model checking the answer, the *same* model reviews its own draft and rewrites it if it finds a real gap — something a cheaper judge isn't capable of doing, only flagging. Opt-in (a "Reflect before finalizing" toggle in the chat widget, off by default, since it roughly doubles the cost of a turn) rather than automatic. When it revises, the original draft stays visible with the improved version shown clearly alongside it, not silently swapped in — and the groundedness judge then checks the revised version, since that's the one you actually see.

#### How the filing graph works

Semantic search finds passages that sound like your question, but it doesn't know which companies are connected. So each filing goes to two places: its text to Pinecone, and the relationships it states (suppliers and customers, competitors, partners, and risks) to Neo4j. A relationship question uses both.

```mermaid
flowchart LR
  B[Upload button] --> P[(Pinecone: filing text)]
  C[Chat question about a company's filings] --> P
  P --> H[Claude Haiku reads the filing]
  H --> K[Checks: quote is in the filing, company is named in it]
  K --> N[(Neo4j: relationships)]
  P --> A[Cited answer]
  N --> A
```

Filings get in three ways:

- **Upload button** — next to each filing under "Recent SEC Filings" on the Overview page. It uploads the text, then adds the relationships. A filing that is searchable but not in the graph yet shows **Add relationships** instead.
- **Chat** — if none of a company's filings are uploaded yet, a question that searches them uploads the latest 10-K and 10-Q (20-F and 6-K for foreign companies). Relationships are added after the answer, so they help from the next question on. Keep the page open until the status line in the chat says it's done.
- **Sync Filing Graph** — an optional GitHub Action, started by hand, for loading several companies at once. It reads each company's latest 10-K and every 10-Q filed since. See [Load the market data](#4-load-the-market-data).

Good to know:

- **Cost.** Claude Haiku reads each filing's full text once, billed to your Anthropic key. Filings already in the graph are skipped.
- **Time.** A long 10-K can take a minute. Each filing is a separate request, because Vercel stops a request after 300 seconds by default. A filing is saved whole or not at all, so if one fails you can just try again.
- **Coverage.** Only filings that have been added are covered, and each one gives only that company's side. If a filing doesn't name a customer ("one direct customer"), the graph doesn't guess who it is.

### Market-wide views

- **Finder** — a sector map or a 3×3 growth/value style box of curated tickers with live quotes.
- **Screener** — describe the stocks you want in plain English ("mid caps growing over 20% with a low PEG"). AI turns that into filters you can check and change, and the app runs them over the S&P 500, 400 and 600. The AI only picks the filters; every figure comes from data saved by the Rankings job every 12 hours. The chat assistant can run the same search.
- **Market Heatmap** — an S&P 500 treemap colored by 1-, 3-, and 6-month relative strength.
- **Macro** — major indices, rates, currencies, commodities, and economic indicators, plus sector performance and an AI read on overall market conditions.

### Smart-money & institutional tracking

- **Institutional Trackers** — Vanguard's and Munro Partners' top buys and sells from their latest 13F filings.
- **US House Tracker** / **US Senate Tracker** — recent stock trades disclosed by members of Congress.
- **Rankings** — the Future Leader leaderboard (small-, mid-, and large-cap), scored on growth efficiency, R&D intensity, scalability, valuation (PEG), and management (ROIC).
- **Govt Spending Tracker** — book-to-bill ratios for government contractors, from recent federal contract awards vs. quarterly revenue.

---

## Run your own copy

This repository is a personal project and **does not accept contributions**. Only the owner can push to it, and pull requests won't be merged. To use or change the app, **fork it** and work in your fork. Your fork is your own copy: you can change anything there and deploy it under your own accounts.

Setup has five steps:

1. [Fork and clone the repo](#1-fork-and-clone-the-repo)
2. [Create the accounts and API keys](#2-create-the-accounts-and-api-keys)
3. [Run it on your computer](#3-run-it-on-your-computer)
4. [Load the market data](#4-load-the-market-data)
5. [Deploy it to Vercel (optional)](#5-deploy-it-to-vercel-optional)

### 1. Fork and clone the repo

1. Click **Fork** at the top right of this page. GitHub creates a copy under your account, for example `https://github.com/<your-username>/AI-Stock-Analyst`.
2. Clone **your fork**, not this repository:

   ```bash
   git clone https://github.com/<your-username>/AI-Stock-Analyst.git
   cd AI-Stock-Analyst
   ```

Commit and push your changes to your fork.

### 2. Create the accounts and API keys

The app uses these services. All of them have a free tier.

| Service | What it's for | Required? | Setting |
|---|---|---|---|
| [MongoDB Atlas](https://www.mongodb.com/cloud/atlas/register) | Stores the watchlist, rankings, trackers and heatmap data | Yes | `MONGO_URI` |
| [Google AI Studio](https://aistudio.google.com/apikey) | Gemini API key for all AI analysis features | Yes | `GEMINI_API_KEY` |
| [Anthropic Console](https://console.anthropic.com/) | Claude API key for the Stock Analyst Assistant chat widget | For the chat widget and the Screener's plain-English search; the rest of the app works without it | `ANTHROPIC_API_KEY` |
| [Pinecone](https://app.pinecone.io/) | Vector index powering the chat agent's `search_filings` and `search_filing_relationships` tools — semantic search across a ticker's SEC filings | No — only those tools and the SEC Filings upload button need it; the rest of the app works without it | `PINECONE_API_KEY` |
| [Google Cloud Console](https://console.cloud.google.com/) | OAuth client for signing in with Google | Yes | `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET` |
| [Financial Modeling Prep](https://site.financialmodelingprep.com/developer/docs) | US House and Senate trades | For the House, Senate and Congress trackers | `FMP_API_KEY` |
| [YouTube Data API v3](https://console.cloud.google.com/apis/library/youtube.googleapis.com) | Adds YouTube reviews to brand sentiment | No. Brand sentiment uses news only without it | `YOUTUBE_API_KEY` |
| [Neo4j AuraDB](https://neo4j.com/cloud/platform/aura-graph-database/) | Relationship graph powering the chat agent's `get_ticker_relationships` tool (sector, Congress and Vanguard/Munro trades per ticker, synced daily) and `search_filing_relationships` tool (suppliers, competitors, partners and risks named in SEC filings, synced on demand) | No — only those tools need it; they return nothing without it | `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` |
| [FRED](https://fred.stlouisfed.org/docs/api/api_key.html) | Live GDP, unemployment, CPI, and Fed funds rate on the Macro page | No — a hardcoded 2024 snapshot is used without it | `FRED_API_KEY` |

Yahoo Finance, SEC EDGAR and USAspending.gov don't need accounts.

#### MongoDB Atlas

1. Sign up and create a free **M0** cluster.
2. Under **Database Access**, add a database user with a username and password. Give it the *Read and write to any database* role.
3. Under **Network Access**, add your current IP address. If you'll deploy to Vercel or use the scheduled GitHub Actions, add `0.0.0.0/0` (access from anywhere) instead, because those services don't use fixed IP addresses. Your database user's password still protects the database.
4. Click **Connect → Drivers** on your cluster and copy the connection string. It looks like `mongodb+srv://<user>:<password>@<cluster>.mongodb.net/`. Replace `<password>` with the password from step 2.

You don't need to create a database or collections. The app creates the `ai_stock_analyst` database automatically the first time it writes data.

#### Gemini API key

1. Go to [Google AI Studio → API keys](https://aistudio.google.com/apikey) and sign in with your Google account.
2. Click **Create API key** and copy it.

Keep this key private. Google automatically disables keys it finds published on GitHub.

#### Anthropic API key

1. Go to [console.anthropic.com](https://console.anthropic.com/) and sign in.
2. Under **API Keys**, create a new key and copy it.

This is billed separately from any Claude.ai subscription — the chat widget calls the API directly, not through Claude.ai.

#### Google sign-in (OAuth client)

The app only lets **one Google account** sign in: the email address you put in `ALLOWED_USER_EMAIL`. Everyone else is refused. To set that up, create an OAuth client in your own Google Cloud project:

1. In the [Google Cloud Console](https://console.cloud.google.com/), create a project (or pick an existing one).
2. Go to **APIs & Services → OAuth consent screen** (also called **Google Auth Platform**) and configure it:
   - **User type / Audience:** External
   - **App name** and **support email:** anything you like
   - **Test users:** add the Gmail address you'll sign in with. While the app is in *Testing* status, only test users can sign in.
3. Go to **APIs & Services → Credentials → Create credentials → OAuth client ID**, choose **Web application**, and add:

   | Field | Local | Vercel (add after deploying) |
   |---|---|---|
   | Authorized JavaScript origins | `http://localhost:3000` | `https://<your-app>.vercel.app` |
   | Authorized redirect URIs | `http://localhost:3000/auth_endpoints/callback/google` | `https://<your-app>.vercel.app/auth_endpoints/callback/google` |

   Enter the redirect URIs exactly as shown. The app serves its sign-in routes at `/auth_endpoints`, not at the usual `/api/auth`.
4. Copy the **Client ID** (`AUTH_GOOGLE_ID`) and **Client secret** (`AUTH_GOOGLE_SECRET`).

#### Financial Modeling Prep (optional)

[Sign up](https://site.financialmodelingprep.com/register) and copy your API key from the dashboard. The free plan returns fewer trades than the paid plans.

#### YouTube Data API key (optional)

In the same Google Cloud project, go to **APIs & Services → Library**, enable **YouTube Data API v3**, then create an API key under **Credentials → Create credentials → API key**.

### 3. Run it on your computer

**Prerequisites:** [Node.js](https://nodejs.org/) 20.9 or later, [Python](https://www.python.org/downloads/) 3.12, and Git.

#### Install

```bash
# Frontend dependencies (from the repo root)
npm install

# Backend dependencies, in a virtual environment at the repo root
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r api/requirements.txt
```

#### Configure

The app reads its settings from two files. Both are ignored by git, so your keys stay on your computer.

```bash
cp .env.example .env.local         # frontend settings
cp api/.env.example api/.env       # backend settings
```

Fill in **`.env.local`** (frontend):

| Setting | Value |
|---|---|
| `AUTH_SECRET` | A random string. Generate one with `openssl rand -base64 32` |
| `AUTH_URL` | `http://localhost:3000/auth_endpoints` |
| `AUTH_TRUST_HOST` | `true` |
| `AUTH_GOOGLE_ID`, `AUTH_GOOGLE_SECRET` | From your Google OAuth client |
| `ALLOWED_USER_EMAIL` | The Gmail address you'll sign in with |
| `MONGO_URI` | Your MongoDB connection string |

Fill in **`api/.env`** (backend):

| Setting | Value |
|---|---|
| `GEMINI_API_KEY` | Your Gemini API key |
| `ANTHROPIC_API_KEY` | Your Anthropic API key (optional — only the chat widget needs it; everything else works without it) |
| `PINECONE_API_KEY` | Your Pinecone API key (optional — powers the chat agent's filing search tools; run `python api/utils/create_pinecone_index.py` once to create the index) |
| `MONGO_URI` | Your MongoDB connection string (the same one) |
| `SEC_USER_AGENT` | Your app name and email, for example `"AIAnalyst you@example.com"`. SEC.gov requires a contact email on every request |
| `FMP_API_KEY` | Your Financial Modeling Prep key (optional) |
| `YOUTUBE_API_KEY` | Your YouTube Data API key (optional) |
| `FRED_API_KEY` | Your FRED API key (optional — powers live GDP/unemployment/CPI/Fed-rate data on the Macro page; a hardcoded 2024 snapshot is used without it) |
| `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` | Your Neo4j AuraDB connection details (optional — power the chat agent's `get_ticker_relationships` and `search_filing_relationships` tools; the graph is filled by `python api/scripts/sync_ontology_graph.py` and, from SEC filings, the upload button, the chat, or `python api/scripts/sync_filing_graph.py`) |
| `AUTH_SECRET` | **The same value as in `.env.local`.** The backend uses it to check that each request comes from a signed-in user |
| `ALLOWED_USER_EMAIL` | The same email as in `.env.local` |

#### Start

Run the backend and frontend in two terminal windows:

```bash
# Terminal 1: backend API on http://127.0.0.1:8000
source .venv/bin/activate
cd api
uvicorn main:app --reload --port 8000
```

```bash
# Terminal 2: frontend on http://localhost:3000
npm run dev
```

Open http://localhost:3000. You'll be sent to the login page. Click **Sign in with Google** and choose the account you set as `ALLOWED_USER_EMAIL`.

The backend also serves interactive API docs at http://127.0.0.1:8000/api/docs (or http://localhost:3000/api/docs through the frontend's dev proxy — the same path also works once deployed, at `https://<your-app>.vercel.app/api/docs`). The live deployment's docs are browsable at [ai-stock-analyst-tau.vercel.app/api/docs](https://ai-stock-analyst-tau.vercel.app/api/docs) — viewing the schema needs no token, but "Try it out" calls still do, since every endpoint except `/api/health` requires one:

1. While signed in to the app, open http://localhost:3000/session-token and copy the `token` value. It's valid for one hour.
2. On the docs page, open an endpoint, click **Try it out**, and enter `Bearer <token>` in the **authorization** field.

The same token works from the command line: `curl -H "Authorization: Bearer <token>" http://127.0.0.1:8000/api/finance/info/AAPL`.

### 4. Load the market data

Most pages fetch live data as you use them. Some pages read data that is too slow to fetch on demand, so a set of scripts precomputes it and stores it in MongoDB. Those pages stay empty, or load slowly, until you run the scripts once.

From the repo root, with the virtual environment active, load your backend settings into the shell and then run the scripts you need. On Windows, run these commands in Git Bash or WSL.

```bash
set -a; source api/.env; set +a

python api/scripts/update_snp_heatmap.py        # Market Heatmap (a few minutes)
python api/scripts/update_vanguard_data.py      # Institutional Trackers: Vanguard
python api/scripts/update_munro_data.py         # Institutional Trackers: Munro Partners
python api/scripts/update_house_data.py         # US House Tracker (needs FMP_API_KEY)
python api/scripts/update_senate_data.py        # US Senate Tracker (needs FMP_API_KEY)
python api/utils/generate_govt_contracts.py     # Govt Spending Tracker
python api/utils/generate_leaderboard.py        # Rankings and Screener (scores ~1,500 stocks; can take an hour or more)
```

To keep this data up to date automatically, use the scheduled GitHub Actions in your fork:

1. In your fork, open the **Actions** tab and click **I understand my workflows, go ahead and enable them**. GitHub turns off scheduled workflows in new forks.
2. Under **Settings → Secrets and variables → Actions**, add the repository secrets `MONGO_URI`, `FMP_API_KEY` and `SEC_USER_AGENT`.

The workflows in `.github/workflows/` then refresh the heatmap every weekday, the House, Senate, government-contract and ranking data daily or twice daily, and the Vanguard tracker weekly. Each one can also be started by hand from the **Actions** tab. The Munro Partners tracker has no workflow, so run its script by hand.

#### Optional: load SEC filings into the graph in bulk

The upload button and the chat fill the [filing graph](#how-the-filing-graph-works) as you use the app, so you only need this to load several companies at once.

1. Create the Pinecone index once, if you haven't: `python api/utils/create_pinecone_index.py`.
2. In your fork, add the repository secrets `ANTHROPIC_API_KEY`, `PINECONE_API_KEY`, `SEC_USER_AGENT`, `NEO4J_URI`, `NEO4J_USERNAME` and `NEO4J_PASSWORD`.
3. Open **Actions → Sync Filing Graph → Run workflow** and enter tickers separated by spaces. **Dry run is on by default**: it prints the relationships it finds and stores nothing, but still uses your Anthropic key. Turn it off to store them.

To read stored filings again, run `python scripts/sync_filing_graph.py NVDA --force` from `api/`.

#### Optional: automated PR review

`.github/workflows/claude-code-review.yml` posts an advisory Claude Code review on pull requests you open into your fork's default branch (see the "Code review checklist" in [CLAUDE.md](CLAUDE.md)). It needs an `ANTHROPIC_API_KEY` repository secret, from [console.anthropic.com](https://console.anthropic.com/). Skip this if you don't want it — without the secret, the workflow just fails quietly on each PR.

### 5. Deploy it to Vercel (optional)

The frontend and the Python API deploy together as one Vercel project.

1. Sign in to [Vercel](https://vercel.com/) with GitHub and click **Add New → Project**.
2. Import **your fork**. Keep the detected **Next.js** framework preset and the default root directory.
3. Under **Environment Variables**, add every setting from both `.env.local` and `api/.env`, with these two changes:
   - Set `AUTH_URL` to `https://<your-app>.vercel.app/auth_endpoints`.
   - Use a new `AUTH_SECRET` instead of your local one. Add it once; the frontend and the backend both read it.
4. Click **Deploy**. Vercel builds the Next.js app and turns `api/index.py` into a Python serverless function automatically.
5. Add your Vercel address to your Google OAuth client, as shown in the table in [Google sign-in](#google-sign-in-oauth-client).
6. Make sure MongoDB Atlas **Network Access** allows `0.0.0.0/0`, since Vercel's IP addresses change.

Each push to your fork's default branch then redeploys the app.

> **How the API is protected:** every backend request needs a short-lived token that the app issues only to the signed-in `ALLOWED_USER_EMAIL` account. Visitors who aren't signed in can't use your Gemini key or change your data, even if they know your deployment's address. Only `/api/health` is public.

### Troubleshooting

| Problem | Fix |
|---|---|
| Google shows `Error 400: redirect_uri_mismatch` | Add the exact redirect URI from the [table above](#google-sign-in-oauth-client) to your OAuth client. Changes can take a few minutes to apply. |
| Google shows `Access blocked` or the app shows `AccessDenied` | Add your email as a **test user** on the OAuth consent screen, and check that `ALLOWED_USER_EMAIL` matches it exactly. |
| Watchlist, trackers or rankings return errors, or the backend log shows `bad auth` | Check the username and password in `MONGO_URI`, and that your IP (or `0.0.0.0/0`) is allowed under Atlas **Network Access**. |
| Every page shows no data and the backend returns `401` or `Server authentication is not configured` | Set `AUTH_SECRET` in `api/.env` to exactly the same value as in `.env.local`, add `ALLOWED_USER_EMAIL`, then restart the backend. |
| AI buttons show `Error from AI Provider` | Check `GEMINI_API_KEY` in `api/.env`, then restart the backend. It reads `.env` only at startup. |
| Pages show no data locally | Make sure the backend is running on port 8000. The frontend calls it directly during development. |
| Heatmap, rankings or trackers are empty | Run the scripts in [Load the market data](#4-load-the-market-data). |
| The chat agent's web search fails with `No such file or directory: 'duckduckgo-mcp-server'` | Re-run `pip install -r requirements.txt` inside the activated virtualenv so the console script installs into it. |

## License

[MIT](LICENSE). You're free to use, change and share this code, including in your own projects, as long as you keep the copyright and license notice.
