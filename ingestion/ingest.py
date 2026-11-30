"""Phase 1 - Ingestion: download SEC filings and XBRL facts, and record a manifest.

What this script does, step by step:
  1. Reads the list of companies and forms from ingestion/sources.yaml.
  2. Resolves each ticker to its SEC CIK using the official ticker map.
  3. Reads each company's filing history (data.sec.gov submissions API) and picks
     the most recent filings of the requested forms (e.g. 1x 10-K, 3x 10-Q).
  4. Downloads each filing's primary HTML document to data/raw/<TICKER>/.
  5. Downloads the company's XBRL "companyfacts" JSON (structured financial
     numbers), used later as ground truth for the evaluation.
  6. Writes data/manifest.json with URL, dates, form, period and SHA-256 of every
     file. The manifest is the dataset version: same hashes = same dataset.

SEC fair-access rules respected here:
  - a descriptive User-Agent with a contact email (from .env, never hardcoded);
  - at most ~8 requests per second (SEC limit is 10).

Usage:
    python -m ingestion.ingest            # download what is missing
    python -m ingestion.ingest --force    # re-download everything
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

# --- Paths and constants -----------------------------------------------------

from app.config import DATA_DIR, MANIFEST_FILE, RAW_DIR  # noqa: E402  (DATA_DIR = ./data or /data in Docker)

ROOT = Path(__file__).resolve().parent.parent          # repository root
SOURCES_FILE = ROOT / "ingestion" / "sources.yaml"

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik10}.json"
COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json"
# Filing documents live under /Archives/edgar/data/<cik>/<accession without dashes>/<file>
DOCUMENT_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession_nodash}/{document}"

MIN_SECONDS_BETWEEN_REQUESTS = 0.125   # ~8 requests/second, below the SEC limit of 10
MAX_RETRIES = 3

log = logging.getLogger("ingest")


# --- HTTP client -------------------------------------------------------------

class SecClient:
    """Small wrapper around requests that adds the User-Agent, rate limiting and retries."""

    def __init__(self, user_agent: str):
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"})
        self._last_request = 0.0

    def get(self, url: str) -> requests.Response:
        for attempt in range(1, MAX_RETRIES + 1):
            # Rate limit: wait until enough time has passed since the previous request.
            wait = MIN_SECONDS_BETWEEN_REQUESTS - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()

            try:
                response = self.session.get(url, timeout=60)
            except requests.RequestException as exc:
                log.warning("Request failed (%s), attempt %d/%d: %s", exc.__class__.__name__, attempt, MAX_RETRIES, url)
            else:
                if response.status_code == 200:
                    return response
                # 429 = too many requests, 5xx = server problem: worth retrying. Anything else is not.
                if response.status_code != 429 and response.status_code < 500:
                    response.raise_for_status()
                log.warning("HTTP %d, attempt %d/%d: %s", response.status_code, attempt, MAX_RETRIES, url)
            time.sleep(2 ** attempt)  # exponential back-off: 2s, 4s, 8s
        raise RuntimeError(f"Giving up after {MAX_RETRIES} attempts: {url}")


# --- Pure helper functions (unit-tested in tests/test_ingest.py) -------------

def sha256_of(path: Path) -> str:
    """SHA-256 of a file, read in blocks so large files don't fill memory."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def select_filings(recent: dict, wanted_forms: dict[str, int]) -> list[dict]:
    """Pick the N most recent filings of each wanted form type.

    `recent` is the `filings.recent` object of the submissions API: a dict of
    parallel lists (form[i], filingDate[i], accessionNumber[i], ...), newest first.
    """
    remaining = dict(wanted_forms)
    selected = []
    for i, form in enumerate(recent["form"]):
        if remaining.get(form, 0) > 0:
            selected.append({
                "form": form,
                "accession": recent["accessionNumber"][i],
                "filing_date": recent["filingDate"][i],
                # reportDate = end of the period covered (empty for prospectuses).
                "period_end": recent["reportDate"][i] or None,
                "document": recent["primaryDocument"][i],
            })
            remaining[form] -= 1
    missing = {form: n for form, n in remaining.items() if n > 0}
    if missing:
        log.warning("Fewer filings found than requested: %s", missing)
    return selected


def document_url(cik: int, accession: str, document: str) -> str:
    return DOCUMENT_URL.format(cik=cik, accession_nodash=accession.replace("-", ""), document=document)


def local_filename(form: str, filing: dict) -> str:
    """e.g. 10-K_2026-01-25_0001045810-26-000021.htm (slashes in forms like S-1/A replaced)."""
    date = filing["period_end"] or filing["filing_date"]
    return f"{form.replace('/', '-')}_{date}_{filing['accession']}.htm"


# --- Main steps --------------------------------------------------------------

def load_user_agent() -> str:
    load_dotenv(ROOT / ".env")
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent or "@" not in user_agent:
        sys.exit("SEC_USER_AGENT is missing in .env. It must contain an app name and a contact email "
                 "(see .env.example).")
    if "example.com" in user_agent:
        sys.exit("SEC_USER_AGENT in .env still has the placeholder email. Put your real contact email.")
    return user_agent


def resolve_ciks(client: SecClient, tickers: list[str]) -> dict[str, dict]:
    """ticker -> {"cik": int, "title": str}, from the official SEC ticker map."""
    data = client.get(TICKERS_URL).json()
    by_ticker = {row["ticker"]: {"cik": int(row["cik_str"]), "title": row["title"]} for row in data.values()}
    unknown = [t for t in tickers if t not in by_ticker]
    if unknown:
        sys.exit(f"Tickers not found in SEC ticker map: {unknown}")
    return {t: by_ticker[t] for t in tickers}


def download(client: SecClient, url: str, path: Path, force: bool) -> None:
    if path.exists() and not force:
        log.info("  already downloaded: %s", path.relative_to(DATA_DIR))
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    response = client.get(url)
    path.write_bytes(response.content)
    log.info("  downloaded %s (%.1f MB)", path.relative_to(DATA_DIR), len(response.content) / 1e6)


def manifest_entry(kind: str, ticker: str, company: dict, url: str, path: Path, **extra) -> dict:
    return {
        "kind": kind,
        "ticker": ticker,
        "company": company["title"],
        "cik": company["cik"],
        **extra,
        "source_url": url,
        "local_path": path.relative_to(DATA_DIR).as_posix(),   # e.g. raw/NVDA/10-K_....htm
        "sha256": sha256_of(path),
        "size_bytes": path.stat().st_size,
    }


def run(force: bool = False) -> dict:
    client = SecClient(load_user_agent())
    sources = yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8"))["companies"]
    companies = resolve_ciks(client, [c["ticker"] for c in sources])

    entries = []
    for source in sources:
        ticker = source["ticker"]
        company = companies[ticker]
        cik10 = f"{company['cik']:010d}"          # APIs expect the CIK zero-padded to 10 digits
        log.info("%s (%s, CIK %s)", company["title"], ticker, cik10)

        submissions = client.get(SUBMISSIONS_URL.format(cik10=cik10)).json()
        fiscal_year_end = submissions.get("fiscalYearEnd")   # "MMDD", e.g. "0131"

        for filing in select_filings(submissions["filings"]["recent"], source["forms"]):
            url = document_url(company["cik"], filing["accession"], filing["document"])
            path = RAW_DIR / ticker / local_filename(filing["form"], filing)
            download(client, url, path, force)
            entries.append(manifest_entry(
                "filing", ticker, company, url, path,
                role=source["role"],
                form=filing["form"],
                accession=filing["accession"],
                filing_date=filing["filing_date"],
                period_end=filing["period_end"],
                fiscal_year_end=fiscal_year_end,
            ))

        url = COMPANYFACTS_URL.format(cik10=cik10)
        path = RAW_DIR / ticker / "companyfacts.json"
        download(client, url, path, force)
        entries.append(manifest_entry("xbrl_companyfacts", ticker, company, url, path))

    manifest = {
        # Snapshot date = when the knowledge base was built; shown in the UI sidebar.
        "snapshot_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "SEC EDGAR (public U.S. government data)",
        "files": entries,
    }
    MANIFEST_FILE.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_FILE.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    log.info("Wrote %s with %d files", MANIFEST_FILE, len(entries))
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="re-download files that already exist")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(force=args.force)


if __name__ == "__main__":
    main()
