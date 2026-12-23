"""
GraphRAG retrieval over SEC filings: combines the relationship graph (Neo4j,
graph_service.py) with semantic search over the same filings (Pinecone,
filing_search_service.py), and returns a few passages the agent can cite.

The two are joined on the Pinecone chunk id every graph edge carries: a
relationship whose passage also matches the question ranks first. Semantic
matches with no relationship behind them still get a share of the results,
because filings often withhold a name ("one direct customer") and the passage
saying so is then the answer.

Read-only: never ingests, extracts or writes, so a chat turn never waits on it.
The write side is filing_graph_writer.py.
"""
import json
import re

from app.services.filing_relationship_extractor import RELATIONSHIP_TYPES, CompanyResolver, name_key

# dispatch() in agent/tools.py cuts tool results at 8,000 characters, which
# would also break the JSON the citations are built from.
MAX_RESULT_CHARS = 7_500
MAX_PASSAGES = 10
SEMANTIC_SHARE = 2  # passages kept for semantic-only matches when both sources have results
SEMANTIC_CANDIDATES = 10
MAX_FILERS_SEARCHED = 3

_STOPWORDS = set(
    "a an and are as at by did do does for from has have how in is it its of on or say says that the their "
    "them they this to what when where which who whose with company companies filing filings".split()
)


def _words(text: str) -> set[str]:
    # Plural "s" dropped so "suppliers" in a question matches "supplier" in a filing.
    return {w.removesuffix("s") for w in re.findall(r"\w+", text.lower())} - _STOPWORDS


class FilingGraphService:
    def __init__(self, graph_service, filing_search_service, sec_service):
        self.graph = graph_service
        self.filing_search = filing_search_service
        self.resolver = CompanyResolver(sec_service)

    def ticker_for(self, company: str) -> str | None:
        """The ticker for a ticker or a company name, or None if there is no exact match."""
        company = company.strip()
        return company.upper() if self.resolver.is_ticker(company) else self.resolver.ticker_for(company)

    def _semantic_matches(self, filers: list[str], query: str) -> list[dict]:
        """Best chunks for the query across the given filers' filings, best first. [] if Pinecone is unavailable."""
        if not self.filing_search.index:
            return []
        matches = []
        for filer in filers[:MAX_FILERS_SEARCHED]:
            try:
                found = self.filing_search.search_chunks(filer, query, SEMANTIC_CANDIDATES)
            except Exception as e:
                print(f"FilingGraphService: semantic search for {filer} failed: {type(e).__name__}: {e}")
                continue
            matches += [{**m, "ticker": filer} for m in found]
        return sorted(matches, key=lambda m: m["score"], reverse=True)

    def _graph_passages(self, edges: list[dict], semantic: list[dict], query: str) -> list[dict]:
        """One entry per distinct passage with every relationship it supports, best match for the query first."""
        semantic_rank = {m["chunk_id"]: i for i, m in enumerate(semantic)}
        query_words = _words(query)
        passages: dict[str, dict] = {}
        for e in edges:  # newest filing first, so repeated boilerplate keeps its latest copy
            text_key = "".join(e["passage"].split())
            p = passages.setdefault(text_key, {
                "chunk_text": e["passage"],
                "ticker": e["filer"],
                "form_type": e["form_type"],
                "filed_date": e["filed_date"],
                "url": e["url"],
                "relationships": [],
                "chunk_ids": set(),
                "indirect": e["indirect"],
            })
            p["chunk_ids"].add(e["chunk_id"])
            relationship = {"type": e["type"], "source": e["source"], "target": e["target"]}
            if relationship not in p["relationships"]:
                p["relationships"].append(relationship)

        def score(p: dict) -> float:
            ranks = [semantic_rank[c] for c in p["chunk_ids"] if c in semantic_rank]
            closeness = 1 - min(ranks) / len(semantic) if ranks else 0
            named = " ".join(f"{r['source']} {r['target']} {r['type']}".replace("_", " ") for r in p["relationships"])
            overlap = len(query_words & _words(f"{p['chunk_text']} {named}")) / max(len(query_words), 1)
            return closeness + overlap - (1 if p["indirect"] else 0)

        # sorted() is stable, so equal scores stay newest first.
        return sorted(passages.values(), key=score, reverse=True)

    def search(
        self,
        company: str,
        query: str,
        relationship_types: list[str] | None = None,
        include_indirect: bool = False,
        limit: int = 6,
    ) -> dict:
        """
        Passages from SEC filings about one company's suppliers, customers,
        competitors, partners and risks. `company` is a ticker or a name.
        Each match has the shape search_filings returns plus the relationships
        the passage supports.
        """
        types = [t for t in relationship_types or [] if t in RELATIONSHIP_TYPES] or list(RELATIONSHIP_TYPES)
        limit = max(1, min(limit, MAX_PASSAGES))
        company = company.strip()
        ticker = self.ticker_for(company)
        key = name_key(company)

        edges = self.graph.get_filing_relationships(ticker, key, types)
        graph_available = edges is not None
        edges = [{**e, "indirect": False} for e in edges or []]
        label = edges[0]["company"] if edges else ticker or company
        if include_indirect and edges:
            further = self.graph.get_filing_relationships(ticker, key, types, indirect=True) or []
            edges += [{**e, "indirect": True} for e in further]

        # Search the filings the relationships came from. For a company that
        # is only named in someone else's filing, that is the other filer.
        filers = list(dict.fromkeys(e["filer"] for e in edges if not e["indirect"])) or ([ticker] if ticker else [])
        semantic = self._semantic_matches(filers, query if ticker in filers else f"{company}: {query}")
        graph_passages = self._graph_passages(edges, semantic, query)

        kept_semantic = min(SEMANTIC_SHARE, limit - 1) if graph_passages else limit
        chosen = graph_passages[:max(limit - min(kept_semantic, len(semantic)), 1)]
        covered = {c for p in chosen for c in p["chunk_ids"]}
        extra = [m for m in semantic if m["chunk_id"] not in covered][:limit - len(chosen)]
        chosen += graph_passages[len(chosen):len(chosen) + limit - len(chosen) - len(extra)]

        fields = ("ticker", "form_type", "filed_date", "url", "chunk_text", "relationships")
        result = {
            "company": label,
            "query": query,
            "matches": [{k: m[k] for k in fields if k in m} for m in chosen + extra],
        }
        if not result["matches"]:
            result["note"] = self._empty_note(label, graph_available)
        while len(json.dumps(result)) > MAX_RESULT_CHARS and len(result["matches"]) > 1:
            # Drop from the end of whichever group has more, keeping one of each.
            with_links = [m for m in result["matches"] if "relationships" in m]
            without = [m for m in result["matches"] if "relationships" not in m]
            result["matches"].remove((with_links if len(with_links) > len(without) else without)[-1])
        return result

    def _empty_note(self, label: str, graph_available: bool) -> str:
        if not graph_available:
            return "The filing relationship graph is unavailable. Use search_filings instead."
        read = sorted({f["ticker"] for f in self.graph.get_filings_read() or []})
        covered = ", ".join(read) if read else "no companies yet"
        return (
            f"No filing relationships found for {label}. Filings read so far: {covered}. "
            "This says nothing about whether a relationship exists; use search_filings for other tickers."
        )
