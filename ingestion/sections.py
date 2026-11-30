"""Split the plain text of a filing into its sections.

- 10-K / 10-Q: sections are the SEC "Items" (Item 1A Risk Factors, Item 7 MD&A ...).
  10-Q items repeat across Part I and Part II (both have an "Item 1"), so the
  Part is tracked too.
- Prospectus (S-1 / 424B4): no Items; section titles are read from the
  document's own table of contents and then located in the body.

Each section is returned as a dict: {"item": short code, "section": readable label, "text": ...}.
"""

from __future__ import annotations

import re
import string

# "Item 7. Management's Discussion..." / "ITEM 1A. RISK FACTORS" / "Item 1C Cybersecurity".
# A real title (starting with a capital letter or "[") is required after the number, which
# skips running page headers such as "Item 1A" or "Item 1B, 1C".
ITEM_RE = re.compile(r"^item\s+(\d{1,2}[a-c]?)\s*[.:–—-]?\s+([A-Z\[].*)$", re.IGNORECASE)
PART_RE = re.compile(r"^part\s+(iv|iii|ii|i)\b", re.IGNORECASE)
# Table-of-contents row produced by html_to_text: "RISK FACTORS | 30" or "... | F-1".
TOC_ROW_RE = re.compile(r"^(.+?)\s*\|\s*(F-)?\d{1,3}$")


def _title_case(text: str) -> str:
    """'RISK FACTORS' -> 'Risk Factors' (capwords keeps "Management's" correct)."""
    return string.capwords(text.lower()) if text.isupper() else text


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("’", "'")).strip().upper()


def split_items(text: str, form: str) -> list[dict]:
    """Split a 10-K or 10-Q into Items."""
    lines = text.split("\n")
    is_10q = form.startswith("10-Q")
    part = None
    starts = []          # (line index, item code, label)
    seen = set()

    for i, line in enumerate(lines):
        if len(line) > 200:
            continue
        if "|" in line:
            # Table of contents rows end with a page number ("Item 1A. | Risk Factors | 6") -> skip.
            # Some filers (e.g. Amazon) lay out real headings as a 2-cell table
            # ("Item 1A. | Risk Factors") -> join the cells and treat it as a heading.
            if re.search(r"\|\s*\d{1,3}$", line):
                continue
            line = line.replace(" | ", " ")
        if m := PART_RE.match(line):
            part = m.group(1).upper()
            continue
        if m := ITEM_RE.match(line):
            code = m.group(1).upper()
            key = (part if is_10q else None, code)
            if key in seen:                  # repeated heading -> same section continues
                continue
            seen.add(key)
            title = _title_case(m.group(2).strip())[:90]
            label = f"Item {code}. {title}"
            if is_10q and part:
                label = f"Part {part}, {label}"
            starts.append((i, code, label))

    return _cut(lines, starts)


def split_prospectus(text: str) -> list[dict]:
    """Split an S-1 / 424B prospectus using the titles listed in its table of contents."""
    lines = text.split("\n")

    # 1. Read the table of contents (upper-case titles followed by a page number).
    titles, toc_end = [], 0
    for i, line in enumerate(lines[:400]):
        m = TOC_ROW_RE.match(line)
        if m and m.group(1).isupper():
            titles.append(m.group(1).strip())
            toc_end = i

    # 2. Find each title in the body, in order. Some headings are split over two
    #    lines, so a line that is a long enough prefix of the title also counts.
    starts, cursor = [], toc_end + 1
    for title in titles:
        target = _norm(title)
        for i in range(cursor, len(lines)):
            candidate = _norm(lines[i])
            if candidate == target or (len(candidate) >= 12 and lines[i].isupper() and target.startswith(candidate)):
                starts.append((i, "", _title_case(title)))
                cursor = i + 1
                break
        # Not found -> its text simply stays in the previous section.

    return _cut(lines, starts)


def _cut(lines: list[str], starts: list[tuple[int, str, str]]) -> list[dict]:
    """Turn heading positions into sections; text before the first heading = cover page."""
    sections = []
    bounds = [(0, "", "Cover page")] + starts if (not starts or starts[0][0] > 0) else starts
    for n, (start, code, label) in enumerate(bounds):
        end = bounds[n + 1][0] if n + 1 < len(bounds) else len(lines)
        body = "\n".join(lines[start:end]).strip()
        if body:
            sections.append({"item": code, "section": label, "text": body})
    return sections


def split_sections(text: str, form: str) -> list[dict]:
    if form in ("10-K", "10-Q"):
        sections = split_items(text, form)
    else:
        sections = split_prospectus(text)
    # Fallback: if no headings were recognised, keep the whole document as one section.
    return sections if len(sections) > 1 else [{"item": "", "section": "Full document", "text": text}]
