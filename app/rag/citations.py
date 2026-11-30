"""Citation post-check: runs AFTER the answer is generated.

It does not change the answer; it produces warnings that the UI shows next to it
(human in the loop) and that the evaluation counts:
  - cited source ids that do not exist (e.g. [S7] when only 4 sources were given);
  - an answer with no citations at all;
  - numbers in the answer that cannot be found in the cited sources. These are
    often numbers the model calculated itself (growth rates, margins), which is
    exactly where small models make arithmetic mistakes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.rag.prompts import NOT_FOUND
from app.rag.retriever import Source

# A number with optional thousands separators/decimals and an optional unit after it.
# Numbers glued to letters are not quantities ("Form 424B4", "GB200", "Q3", "FY2026") -> skipped.
# Short units are accepted too ("$200,606M", "$1.5B"). The final look-ahead also stops a
# partial match such as "200" out of "200,606M".
NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9.,])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s*(%|percent\b|billion\b|million\b|thousand\b|bn\b|m\b|b\b)|(?![A-Za-z0-9]|[.,]\d))",
    re.IGNORECASE,
)
SCALE = {"billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "m": 1e6, "thousand": 1e3}


@dataclass
class CitationCheck:
    cited_ids: list[str] = field(default_factory=list)       # valid ids used in the answer, in order
    invalid_ids: list[str] = field(default_factory=list)
    not_found: bool = False                                  # model said "Not found in the filings."
    unverified_numbers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)        # human-readable, shown in the UI


def _numbers(text: str) -> list[tuple[str, float, str]]:
    """(original text, value, unit) for every number in the text."""
    out = []
    for match in NUMBER_RE.finditer(text):
        raw, unit = match.group(1), (match.group(2) or "").lower()
        out.append((match.group(0).strip(), float(raw.replace(",", "")), unit))
    return out


def _is_trivial(value: float, raw: str, unit: str) -> bool:
    """Years, day numbers and small counts are not worth checking."""
    if unit:
        return False
    if 1990 <= value <= 2100 and "." not in raw and "," not in raw:
        return True
    return value < 100 and "." not in raw


def _candidates(value: float, unit: str) -> list[float]:
    """The same quantity in the units filings use ($ in millions, raw dollars, as written)."""
    if unit in SCALE:
        return [value, value * SCALE[unit], value * SCALE[unit] / 1e6, value * SCALE[unit] / 1e3]
    return [value]


def _found_in(value: float, unit: str, source_values: list[float]) -> bool:
    for candidate in _candidates(value, unit):
        for s in source_values:
            # 0.5% tolerance covers rounding, e.g. "$215.9 billion" vs "$215,938" (millions).
            if abs(candidate - s) <= max(0.005 * abs(s), 0.051):
                return True
    return False


def check_answer(answer: str, sources: list[Source]) -> CitationCheck:
    check = CitationCheck()
    valid = {s.id for s in sources}

    # [S1], [S1, S3], [S1][S2] ...
    for group in re.findall(r"\[([^\]]+)\]", answer):
        for sid in re.findall(r"S\d+", group):
            target = check.cited_ids if sid in valid else check.invalid_ids
            if sid not in target:
                target.append(sid)

    check.not_found = NOT_FOUND.lower().rstrip(".") in answer.lower()
    if check.invalid_ids:
        check.warnings.append(f"The answer cites sources that do not exist: {', '.join(check.invalid_ids)}.")
    if not check.cited_ids and not check.not_found:
        check.warnings.append("The answer has no citations. Treat it as unverified.")

    # Numbers: compare with the cited sources (or with all sources if none were cited).
    cited = [s for s in sources if s.id in check.cited_ids] or sources
    source_values = [v for s in cited for _, v, _ in _numbers(s.text)]
    for raw, value, unit in _numbers(answer):
        if _is_trivial(value, raw, unit) or _found_in(value, unit, source_values):
            continue
        if raw not in check.unverified_numbers:
            check.unverified_numbers.append(raw)
    if check.unverified_numbers:
        check.warnings.append("These numbers could not be found in the cited sources (they may be calculated "
                              "or wrong, please verify): " + ", ".join(check.unverified_numbers) + ".")
    return check
