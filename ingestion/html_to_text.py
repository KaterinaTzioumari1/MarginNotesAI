"""Convert an SEC filing (inline-XBRL HTML) into clean plain text.

Why this is not just `soup.get_text()`:
  - Filings contain a hidden <ix:header> block with machine-readable XBRL data
    that is not part of the human-readable document -> removed.
  - Numbers are wrapped in inline <ix:nonFraction> tags inside sentences, so we
    must not insert line breaks around inline tags (it would split sentences).
  - Financial tables put "$", the number and ")" or "%" in separate cells. We turn
    each table row into one line "label | $1,234 | (56) | 12%" so that the
    LLM can still read the numbers in the right column order.
"""

from __future__ import annotations

import re
import warnings

from bs4 import BeautifulSoup, NavigableString, XMLParsedAsHTMLWarning

# Some filings start with an XML declaration; parsing them as HTML is intended.
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

# Tags after which the text should continue on a new line.
BLOCK_TAGS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "hr"}


def _clean(text: str) -> str:
    """Collapse whitespace (incl. non-breaking spaces) to single spaces."""
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def _row_to_line(cells: list[str]) -> str:
    """Join table cells into one line, re-attaching '$', ')' and '%' to their numbers."""
    merged: list[str] = []
    for cell in cells:
        if not cell:
            continue
        if merged and merged[-1] in ("$", "(", "$(", "($"):
            merged[-1] = merged[-1] + cell          # "$" + "1,234" -> "$1,234"
        elif merged and cell in (")", "%", ")%", "%)"):
            merged[-1] = merged[-1] + cell          # "(56" + ")" -> "(56)"
        else:
            merged.append(cell)
    return " | ".join(merged)


def _table_to_text(table) -> str:
    lines = []
    for row in table.find_all("tr"):
        line = _row_to_line([_clean(cell.get_text(" ")) for cell in row.find_all(["td", "th"])])
        if line:
            lines.append(line)
    return "\n".join(lines)


def html_to_text(html: str | bytes) -> str:
    soup = BeautifulSoup(html, "lxml")

    # 1. Remove non-content: scripts, styles, hidden XBRL header, hidden elements.
    for tag in soup(["script", "style", "ix:header", "head"]):
        tag.decompose()
    for tag in soup.find_all(style=re.compile(r"display\s*:\s*none", re.I)):
        tag.decompose()

    # 2. Replace each (innermost-first) table with its plain-text version.
    for table in reversed(soup.find_all("table")):
        table.replace_with(NavigableString("\n" + _table_to_text(table) + "\n"))

    # 3. Mark the end of block elements with a newline, then extract text.
    for tag in soup.find_all(BLOCK_TAGS):
        tag.append(NavigableString("\n"))
    text = soup.get_text("")

    # 4. Normalise whitespace line by line and drop empty lines and page numbers.
    lines = []
    for raw in text.split("\n"):
        line = re.sub(r"[ \t\xa0]+", " ", raw).strip()
        if not line or re.fullmatch(r"\d{1,3}", line) or line.lower() == "table of contents":
            continue
        lines.append(line)
    return "\n".join(lines)
