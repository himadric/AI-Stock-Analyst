"""
Reads a company's latest 10-K, and any 10-Q filed since, into the filing
relationship graph: chunks go to Pinecone (as search_filings already uses),
relationships extracted by Claude go to Neo4j. A filing already in the graph
is skipped, so re-running only costs something when there is a new one.

Usage (from api/, so .env is found):
    python scripts/sync_filing_graph.py                  # NVDA
    python scripts/sync_filing_graph.py NVDA --dry-run   # print what would be stored, write nothing
    python scripts/sync_filing_graph.py NVDA --force     # re-read filings already stored

Needs SEC_USER_AGENT and ANTHROPIC_API_KEY; without --dry-run also
PINECONE_API_KEY and NEO4J_URI/NEO4J_USERNAME/NEO4J_PASSWORD.
"""
import argparse
import os
import sys

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Add parent directory to path to import app modules
api_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(api_dir)

from app.services.filing_relationship_extractor import (
    EXTRACTION_VERSION, CompanyResolver, FilingRelationshipExtractor,
)
from app.services.filing_search_service import FilingSearchService
from app.services.graph_service import GraphService


def select_filings(filings: list[dict]) -> list[dict]:
    """The newest 10-K and every 10-Q filed after it (get_filings returns newest first)."""
    selected = []
    for filing in filings:
        selected.append(filing)
        if filing["form"] == "10-K":
            return selected
    return selected


def print_relationships(relationships: list[dict]):
    for r in relationships:
        other = r.get("risk") or r["ticker"] or r["name"]
        direction = " (filer is the supplier)" if r.get("filer_is_supplier") else ""
        print(f"    {r['type']}: {other}{direction}")
        print(f"      \"{r['quote']}\"")


def sync_filing(ticker, filing, search, graph, extractor, dry_run) -> bool:
    """Reads one filing into Pinecone and Neo4j. Returns False, leaving the graph as it was, on any failure."""
    text = search.sec_service.get_filing_text(filing["link"])
    if not text:
        print("  could not fetch the filing text")
        return False

    if not dry_run:
        ingested = search.ingest_filing(ticker, filing, text=text)
        if ingested["status"] != "ingested":
            print(f"  {ingested['message']}")
            return False
        print(f"  indexed {ingested['chunks']} chunks in Pinecone")

    result = extractor.extract(ticker, filing, text)
    relationships = result["relationships"]
    print(f"  {len(relationships)} relationships kept from {result['proposed']} proposed")
    if dry_run:
        print_relationships(relationships)
    if result["failed_sections"]:
        print(f"  {result['failed_sections']} section(s) failed, so nothing was stored; the next run will retry")
        return False
    if not relationships and filing["form"] == "10-K":
        print("  a 10-K with no relationships is more likely a reading problem than a fact; nothing stored")
        return False
    return dry_run or graph.replace_filing_relationships(ticker, filing, relationships, EXTRACTION_VERSION)


def main():
    parser = argparse.ArgumentParser(description="Sync SEC filing relationships into the graph.")
    parser.add_argument("tickers", nargs="*", default=["NVDA"])
    parser.add_argument("--dry-run", action="store_true", help="extract and print, but write nothing")
    parser.add_argument("--force", action="store_true", help="re-read filings that are already stored")
    args = parser.parse_args()

    if not os.getenv("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is not set.")
    search = FilingSearchService()
    if not search.sec_service.ticker_cik_map:
        sys.exit("Could not load the SEC ticker list, which is needed to match company names to tickers.")
    graph = GraphService()
    if not args.dry_run:
        if not search.index:
            sys.exit("Pinecone is not configured or unreachable (PINECONE_API_KEY).")
        if not graph.check_connection():
            sys.exit("Neo4j is not configured or unreachable (NEO4J_*; or resume a paused AuraDB instance).")
    extractor = FilingRelationshipExtractor(CompanyResolver(search.sec_service))

    failures = 0
    for ticker in dict.fromkeys(t.upper() for t in args.tickers):
        filings = search.sec_service.get_filings(ticker, form_types=["10-K", "10-Q"])
        if not filings or "error" in filings:
            print(f"{ticker}: no 10-K or 10-Q filings found")
            failures += 1
            continue

        done = set()
        if not args.dry_run and not args.force:
            stored = graph.get_filings_read(ticker)
            if stored is None:
                sys.exit("Could not read the graph; stopping rather than re-reading everything.")
            done = {f["accession"] for f in stored if f["extraction_version"] == EXTRACTION_VERSION}

        for filing in select_filings(filings):
            print(f"{ticker} {filing['form']} filed {filing['filingDate']} ({filing['accessionNumber']})")
            if filing["accessionNumber"] in done:
                print("  already in the graph")
            elif not sync_filing(ticker, filing, search, graph, extractor, args.dry_run):
                failures += 1

    if failures:
        sys.exit(f"{failures} filing(s) or ticker(s) failed.")


if __name__ == "__main__":
    main()
