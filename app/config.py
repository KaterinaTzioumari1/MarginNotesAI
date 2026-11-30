"""Central configuration: file locations and tunable settings.

Paths can be overridden with environment variables so that the same code works
on a laptop (repo folders) and inside Docker (mounted volumes).
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
MODELS_DIR = Path(os.getenv("MODELS_DIR", ROOT / "models"))

RAW_DIR = DATA_DIR / "raw"                       # downloaded filings + XBRL facts
MANIFEST_FILE = DATA_DIR / "manifest.json"       # written by ingestion/ingest.py
CHROMA_DIR = DATA_DIR / "chroma"                 # ChromaDB persistent storage
CHUNKS_FILE = DATA_DIR / "chunks.jsonl"          # every chunk as JSON (for evaluation / debugging)
INDEX_INFO_FILE = DATA_DIR / "index_info.json"   # how the index was built
MODELS_LOCK_FILE = ROOT / "models.lock"

COLLECTION_NAME = "filings"


def data_file(local_path: str) -> Path:
    """Absolute path of a file listed in manifest.json ("local_path" is relative to DATA_DIR).
    Older manifests stored "data/raw/..." (relative to the repo); that form is still accepted."""
    return DATA_DIR / local_path.removeprefix("data/")


def open_chroma():
    """The ChromaDB client used everywhere (indexing and retrieval).

    ChromaDB sends anonymous usage telemetry (PostHog) by default. It is switched off:
    Margin Notes AI promises that no data leaves the machine.
    """
    import chromadb
    from chromadb.config import Settings
    return chromadb.PersistentClient(path=str(CHROMA_DIR), settings=Settings(anonymized_telemetry=False))

# Chunking. Smaller than the usual 800-1000 tokens on purpose: the LLM runs on a
# CPU, where every extra prompt token adds to the time-to-first-token.
CHUNK_WORDS = 350        # ~450-500 tokens
OVERLAP_WORDS = 50       # words repeated between consecutive chunks of a section


# LLM server (llama.cpp, OpenAI-compatible API). In Docker the host is the service name "llm".
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://localhost:8080/v1")
# Shared secret between the app and llama.cpp (production: required; dev/local: optional).
# llama.cpp rejects requests without it; only its /health endpoint stays public.
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_TIMEOUT_SECONDS = 300          # CPU inference can be slow; don't give up too early
LLM_MAX_TOKENS = 700               # upper limit for one answer

# Sampling: the model card's recommended "non-thinking" settings for Qwen3.5,
# except a lower temperature for factual, more repeatable answers.
# A fixed seed makes the random choices repeatable: the same question with the same
# model on the same machine gives the same answer (reproducible evaluation).
LLM_SAMPLING = {
    "temperature": 0.3,
    "top_p": 0.8,
    "top_k": 20,
    "min_p": 0.0,
    "presence_penalty": 1.5,
    "seed": int(os.getenv("LLM_SEED", "42")),
}


# --- RAG settings (Phase 4) ---------------------------------------------------
# Calibrated on sample questions: questions answerable from the filings scored
# 0.865-0.918 (top cosine similarity), unrelated questions 0.739-0.789.
MIN_SIMILARITY = 0.82
MAX_SOURCES = 4                # chunks given to the LLM
CONTEXT_CHAR_BUDGET = 8000     # ~2,000 tokens (~3.9 chars/token); keeps time-to-first-token low on CPU
CANDIDATES_PER_COMPANY = 12    # chunks fetched from ChromaDB before re-ranking
FORM_BOOST = 0.03              # re-ranking bonus when the form matches the question (e.g. "fiscal year" -> 10-K)

MIN_QUESTION_CHARS = 5
MAX_QUESTION_CHARS = 500

# Companies in the knowledge base. Aliases are matched case-insensitively as whole
# words; tickers are matched only in capitals (so the word "ant" is not ANT).
COMPANIES = {
    "NVDA": {"name": "NVIDIA", "aliases": ["nvidia", "geforce", "cuda", "blackwell"]},
    "MSFT": {"name": "Microsoft", "aliases": ["microsoft", "azure", "xbox", "linkedin", "copilot"]},
    "AMZN": {"name": "Amazon", "aliases": ["amazon", "aws", "amazon web services"]},
    "AAPL": {"name": "Apple", "aliases": ["apple", "iphone", "ipad", "macbook"]},
    "ANT": {"name": "Anthropic", "aliases": ["anthropic", "claude"]},
}

# Well-known companies that are NOT in the knowledge base (for a clear "not covered" message).
OTHER_COMPANIES = ["tesla", "google", "alphabet", "meta", "facebook", "openai", "intel", "amd",
                   "netflix", "oracle", "ibm", "samsung", "tsmc", "broadcom", "qualcomm", "salesforce"]


# --- Web app (Phase 5) ---------------------------------------------------------
APP_NAME = "Margin Notes AI"
APP_TAGLINE = "Plain-English explanations of SEC filings, with sources."
WEB_DIR = ROOT / "app" / "web"                       # HTML / CSS / JS served by app/server.py
FEEDBACK_DB = DATA_DIR / "feedback.sqlite3"
FEEDBACK_RETENTION_DAYS = int(os.getenv("FEEDBACK_RETENTION_DAYS", "180"))   # older feedback is deleted
EULA_FILE = ROOT / "EULA.md"                         # shown at /terms
ANSWER_CACHE_SIZE = 500     # recent answers kept in memory until (and only if) feedback arrives
# Response cache: an identical prompt (same question, same retrieved sources, same model and
# settings) is answered instantly instead of being generated again. In memory only.
RESPONSE_CACHE_SIZE = 200

# Suggested questions shown to the user (3 on the welcome page, 3 after every answer).
# A fixed, hand-picked list of questions the filings can answer: generating suggestions
# with the LLM would add many seconds per answer on a CPU.
# Per company: 2 business questions + 2 shareholder questions (EPS, buybacks, dividends, IPO ...).
# Each one was checked: it passes the guardrails and retrieves passages that contain the answer.
SUGGESTED_QUESTIONS = {
    "NVDA": ["How did NVIDIA's data center revenue change in its last fiscal year?",
             "What does NVIDIA say about export controls on sales to China?",
             "What were NVIDIA's earnings per share in its last fiscal year?",
             "How much stock did NVIDIA buy back in its last fiscal year?"],
    "MSFT": ["How fast did Azure grow in Microsoft's most recent quarter?",
             "What does Microsoft say about its partnership with OpenAI?",
             "What dividend does Microsoft pay per share?",
             "How much did Microsoft spend on share repurchases in its last fiscal year?"],
    "AMZN": ["What was AWS operating income in the most recent quarter?",
             "What does Amazon say about its investment in Anthropic?",
             "How much stock-based compensation did Amazon record?",
             "What are the main risks Amazon describes?"],
    "AAPL": ["What are the main risks Apple mentions about China?",
             "How did iPhone net sales change in Apple's last fiscal year?",
             "How much did Apple spend on share buybacks in its last fiscal year?",
             "What does Apple say could make its stock price volatile?"],
    "ANT": ["What does Anthropic say about its biggest risks in its IPO prospectus?",
            "How is Anthropic governed as a public benefit corporation?",
            "At what price did Anthropic sell shares in its IPO, and how many?",
            "What voting rights do Anthropic's different classes of shares have?"],
}
LLM_MODEL_KEY = os.getenv("LLM_MODEL_KEY", "primary")   # which models.lock entry the server runs (for display)


def snapshot_date() -> str:
    """Date the knowledge base was downloaded (from data/manifest.json)."""
    import json
    try:
        return json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))["snapshot_date"]
    except (OSError, KeyError, ValueError):
        return "unknown"


def load_models_lock() -> dict:
    return yaml.safe_load(MODELS_LOCK_FILE.read_text(encoding="utf-8"))
