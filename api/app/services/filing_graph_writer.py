"""
The write side of the filing relationship graph: reads ONE filing with Claude
(filing_relationship_extractor.py) and stores what it finds in Neo4j
(graph_service.py). Shared by POST /api/agent/link_filing, which the upload
button and the chat call, and by scripts/sync_filing_graph.py.

One filing per call on purpose. Reading a long 10-K takes a good part of a
minute, and a serverless request has a time limit. A filing is stored whole or
not at all, so a failed or cut-off call can simply be made again.
"""
from app.services.filing_relationship_extractor import EXTRACTION_VERSION

ANNUAL_REPORTS = ("10-K", "20-F")
FILING_FIELDS = ("accessionNumber", "form", "filingDate", "link")


class FilingGraphWriter:
    def __init__(self, filing_search_service, graph_service, extractor):
        self.filing_search = filing_search_service
        self.sec = filing_search_service.sec_service
        self.graph = graph_service
        self.extractor = extractor

    def linked_accessions(self, ticker: str) -> set[str] | None:
        """Accession numbers already in the graph for this ticker. None if the graph can't be read."""
        filings = self.graph.get_filings_read(ticker)
        if filings is None:
            return None
        return {f["accession"] for f in filings if f["extraction_version"] == EXTRACTION_VERSION}

    def link_filing(
        self, ticker: str, filing: dict, text: str | None = None, force: bool = False, store: bool = True
    ) -> dict:
        """
        Adds one filing's relationships to the graph. `filing` needs
        accessionNumber, form, filingDate and link. Returns
        {"status": "linked", "relationships": [...], "proposed": N},
        {"status": "already_linked"} or {"status": "error", "message": ...}.
        force=True re-reads a filing that is already stored; store=False only
        extracts, for a dry run.
        """
        if store and not force:
            linked = self.linked_accessions(ticker)  # before paying for the extraction
            if linked is None:
                return _error("The relationship graph is unavailable")
            if filing["accessionNumber"] in linked:
                return {"status": "already_linked"}
        if not self.sec.ticker_cik_map:
            return _error("Could not load the SEC ticker list, which is needed to match company names to tickers")

        text = text or self.sec.get_filing_text(filing["link"])
        if not text:
            return _error("Could not fetch the filing text")

        try:
            result = self.extractor.extract(ticker, filing, text)
        except Exception as e:
            print(f"FilingGraphWriter: reading {ticker} {filing['accessionNumber']} failed: {type(e).__name__}: {e}")
            return _error("Could not read the filing")
        if result["failed_sections"]:
            return _error(f"{result['failed_sections']} section(s) of the filing could not be read, so nothing was stored")
        relationships = result["relationships"]
        if not relationships and filing["form"] in ANNUAL_REPORTS:
            return _error("No relationships found, which for an annual report is more likely a reading problem; nothing stored")

        if store and not self.graph.replace_filing_relationships(ticker, filing, relationships, EXTRACTION_VERSION):
            return _error("Could not write to the relationship graph")
        return {"status": "linked", "relationships": relationships, "proposed": result["proposed"]}

    def unlinked_filings(self, ticker: str) -> list[dict]:
        """
        Recent filings that are in Pinecone but not in the graph, for the chat to
        link after it has answered. [] if either store can't be read.
        """
        linked = self.linked_accessions(ticker)
        if linked is None:
            return []
        recent = self.sec.get_filings(ticker)
        candidates = self.filing_search.latest_reports(ticker) + (recent if isinstance(recent, list) else [])
        waiting = {f["accessionNumber"]: f for f in candidates if f["accessionNumber"] not in linked}
        indexed = self.filing_search.get_indexed_status(ticker, list(waiting))
        return [{k: f[k] for k in FILING_FIELDS} for acc, f in waiting.items() if indexed[acc]]


def _error(message: str) -> dict:
    return {"status": "error", "message": message}
