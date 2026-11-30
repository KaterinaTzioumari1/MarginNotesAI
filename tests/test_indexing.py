"""Unit tests for HTML cleaning, section splitting and chunking (no network, no model)."""

from ingestion.html_to_text import html_to_text
from ingestion.index import chunk_lines
from ingestion.sections import split_items, split_prospectus


def test_table_cells_are_joined_and_dollar_signs_reattached():
    html = """<html><body><div style="display:none"><ix:header>hidden xbrl</ix:header></div>
    <p>Revenue grew <span>strongly</span> this year.</p>
    <table><tr><td>Revenue</td><td>$</td><td>215,938</td><td>(</td><td>12</td><td>)</td><td>65</td><td>%</td></tr></table>
    </body></html>"""
    text = html_to_text(html)
    assert "hidden xbrl" not in text
    assert "Revenue grew strongly this year." in text          # inline tags don't break sentences
    assert "Revenue | $215,938 | (12) | 65%" in text


def test_10k_items_skip_toc_and_running_headers():
    text = "\n".join([
        "Item 1. | Business | 4",          # table of contents row -> ignored
        "Item 1A. | Risk Factors | 12",
        "PART I",
        "ITEM 1. BUSINESS",
        "We design chips.",
        "Item 1A",                          # running page header without title -> ignored
        "ITEM 1A. RISK FACTORS",
        "Competition is intense.",
        "Item 7. Management’s Discussion and Analysis",
        "Revenue was up.",
    ])
    sections = split_items(text, "10-K")
    labels = [s["section"] for s in sections]
    assert labels == ["Cover page", "Item 1. Business", "Item 1A. Risk Factors",
                      "Item 7. Management’s Discussion and Analysis"]
    assert sections[2]["text"].endswith("Competition is intense.")


def test_headings_laid_out_as_table_cells_are_recognised():
    text = "Item 1A. | Risk Factors | 6\nPART I\nItem 1. | Business\nWe sell.\nItem 1A. | Risk Factors\nRisky."
    labels = [s["section"] for s in split_items(text, "10-K")]
    assert labels == ["Cover page", "Item 1. Business", "Item 1A. Risk Factors"]


def test_10q_items_include_part():
    text = "PART I\nItem 1. Financial Statements\nx\nPART II\nItem 1. Legal Proceedings\ny"
    labels = [s["section"] for s in split_items(text, "10-Q")]
    # The "PART I" line before the first Item ends up in the cover page section.
    assert labels == ["Cover page", "Part I, Item 1. Financial Statements", "Part II, Item 1. Legal Proceedings"]


def test_prospectus_sections_from_toc_including_split_heading():
    text = "\n".join([
        "PROSPECTUS SUMMARY | 5",
        "RISK FACTORS | 30",
        "MANAGEMENT’S DISCUSSION AND ANALYSIS OF FINANCIAL CONDITION | 137",
        "PROSPECTUS SUMMARY",
        "We build AI.",
        "RISK FACTORS",
        "Many risks.",
        "MANAGEMENT'S DISCUSSION AND ANALYSIS",      # heading split over two lines
        "OF FINANCIAL CONDITION",
        "Revenue grew.",
    ])
    labels = [s["section"] for s in split_prospectus(text)]
    assert labels == ["Cover page", "Prospectus Summary", "Risk Factors",
                      "Management’s Discussion And Analysis Of Financial Condition"]


def test_chunks_respect_size_and_overlap():
    text = "\n".join(f"line {i} " + "word " * 8 for i in range(100))   # 100 lines x 10 words
    chunks = chunk_lines(text, chunk_words=100, overlap_words=20)
    assert all(len(c.split()) <= 100 for c in chunks)
    first, second = chunks[0].split("\n"), chunks[1].split("\n")
    assert second[:2] == first[-2:]          # last 2 lines (20 words) repeated as overlap
    assert "line 99" in chunks[-1]
