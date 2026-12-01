import sys
import os
import yfinance as yf
try:
    from dotenv import load_dotenv
    # Load env from .env file (for local run)
    load_dotenv()
except ImportError:
    # In CI/Production, env vars are likely injected directly, so dotenv is optional
    pass

# Add parent directory to path to import app modules
api_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(api_dir)

from app.services.graph_service import GraphService
from app.services.congress_service import CongressService
from app.services.institution_service import InstitutionService


def _get_sector(ticker: str):
    # Same lightweight lookup SmartMoneyService._get_sector() uses.
    try:
        return yf.Ticker(ticker).info.get("sector")
    except Exception:
        return None


def _congress_direction(trade_type: str) -> str:
    # Same buy/sell rule as SmartMoneyService._build_signals().
    t = (trade_type or "").lower()
    if "purchase" in t:
        return "buy"
    if "sale" in t:
        return "sell"
    return "other"


def sync():
    graph = GraphService()
    if not graph.is_configured():
        print("Neo4j is not configured: set NEO4J_URI, NEO4J_USERNAME and NEO4J_PASSWORD.")
        sys.exit(1)
    if not graph.check_connection():
        print("Neo4j graph is unreachable (check the credentials, or resume a paused AuraDB instance).")
        sys.exit(1)

    counts = {
        "companies": 0,
        "sectors": 0,
        "congress_members": 0,
        "institutions": 0,
        "congress_traded_edges": 0,
        "institution_traded_edges": 0,
        "in_sector_edges": 0,
    }

    print("Fetching Congress trades (150)...")
    congress = CongressService().get_recent_trades(limit=150)
    if "error" in congress:
        print(f"Warning: skipping Congress trades: {congress['error']}")
        congress_trades = []
    else:
        congress_trades = congress.get("trades", [])

    print("Initializing InstitutionService...")
    institution_service = InstitutionService()
    institutions = [
        (institution_service.vanguard_cik, "Vanguard", institution_service.get_vanguard_trades),
        (institution_service.munro_cik, "Munro Partners", institution_service.get_munro_trades),
    ]
    institution_data = []
    for cik, name, fetch in institutions:
        print(f"Fetching {name} trades (100)...")
        data = fetch(limit=100)
        if "error" in data:
            print(f"Warning: skipping {name} trades: {data['error']}")
            continue
        institution_data.append((cik, name, data))

    for cik, name, _ in institutions:
        counts["institutions"] += graph.upsert_institution(cik, name)

    # Every distinct ticker, with the first company name seen for it.
    tickers = {}
    for t in congress_trades:
        ticker = (t.get("ticker") or "").strip().upper()
        if ticker:
            tickers.setdefault(ticker, None)
    for _, _, data in institution_data:
        for row in data.get("top_buys", []) + data.get("top_sells", []):
            ticker = (row.get("ticker") or "").strip().upper()
            if ticker and not tickers.get(ticker):
                tickers[ticker] = row.get("name")

    print(f"Upserting {len(tickers)} companies and their sectors...")
    sectors_seen = set()
    for ticker, name in tickers.items():
        counts["companies"] += graph.upsert_company(ticker, name)
        sector = _get_sector(ticker)
        if sector:
            if sector not in sectors_seen:
                sectors_seen.add(sector)
                counts["sectors"] += graph.upsert_sector(sector)
            counts["in_sector_edges"] += graph.upsert_in_sector(ticker, sector)

    print(f"Upserting {len(congress_trades)} Congress trades...")
    members_seen = set()
    for t in congress_trades:
        ticker = (t.get("ticker") or "").strip().upper()
        member = t.get("representative")
        if not ticker or not member:
            continue
        chamber = t.get("chamber") or ""
        if (member, chamber) not in members_seen:
            members_seen.add((member, chamber))
            counts["congress_members"] += graph.upsert_congress_member(member, chamber, t.get("party"))
        counts["congress_traded_edges"] += graph.upsert_congress_trade(
            name=member,
            chamber=chamber,
            ticker=ticker,
            direction=_congress_direction(t.get("type")),
            trade_type=t.get("type"),
            transaction_date=t.get("transaction_date"),
            disclosure_date=t.get("disclosure_date"),
            amount=t.get("amount"),
        )

    for cik, name, data in institution_data:
        print(f"Upserting {name} 13F moves (report date {data.get('report_date')})...")
        for key, direction in (("top_buys", "buy"), ("top_sells", "sell")):
            for row in data.get(key, []):
                ticker = (row.get("ticker") or "").strip().upper()
                if not ticker:
                    continue
                counts["institution_traded_edges"] += graph.upsert_institution_trade(
                    cik=cik,
                    ticker=ticker,
                    direction=direction,
                    report_date=data.get("report_date"),
                    value_change=row.get("value_change"),
                    shares_change=row.get("shares_change"),
                )

    print("Sync complete. Written:")
    for label, count in counts.items():
        print(f"  {label}: {count}")


if __name__ == "__main__":
    sync()
