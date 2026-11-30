"""Unit tests for the pure helper functions of ingestion/ingest.py (no network needed)."""

from ingestion.ingest import document_url, local_filename, select_filings

# A tiny fake of the submissions API `filings.recent` object (newest first).
RECENT = {
    "form":            ["10-Q",       "8-K",        "10-Q",       "10-K",       "10-K/A",     "10-Q"],
    "filingDate":      ["2026-08-26", "2026-06-01", "2026-05-20", "2026-02-25", "2026-02-01", "2025-11-19"],
    "reportDate":      ["2026-07-26", "2026-06-01", "2026-04-26", "2026-01-25", "2025-01-26", "2025-10-26"],
    "accessionNumber": ["a-1",        "a-2",        "a-3",        "a-4",        "a-5",        "a-6"],
    "primaryDocument": ["q2.htm",     "8k.htm",     "q1.htm",     "k.htm",      "ka.htm",     "q3.htm"],
}


def test_select_filings_picks_most_recent_of_each_form():
    selected = select_filings(RECENT, {"10-K": 1, "10-Q": 2})
    assert [(f["form"], f["accession"]) for f in selected] == [("10-Q", "a-1"), ("10-Q", "a-3"), ("10-K", "a-4")]


def test_select_filings_ignores_amendments_and_other_forms():
    selected = select_filings(RECENT, {"10-K": 5})
    assert [f["accession"] for f in selected] == ["a-4"]   # 10-K/A is not a 10-K


def test_empty_report_date_becomes_none():
    recent = {"form": ["424B4"], "filingDate": ["2026-11-19"], "reportDate": [""],
              "accessionNumber": ["x-1"], "primaryDocument": ["p.htm"]}
    filing = select_filings(recent, {"424B4": 1})[0]
    assert filing["period_end"] is None
    assert local_filename("424B4", filing) == "424B4_2026-11-19_x-1.htm"   # falls back to filing date


def test_document_url_removes_dashes_from_accession():
    url = document_url(1045810, "0001045810-26-000021", "nvda-20260125.htm")
    assert url == "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/nvda-20260125.htm"


def test_manifest_paths_are_relative_to_data_dir_old_and_new_format():
    from app.config import DATA_DIR, data_file
    assert data_file("raw/NVDA/10-K.htm") == DATA_DIR / "raw" / "NVDA" / "10-K.htm"
    assert data_file("data/raw/NVDA/10-K.htm") == DATA_DIR / "raw" / "NVDA" / "10-K.htm"   # older manifests


def test_local_filename_replaces_slash_in_form():
    filing = {"period_end": None, "filing_date": "2026-11-17", "accession": "x-2"}
    assert local_filename("S-1/A", filing) == "S-1-A_2026-11-17_x-2.htm"
