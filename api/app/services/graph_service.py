"""
Relationship graph (Neo4j AuraDB) - a derived, additive ontology layer.

Nodes: Company, Sector, CongressMember, Institution.
Edges: (Company)-[:IN_SECTOR]->(Sector),
       (CongressMember)-[:TRADED]->(Company),
       (Institution)-[:TRADED]->(Company).

Populated daily by scripts/sync_ontology_graph.py from data the app already
fetches; read by the agent's get_ticker_relationships tool. Every write is a
MERGE on natural keys so re-running the sync is idempotent.

A second layer comes from SEC filings (scripts/sync_filing_graph.py, read by
the agent's search_filing_relationships tool):
Nodes: Company (shared with the above), NamedCompany (a company a filing names
       that has no US ticker, keyed by normalised name), Risk (a fixed
       category), Filing (one per filing read, so it isn't read twice).
Edges: SUPPLIES (supplier -> customer), COMPETES_WITH, PARTNERS_WITH,
       EXPOSED_TO_RISK. One edge per supporting sentence, and each carries its
       quote, passage, filing link, date and Pinecone chunk id.

Without the
NEO4J_* env vars (or with the instance paused/unreachable) every public
method returns an empty value instead of raising.
"""
import os
from neo4j import GraphDatabase

# Bounded so a paused AuraDB Free instance can't hang an agent turn.
CONNECTION_TIMEOUT_SECONDS = 10

UPSERT_COMPANY = """
MERGE (c:Company {ticker: $ticker})
SET c.name = coalesce($name, c.name)
"""

UPSERT_SECTOR = """
MERGE (s:Sector {name: $name})
"""

UPSERT_CONGRESS_MEMBER = """
MERGE (m:CongressMember {name: $name, chamber: $chamber})
SET m.party = coalesce($party, m.party)
"""

UPSERT_INSTITUTION = """
MERGE (i:Institution {cik: $cik})
SET i.name = $name
"""

# A company has at most one IN_SECTOR edge: drop any edge to a different
# sector before merging the current one.
UPSERT_IN_SECTOR = """
MERGE (c:Company {ticker: $ticker})
MERGE (s:Sector {name: $sector})
WITH c, s
OPTIONAL MATCH (c)-[old:IN_SECTOR]->(other:Sector)
WHERE other.name <> $sector
DELETE old
WITH DISTINCT c, s
MERGE (c)-[:IN_SECTOR]->(s)
"""

UPSERT_CONGRESS_TRADE = """
MERGE (m:CongressMember {name: $name, chamber: $chamber})
MERGE (c:Company {ticker: $ticker})
MERGE (m)-[t:TRADED {transaction_date: $transaction_date, type: $type}]->(c)
SET t.direction = $direction,
    t.disclosure_date = $disclosure_date,
    t.amount = $amount
"""

UPSERT_INSTITUTION_TRADE = """
MERGE (i:Institution {cik: $cik})
MERGE (c:Company {ticker: $ticker})
MERGE (i)-[t:TRADED {report_date: $report_date}]->(c)
SET t.direction = $direction,
    t.value_change = $value_change,
    t.shares_change = $shares_change
"""

READ_COMPANY = """
MATCH (c:Company {ticker: $ticker})
OPTIONAL MATCH (c)-[:IN_SECTOR]->(s:Sector)
RETURN c.ticker AS ticker, s.name AS sector
"""

READ_CONGRESS_TRADES = """
MATCH (m:CongressMember)-[t:TRADED]->(c:Company {ticker: $ticker})
RETURN m.name AS member, m.chamber AS chamber, m.party AS party,
       t.direction AS direction, t.type AS type,
       t.transaction_date AS transaction_date,
       t.disclosure_date AS disclosure_date, t.amount AS amount
ORDER BY t.transaction_date DESC
"""

READ_INSTITUTION_TRADES = """
MATCH (i:Institution)-[t:TRADED]->(c:Company {ticker: $ticker})
RETURN i.name AS institution, i.cik AS cik, t.direction AS direction,
       t.report_date AS report_date, t.value_change AS value_change,
       t.shares_change AS shares_change
ORDER BY t.report_date DESC
"""

# The only relationship types filings can add. Cypher can't take a type as a
# parameter, so the queries below are built once from these constants - never
# from a filing, a model or a user.
FILING_EDGE_TYPES = {
    "supplies": "SUPPLIES",
    "competes_with": "COMPETES_WITH",
    "partners_with": "PARTNERS_WITH",
    "exposed_to_risk": "EXPOSED_TO_RISK",
}
_ANY_FILING_EDGE = "|".join(FILING_EDGE_TYPES.values())

DELETE_FILING_EDGES = f"""
MATCH ()-[r:{_ANY_FILING_EDGE}]->()
WHERE r.accession = $accession AND r.filer = $ticker
DELETE r
"""

UPSERT_FILING = """
MERGE (f:Filing {accession: $accession})
SET f.ticker = $ticker, f.form_type = $form_type, f.filed_date = $filed_date,
    f.url = $url, f.extraction_version = $extraction_version
"""

READ_FILINGS = """
MATCH (f:Filing)
WHERE $ticker IS NULL OR f.ticker = $ticker
RETURN f.ticker AS ticker, f.accession AS accession, f.extraction_version AS extraction_version
"""

_MERGE_OTHER_NODE = {
    "Company": """MERGE (o:Company {ticker: row.ticker})
SET o.name = coalesce(o.name, row.name),
    o.aliases = [a IN coalesce(o.aliases, []) WHERE NOT a IN row.aliases] + row.aliases""",
    "NamedCompany": """MERGE (o:NamedCompany {key: row.key})
SET o.name = coalesce(o.name, row.name),
    o.aliases = [a IN coalesce(o.aliases, []) WHERE NOT a IN row.aliases] + row.aliases""",
    "Risk": "MERGE (o:Risk {category: row.risk})",
}


def _filing_edge_query(edge_type: str, other_label: str, from_filer: bool) -> str:
    pattern = f"(c)-[r:{edge_type} {{evidence_id: row.evidence_id}}]->(o)"
    if not from_filer:
        pattern = f"(o)-[r:{edge_type} {{evidence_id: row.evidence_id}}]->(c)"
    return f"""
MERGE (c:Company {{ticker: $ticker}})
WITH c
UNWIND $rows AS row
{_MERGE_OTHER_NODE[other_label]}
MERGE {pattern}
SET r += row.evidence
"""


# $ticker or $key may be null, which matches nothing.
_FILING_EDGE_COLUMNS = """
       coalesce(c.ticker, c.name) AS company, type(r) AS edge_type,
       coalesce(startNode(r).ticker, startNode(r).name) AS source,
       coalesce(endNode(r).ticker, endNode(r).name, endNode(r).category) AS target,
       r.filer AS filer, r.accession AS accession, r.form_type AS form_type,
       r.filed_date AS filed_date, r.url AS url, r.chunk_id AS chunk_id,
       r.quote AS quote, r.passage AS passage
ORDER BY filed_date DESC, chunk_id
LIMIT $limit
"""

READ_FILING_EDGES = f"""
MATCH (c:Company|NamedCompany)-[r:{_ANY_FILING_EDGE}]-()
WHERE (c.ticker = $ticker OR c.key = $key OR $key IN c.aliases) AND type(r) IN $edge_types
RETURN DISTINCT {_FILING_EDGE_COLUMNS}
"""

# One company further out. Only companies count as the middle step: every
# filer shares the same few Risk nodes, so those would link everything.
READ_INDIRECT_FILING_EDGES = f"""
MATCH (c:Company|NamedCompany)-[:{_ANY_FILING_EDGE}]-(m:Company|NamedCompany)-[r:{_ANY_FILING_EDGE}]-(o)
WHERE (c.ticker = $ticker OR c.key = $key OR $key IN c.aliases) AND o <> c AND type(r) IN $edge_types
RETURN DISTINCT {_FILING_EDGE_COLUMNS}
"""


def _plain(value):
    # The driver can't serialize numpy scalars (the live 13F fallback can return them).
    return value.item() if hasattr(value, "item") else value


class GraphService:
    def __init__(self):
        # The driver is created lazily in _get_driver(), mirroring db.py.
        self.driver = None

    def is_configured(self) -> bool:
        """True if all three NEO4J_* env vars are set (says nothing about reachability)."""
        return bool(os.getenv("NEO4J_URI") and os.getenv("NEO4J_USERNAME") and os.getenv("NEO4J_PASSWORD"))

    def _get_driver(self):
        if self.driver is None:
            uri = os.getenv("NEO4J_URI")
            username = os.getenv("NEO4J_USERNAME")
            password = os.getenv("NEO4J_PASSWORD")
            if not (uri and username and password):
                print("GraphService: NEO4J_URI/NEO4J_USERNAME/NEO4J_PASSWORD not set; relationship graph disabled")
                return None
            self.driver = GraphDatabase.driver(
                uri,
                auth=(username, password),
                connection_timeout=CONNECTION_TIMEOUT_SECONDS,
                connection_acquisition_timeout=CONNECTION_TIMEOUT_SECONDS,
                # Before the first sync, every read logs "label does not exist" warnings.
                notifications_min_severity="OFF",
            )
        return self.driver

    def _write(self, query: str, params: dict) -> int:
        driver = self._get_driver()
        if driver is None:
            return 0
        driver.execute_query(query, params)
        return 1

    def check_connection(self) -> bool:
        """Returns True if the graph is configured and reachable, False otherwise."""
        try:
            driver = self._get_driver()
            if driver is None:
                return False
            driver.verify_connectivity()
            return True
        except Exception as e:
            print(f"GraphService: connection check failed: {type(e).__name__}: {e}")
            return False

    def upsert_company(self, ticker: str, name: str | None = None) -> int:
        """Upserts a Company node keyed by upper-cased ticker. Returns 1 on success, 0 on failure."""
        try:
            return self._write(UPSERT_COMPANY, {"ticker": ticker.upper(), "name": name})
        except Exception as e:
            print(f"GraphService: upsert_company({ticker}) failed: {e}")
            return 0

    def upsert_sector(self, name: str) -> int:
        """Upserts a Sector node keyed by name. Returns 1 on success, 0 on failure."""
        try:
            return self._write(UPSERT_SECTOR, {"name": name})
        except Exception as e:
            print(f"GraphService: upsert_sector({name}) failed: {e}")
            return 0

    def upsert_congress_member(self, name: str, chamber: str, party: str | None = None) -> int:
        """Upserts a CongressMember node keyed by name + chamber. Returns 1 on success, 0 on failure."""
        try:
            return self._write(UPSERT_CONGRESS_MEMBER, {"name": name, "chamber": chamber or "", "party": party})
        except Exception as e:
            print(f"GraphService: upsert_congress_member({name}) failed: {e}")
            return 0

    def upsert_institution(self, cik: str, name: str) -> int:
        """Upserts an Institution node keyed by CIK. Returns 1 on success, 0 on failure."""
        try:
            return self._write(UPSERT_INSTITUTION, {"cik": cik, "name": name})
        except Exception as e:
            print(f"GraphService: upsert_institution({cik}) failed: {e}")
            return 0

    def upsert_in_sector(self, ticker: str, sector: str) -> int:
        """Points a Company at its Sector, replacing any IN_SECTOR edge to a different sector. Returns 1/0."""
        try:
            return self._write(UPSERT_IN_SECTOR, {"ticker": ticker.upper(), "sector": sector})
        except Exception as e:
            print(f"GraphService: upsert_in_sector({ticker}, {sector}) failed: {e}")
            return 0

    def upsert_congress_trade(
        self,
        name: str,
        chamber: str,
        ticker: str,
        direction: str,
        trade_type: str,
        transaction_date: str,
        disclosure_date: str | None = None,
        amount: str | None = None,
    ) -> int:
        """
        Upserts a (CongressMember)-[:TRADED]->(Company) edge, keyed by both
        endpoints plus transaction_date + type so distinct trades stay
        distinct. trade_type is the raw disclosure type (stored as `type`);
        direction is "buy", "sell" or "other". Returns 1/0.
        """
        try:
            return self._write(UPSERT_CONGRESS_TRADE, {
                "name": name,
                "chamber": chamber or "",
                "ticker": ticker.upper(),
                "direction": direction,
                # MERGE can't match on a null property, so keys default to "".
                "type": trade_type or "",
                "transaction_date": transaction_date or "",
                "disclosure_date": disclosure_date,
                "amount": amount,
            })
        except Exception as e:
            print(f"GraphService: upsert_congress_trade({name}, {ticker}) failed: {e}")
            return 0

    def upsert_institution_trade(
        self,
        cik: str,
        ticker: str,
        direction: str,
        report_date: str,
        value_change=None,
        shares_change=None,
    ) -> int:
        """
        Upserts an (Institution)-[:TRADED]->(Company) edge, keyed by both
        endpoints plus report_date (one edge per 13F quarter). direction is
        "buy" or "sell". Returns 1/0.
        """
        try:
            return self._write(UPSERT_INSTITUTION_TRADE, {
                "cik": cik,
                "ticker": ticker.upper(),
                "direction": direction,
                "report_date": report_date or "",
                "value_change": _plain(value_change),
                "shares_change": _plain(shares_change),
            })
        except Exception as e:
            print(f"GraphService: upsert_institution_trade({cik}, {ticker}) failed: {e}")
            return 0

    def get_relationships(self, ticker: str) -> dict:
        """
        One ticker's sector, Congress trades (newest transaction_date first)
        and institution trades. Returns {} if the graph is unconfigured or
        unreachable; a ticker not in the graph gets sector None and empty lists.
        """
        try:
            driver = self._get_driver()
            if driver is None:
                return {}
            params = {"ticker": ticker.upper()}
            company, _, _ = driver.execute_query(READ_COMPANY, params)
            congress, _, _ = driver.execute_query(READ_CONGRESS_TRADES, params)
            institutions, _, _ = driver.execute_query(READ_INSTITUTION_TRADES, params)
            return {
                "ticker": ticker.upper(),
                "sector": company[0]["sector"] if company else None,
                "congress_trades": [r.data() for r in congress],
                "institution_trades": [r.data() for r in institutions],
            }
        except Exception as e:
            print(f"GraphService: get_relationships({ticker}) failed: {type(e).__name__}: {e}")
            return {}

    def get_filings_read(self, ticker: str | None = None) -> list[dict] | None:
        """
        Filings whose relationships are in the graph, as {ticker, accession,
        extraction_version}. None (not []) if the graph can't be read, so the
        sync never mistakes an outage for "nothing read yet".
        """
        try:
            driver = self._get_driver()
            if driver is None:
                return None
            records, _, _ = driver.execute_query(READ_FILINGS, {"ticker": ticker.upper() if ticker else None})
            return [r.data() for r in records]
        except Exception as e:
            print(f"GraphService: get_filings_read({ticker}) failed: {type(e).__name__}: {e}")
            return None

    def replace_filing_relationships(
        self, ticker: str, filing: dict, relationships: list[dict], extraction_version: int
    ) -> bool:
        """
        Stores one filing's relationships (from FilingRelationshipExtractor),
        replacing any stored earlier for that same filing. One transaction, so a
        failure leaves the previous version in place. Returns True on success.
        """
        ticker = ticker.upper()
        source = {
            "accession": filing["accessionNumber"],
            "form_type": filing.get("form") or "",
            "filed_date": filing.get("filingDate") or "",
            "url": filing["link"],
        }
        batches: dict[tuple, list[dict]] = {}
        for r in relationships:
            other_label = "Risk" if r["type"] == "exposed_to_risk" else "Company" if r["ticker"] else "NamedCompany"
            from_filer = r["type"] != "supplies" or r["filer_is_supplier"]
            batches.setdefault((FILING_EDGE_TYPES[r["type"]], other_label, from_filer), []).append({
                **{k: r.get(k) for k in ("evidence_id", "ticker", "key", "name", "aliases", "risk")},
                "evidence": {
                    **source,
                    "filer": ticker,
                    "chunk_id": r["chunk_id"],
                    "quote": r["quote"],
                    "passage": r["passage"],
                },
            })

        def write(tx):
            tx.run(DELETE_FILING_EDGES, accession=source["accession"], ticker=ticker).consume()
            for key, rows in batches.items():
                tx.run(_filing_edge_query(*key), ticker=ticker, rows=rows).consume()
            tx.run(UPSERT_FILING, ticker=ticker, extraction_version=extraction_version, **source).consume()

        try:
            driver = self._get_driver()
            if driver is None:
                return False
            with driver.session() as session:
                session.execute_write(write)
            return True
        except Exception as e:
            print(f"GraphService: replace_filing_relationships({ticker}, {source['accession']}) failed: "
                  f"{type(e).__name__}: {e}")
            return False

    def get_filing_relationships(
        self, ticker: str | None, key: str | None, types: list[str], indirect: bool = False, limit: int = 300
    ) -> list[dict] | None:
        """
        Filing-sourced edges touching one company, newest filing first. The
        company is matched by ticker, or by normalised name or alias (key).
        indirect=True returns the next step out instead: edges of the companies
        it is linked to. None if the graph can't be read, [] if there are none.
        """
        try:
            driver = self._get_driver()
            if driver is None:
                return None
            records, _, _ = driver.execute_query(
                READ_INDIRECT_FILING_EDGES if indirect else READ_FILING_EDGES,
                {"ticker": ticker, "key": key, "edge_types": [FILING_EDGE_TYPES[t] for t in types], "limit": limit},
            )
            return [{**r.data(), "type": r["edge_type"].lower()} for r in records]
        except Exception as e:
            print(f"GraphService: get_filing_relationships({ticker or key}) failed: {type(e).__name__}: {e}")
            return None
