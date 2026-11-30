"""Phase 2 - Indexing: filings -> clean text -> sections -> chunks -> embeddings -> ChromaDB.

Steps for every filing listed in data/manifest.json:
  1. HTML -> plain text (ingestion/html_to_text.py), tables kept as "a | b | c" rows.
  2. Text -> sections: 10-K/10-Q Items, or prospectus chapters (ingestion/sections.py).
  3. Section -> overlapping chunks of ~CHUNK_WORDS words. A chunk never crosses a
     section boundary, so every chunk can be cited as "<filing>, <section>".
  4. Each chunk gets a one-line header (company, form, period, section) prepended.
     This puts the company name and period inside the embedded text, which helps
     retrieval for questions like "NVIDIA risks" even when the chunk itself only
     says "we" or "the Company".
  5. Chunks are embedded and stored in ChromaDB with their metadata.

The index is derived data, so it is rebuilt from scratch on every run.

Usage:
    python -m ingestion.index
"""

from __future__ import annotations

import json
import logging
import time
from collections import Counter
from datetime import datetime, timezone

from app.config import (CHROMA_DIR, CHUNK_WORDS, CHUNKS_FILE, COLLECTION_NAME, INDEX_INFO_FILE, data_file, open_chroma,
                        MANIFEST_FILE, OVERLAP_WORDS, ROOT, load_models_lock)
from app.rag.embedder import embed
from ingestion.html_to_text import html_to_text
from ingestion.sections import split_sections

log = logging.getLogger("index")


def chunk_lines(text: str, chunk_words: int = CHUNK_WORDS, overlap_words: int = OVERLAP_WORDS) -> list[str]:
    """Pack whole lines into chunks of at most ~chunk_words words.

    Lines are kept intact where possible (a table row stays on one line). The last
    lines of a chunk (up to overlap_words) are repeated at the start of the next
    chunk, so a sentence or table cut at a boundary is still seen in context.
    """
    # Very long lines (long paragraphs) are first cut into pieces of chunk_words words.
    lines = []
    for line in text.split("\n"):
        words = line.split()
        for start in range(0, len(words), chunk_words):
            lines.append(" ".join(words[start:start + chunk_words]))

    chunks, current, current_words = [], [], 0
    for line in lines:
        n = len(line.split())
        if current and current_words + n > chunk_words:
            chunks.append("\n".join(current))
            # Carry the tail of the finished chunk over as overlap.
            tail, tail_words = [], 0
            for previous in reversed(current):
                w = len(previous.split())
                if tail_words + w > overlap_words:
                    break
                tail.insert(0, previous)
                tail_words += w
            current, current_words = tail, tail_words
        current.append(line)
        current_words += n
    if current:
        chunks.append("\n".join(current))
    return chunks


def period_label(entry: dict) -> str:
    """Human-readable period, e.g. 'fiscal year ended 2026-01-25'."""
    if entry["form"] == "10-K":
        return f"fiscal year ended {entry['period_end']}"
    if entry["form"] == "10-Q":
        return f"quarter ended {entry['period_end']}"
    return f"IPO prospectus filed {entry['filing_date']}"


def build_chunks(entry: dict) -> list[dict]:
    """All chunks (text + metadata) of one filing."""
    text = html_to_text(data_file(entry["local_path"]).read_bytes())
    period = period_label(entry)
    chunks = []
    for section in split_sections(text, entry["form"]):
        header = f"{entry['company']} ({entry['ticker']}) | {entry['form']} | {period} | {section['section']}"
        for body in chunk_lines(section["text"]):
            chunks.append({
                "id": f"{entry['accession']}-{len(chunks):04d}",
                "text": f"{header}\n{body}",
                "metadata": {
                    "ticker": entry["ticker"],
                    "company": entry["company"],
                    "form": entry["form"],
                    "accession": entry["accession"],
                    "filing_date": entry["filing_date"],
                    "period_end": entry["period_end"] or "",   # ChromaDB metadata cannot be None
                    "fiscal_period": period,
                    "item": section["item"],
                    "section": section["section"],
                    "source_url": entry["source_url"],
                    "chunk_index": len(chunks),
                },
            })
    return chunks


def run() -> None:
    manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    filings = [f for f in manifest["files"] if f["kind"] == "filing"]

    # 1-4. Parse and chunk all filings.
    all_chunks = []
    for entry in filings:
        chunks = build_chunks(entry)
        sections = len({c["metadata"]["section"] for c in chunks})
        log.info("%-5s %-6s %-12s -> %3d sections, %4d chunks", entry["ticker"], entry["form"],
                 entry["period_end"] or entry["filing_date"], sections, len(chunks))
        all_chunks.extend(chunks)

    # 5. Embed (the slow part on CPU) and store in a fresh ChromaDB collection.
    log.info("Embedding %d chunks on CPU...", len(all_chunks))
    started = time.perf_counter()
    vectors = embed([c["text"] for c in all_chunks], show_progress=True)
    embed_seconds = time.perf_counter() - started

    client = open_chroma()          # telemetry off (see app/config.py)
    if COLLECTION_NAME in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION_NAME)
    collection = client.create_collection(
        COLLECTION_NAME,
        embedding_function=None,                       # we pass our own vectors
        configuration={"hnsw": {"space": "cosine"}},   # cosine similarity search
    )
    batch = 1000   # add in batches to keep memory use low
    for start in range(0, len(all_chunks), batch):
        part = all_chunks[start:start + batch]
        collection.add(
            ids=[c["id"] for c in part],
            documents=[c["text"] for c in part],
            metadatas=[c["metadata"] for c in part],
            embeddings=vectors[start:start + batch],
        )

    # Side files: every chunk as JSONL (evaluation, debugging) and a description of the build.
    with CHUNKS_FILE.open("w", encoding="utf-8") as f:
        for c in all_chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    info = {
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "snapshot_date": manifest["snapshot_date"],
        "embedding_model": load_models_lock()["embedding"],
        "chunk_words": CHUNK_WORDS,
        "overlap_words": OVERLAP_WORDS,
        "num_chunks": len(all_chunks),
        "chunks_per_ticker": dict(Counter(c["metadata"]["ticker"] for c in all_chunks)),
        "embedding_seconds": round(embed_seconds, 1),
    }
    INDEX_INFO_FILE.write_text(json.dumps(info, indent=2), encoding="utf-8")
    log.info("Indexed %d chunks in %.0fs -> %s", len(all_chunks), embed_seconds, CHROMA_DIR)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for noisy in ("httpx", "huggingface_hub", "sentence_transformers"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    run()
