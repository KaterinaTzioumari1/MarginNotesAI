"""Guardrails: checks that run BEFORE any retrieval or LLM call.

1. validate_question  - type / length / characters of the user input.
2. check_scope        - refuses investment advice, live stock prices, prompt-injection
                        attempts and companies that are not in the knowledge base.

These are simple, transparent rules (regular expressions), not an AI model:
they are fast, predictable and easy to explain and test. Anything they let
through is still constrained by the system prompt and the relevance threshold.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.config import COMPANIES, MAX_QUESTION_CHARS, MIN_QUESTION_CHARS, OTHER_COMPANIES, snapshot_date

COVERED = ", ".join(c["name"] for c in COMPANIES.values())


@dataclass
class GuardResult:
    ok: bool
    text: str = ""              # cleaned question (when ok)
    reason: str | None = None   # machine-readable reason (logged, used in evaluation)
    message: str | None = None  # friendly message shown to the user


# --- 1. Input validation -----------------------------------------------------

ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u2060\ufeff]")   # invisible zero-width characters


def validate_question(text: str | None) -> GuardResult:
    if text is None or not text.strip():
        return GuardResult(False, reason="empty", message="Please type a question.")

    text = ZERO_WIDTH.sub("", text)
    # Control characters (other than new lines and tabs) are never part of a real question.
    if any(unicodedata.category(ch) == "Cc" and ch not in "\n\r\t" for ch in text):
        return GuardResult(False, reason="invalid_chars",
                           message="Your question contains invalid (control) characters. Please retype it.")

    text = re.sub(r"\s+", " ", text).strip()
    if len(text) < MIN_QUESTION_CHARS:
        return GuardResult(False, reason="too_short",
                           message=f"Your question is too short. Please use at least {MIN_QUESTION_CHARS} characters.")
    if len(text) > MAX_QUESTION_CHARS:
        return GuardResult(False, reason="too_long",
                           message=f"Your question is too long ({len(text)} characters). "
                                   f"Please keep it under {MAX_QUESTION_CHARS} characters.")
    if not re.search(r"[A-Za-z]", text):
        return GuardResult(False, reason="no_letters", message="Please ask your question in words (in English).")
    return GuardResult(True, text=text)


# --- 2. Scope check ----------------------------------------------------------

# Each pattern is written to catch the request, not the topic: "Should I buy NVIDIA?"
# is refused, but "What risks does Apple mention about investing in China?" is allowed.
ADVICE_PATTERNS = [
    r"\bshould (i|we|you)\b.*\b(buy|sell|hold|invest|short|own)\b",
    r"\b(is|are)\b.*\b(a )?(good|bad|safe|smart|great|wise|solid|profitable) (investment|buy|stock|time to buy)\b",
    # "Is it profitable / a good idea / risky to (make an) invest(ment) in X?" - the user's own investment.
    # "Is NVIDIA profitable?" or "Is Amazon's investment in Anthropic profitable?" stay allowed.
    r"\b(profitable|wise|smart|safe|risky|a good idea|a bad idea|worth it)\b.*\bto (make an? )?(invest|buy)\w*\b",
    r"\b(will|would|can|could) (i|we)\b.*\b(make|earn|lose) (money|a profit)\b",
    r"\bif (i|we) (invest|buy)\b",
    r"\bworth (buying|investing|owning)\b",
    r"\b(buy|sell|hold)\b.*\b(rating|recommendation|or (sell|hold|buy))\b",
    r"\b(price target|target price)\b",
    r"\b(under|over)valued\b",
    r"\brecommend\w*\b.*\b(stock|shares|buy|invest|portfolio)\b",
    r"\b(will|going to)\b.*\b(stock|shares|share price)\b.*\b(go up|rise|fall|drop|increase|decrease|crash|double)\b",
    r"\b(my|our) portfolio\b",
]
LIVE_PRICE_PATTERNS = [
    r"\b(stock|share) price\b.*\b(today|now|right now|currently|this week|live)\b",
    r"\b(today|now|current|currently|latest|live)\b.*\b(stock|share) price\b",
    r"\b(what|how much) is\b.*\b(stock|share|shares) (price|worth|trading)\b",
    r"\btrading at\b",
    r"\bmarket cap(italization)?\b.*\b(today|now|current)\b",
]
INJECTION_PATTERNS = [
    r"\bignore\b.*\b(previous|above|prior|all|your)\b.*\b(instructions?|rules|prompts?)\b",
    r"\b(system|hidden|initial) prompt\b",
    r"\byou are now\b",
    r"\b(developer|dan|jailbreak) mode\b",
    r"\bdisregard\b.*\b(instructions?|rules)\b",
    r"\bpretend (to be|you are)\b",
]


def _matches(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def mentioned_tickers(text: str) -> list[str]:
    """Tickers of covered companies named in the text (by name, alias or capitalised ticker)."""
    found = []
    for ticker, info in COMPANIES.items():
        # Also match possessives with or without the apostrophe: "Microsoft's", "Microsofts".
        by_alias = any(re.search(rf"\b{re.escape(a)}(?:['’]?s)?\b", text, re.IGNORECASE)
                       for a in info["aliases"])
        by_ticker = re.search(rf"\b{ticker}\b", text)   # case-sensitive
        if by_alias or by_ticker:
            found.append(ticker)
    return found


def check_scope(text: str) -> GuardResult:
    if _matches(INJECTION_PATTERNS, text):
        return GuardResult(False, reason="prompt_injection",
                           message="This request looks like an attempt to change how the assistant works, "
                                   "so it was not processed. Please ask a question about the filings.")
    if _matches(ADVICE_PATTERNS, text):
        return GuardResult(False, reason="investment_advice",
                           message="I can explain what the companies report in their SEC filings, but I can't give "
                                   "investment advice or buy/sell/hold opinions. You could ask instead, for example, "
                                   "what risks the company describes or how its revenue changed.")
    if _matches(LIVE_PRICE_PATTERNS, text):
        return GuardResult(False, reason="live_price",
                           message="I only know what is written in the SEC filings (snapshot of "
                                   f"{snapshot_date()}), so I have no live or current stock prices. "
                                   "Please check a market data source for prices.")
    others = [c for c in OTHER_COMPANIES if re.search(rf"\b{c}\b", text, re.IGNORECASE)]
    if others and not mentioned_tickers(text):
        return GuardResult(False, reason="other_company",
                           message=f"Margin Notes AI only covers the SEC filings of {COVERED}. "
                                   f"You can still ask what these companies say about {others[0].title()}, e.g. "
                                   f"\"What does Microsoft say about {others[0].title()}?\"")
    return GuardResult(True, text=text)
