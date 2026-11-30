"""Retriever: find the filing passages (chunks) most relevant to a question.

Steps:
  1. Embed the question (same model as the index).
  2. For each company in scope (named in the question or chosen in the UI), fetch the
     closest chunks from ChromaDB, filtered by ticker. Searching per company keeps a
     comparison question ("Microsoft vs Amazon") from returning only one company.
  3. Keyword search for financial tables (hybrid retrieval): semantic search ranks
     number-heavy tables poorly (in testing, Amazon's income statement came 37th for
     "operating income"). When the question asks about a financial metric, chunks
     that contain the matching table row (e.g. "Operating income |") are fetched too.
  4. Re-rank: a small bonus when the document type matches the question, e.g. a
     "fiscal year" question prefers the 10-K (annual) over a 10-Q (quarterly),
     and for table chunks found by the keyword search. The best table chunk is
     always kept among the top 2 of its company, because tables score low in
     semantic search even when they hold exactly the number asked for.
  5. Pick the best chunks, alternating between companies, until MAX_SOURCES or the
     character budget is reached (a smaller prompt = faster answer on a CPU). The top 2
     chunks of each company are always included, even if that exceeds the budget a little.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from app.config import (CANDIDATES_PER_COMPANY, COLLECTION_NAME, CONTEXT_CHAR_BUDGET, FORM_BOOST, MAX_SOURCES,
                        open_chroma)
from app.rag.embedder import embed


@dataclass
class Source:
    id: str                       # "S1", "S2", ... as cited in the answer
    text: str                     # chunk text without its header line
    metadata: dict = field(default_factory=dict)
    similarity: float = 0.0       # cosine similarity to the question (0-1)


def preferred_form(question: str) -> str | None:
    """Which document type the question is about, if it says so."""
    q = question.lower()
    if re.search(r"\b(ipo|prospectus|s-1|424b\d?)\b", q):
        return "424B4"
    # Plurals count too ("their most recent quarters", "their latest fiscal years").
    if re.search(r"\b(10-?q|quarters?|quarterly|q[1-4])\b", q):
        return "10-Q"
    if re.search(r"\b(10-?k|annual|fiscal years?|full years?|last years?|fy ?\d{2,4})\b", q):
        return "10-K"
    return None


# Financial metric in the question -> how its row starts in the filings' tables.
# (Companies use different labels: "Total revenue", "Total net sales", "Revenue" ...)
METRIC_ROWS = {
    r"operating (income|margin|profit)|operating loss": ["Operating income |", "Operating income (loss) |"],
    r"net income|net profit|net loss|earnings": ["Net income |", "Net income (loss) |"],
    r"gross margin|gross profit": ["Gross margin |", "Total gross margin |"],
    r"\brevenue|\bsales\b|operating margin": ["Total revenue |", "Total net sales |", "Revenue |"],
    r"\bcash\b": ["Cash and cash equivalents |"],
    r"capital expenditure|capex|property and equipment": ["Additions to property and equipment |",
                                                          "Purchases of property and equipment |"],
    r"stock-based compensation|share-based compensation": ["Stock-based compensation |",
                                                           "Stock-based compensation expense |"],
    r"buyback|repurchase": ["Repurchases of common stock |", "Common stock repurchased |"],
    r"dividend": ["Common stock cash dividends paid |", "Dividends |"],
}
TABLE_CANDIDATES = 8
AMOUNT = re.compile(r"\d{1,3},\d{3}")      # an amount like 120,067 (tables are in $ millions)
LATEST = re.compile(r"\b(latest|most recent|current|newest|last quarter)\b", re.IGNORECASE)


def table_rows_for(question: str) -> list[str]:
    rows = []
    for pattern, labels in METRIC_ROWS.items():
        if re.search(pattern, question, re.IGNORECASE):
            rows += [label for label in labels if label not in rows]
    return rows


def has_amount_row(text: str, rows: list[str]) -> bool:
    """True if one of the metric rows in the chunk holds an amount (not only percentages).
    E.g. 'Net income | $120,067 | ...' counts; 'Net income | 55.6% | 55.8%' (a margin) does not."""
    return any(line.startswith(tuple(rows)) and AMOUNT.search(line) for line in text.split("\n"))


def keep_table_in_top(ranked: list[tuple[bool, "Source"]], position: int = 1) -> list["Source"]:
    """ranked = [(found_by_table_search, source), ...] best first.
    Move the best table chunk up to `position` (0-based) if it ranks lower."""
    table_index = next((i for i, (is_table, _) in enumerate(ranked) if is_table), None)
    if table_index is not None and table_index > position:
        ranked.insert(position, ranked.pop(table_index))
    return [source for _, source in ranked]


@lru_cache(maxsize=1)
def _collection():
    return open_chroma().get_collection(COLLECTION_NAME)


def _strip_header(text: str) -> str:
    """Chunks start with a 'Company | form | period | section' line; the prompt shows that as metadata."""
    return text.split("\n", 1)[1] if "\n" in text else text


def retrieve(question: str, tickers: list[str] | None = None) -> list[Source]:
    vector = embed([question])[0]
    form = preferred_form(question)
    rows = table_rows_for(question)
    groups = tickers or [None]                       # None = search all companies

    ranked_per_group = []
    for ticker in groups:
        where = {"ticker": ticker} if ticker else None
        # (query result, found_by_table_search)
        results = [(_collection().query(query_embeddings=[vector], n_results=CANDIDATES_PER_COMPANY, where=where), False)]
        if rows:   # keyword search: only chunks containing one of the table rows
            contains = [{"$contains": row} for row in rows]
            results.append((_collection().query(
                query_embeddings=[vector], n_results=TABLE_CANDIDATES, where=where,
                where_document=contains[0] if len(contains) == 1 else {"$or": contains}), True))

        # Merge both searches. A chunk found by BOTH keeps its "table" flag: the flag
        # must not be lost just because semantic search happened to find it first.
        found: dict[str, dict] = {}
        for result, is_table_search in results:
            for chunk_id, text, meta, distance in zip(result["ids"][0], result["documents"][0],
                                                      result["metadatas"][0], result["distances"][0]):
                body = _strip_header(text)
                # Only rows with real amounts count as a table hit (a margin table with
                # "Net income | 55.6%" misled the model into reading 55.6 as dollars).
                is_table = is_table_search and has_amount_row(body, rows)
                if chunk_id in found:
                    found[chunk_id]["is_table"] |= is_table
                    continue
                found[chunk_id] = {"is_table": is_table, "source": Source("", body, meta, 1.0 - distance)}

        # "latest / most recent": prefer the newest document (of the requested form, if any).
        newest = None
        if LATEST.search(question):
            periods = [i["source"].metadata["period_end"] or i["source"].metadata["filing_date"]
                       for i in found.values() if not form or i["source"].metadata["form"] == form]
            newest = max(periods, default=None)

        candidates = []
        for item in found.values():
            source = item["source"]
            meta = source.metadata
            score = (source.similarity
                     + (FORM_BOOST if item["is_table"] else 0.0)
                     + (FORM_BOOST if form and meta["form"] == form else 0.0)
                     + (FORM_BOOST if newest and (meta["period_end"] or meta["filing_date"]) == newest else 0.0))
            candidates.append((score, item["is_table"], source))
        candidates.sort(key=lambda item: item[0], reverse=True)
        ranked_per_group.append(keep_table_in_top([(is_table, s) for _, is_table, s in candidates]))

    # Round-robin over companies: best of each company first, then second best, ...
    selected, used_chars, rank = [], 0, 0
    while len(selected) < max(MAX_SOURCES, len(groups)) and any(rank < len(g) for g in ranked_per_group):
        for group in ranked_per_group:
            if rank >= len(group) or len(selected) >= max(MAX_SOURCES, len(groups)):
                continue
            source = group[rank]
            # The top 2 of every company always go in (the 2nd is often the table holding the
            # number asked for); the character budget only limits sources beyond those.
            guaranteed = rank < 2
            if not guaranteed and used_chars + len(source.text) > CONTEXT_CHAR_BUDGET:
                continue
            selected.append(source)
            used_chars += len(source.text)
        rank += 1

    for i, source in enumerate(selected, start=1):
        source.id = f"S{i}"
    return selected
