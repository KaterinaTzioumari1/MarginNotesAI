"""The fixed RAG pipeline: question -> checks -> retrieval -> prompt -> answer -> citation check.

It is a chatbot, not an agent: the steps are always the same and the LLM cannot
choose tools or take actions. The pipeline is split in two halves so that the UI
can stream the answer in between:

    prepared = prepare(question, companies)          # validation, scope, retrieval, prompt
    if prepared.status == "ready":
        text = <stream LLMClient().stream_chat(prepared.messages)>
        check = finalize(text, prepared)            # citation post-check

`answer()` runs everything in one go (used by the evaluation script).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.config import MIN_SIMILARITY, snapshot_date
from app.rag.citations import CitationCheck, check_answer
from app.rag.guardrails import check_scope, mentioned_tickers, validate_question
from app.rag.llm_client import GenerationStats, LLMClient
from app.rag.prompts import NOT_FOUND, build_messages
from app.rag.retriever import Source, retrieve

log = logging.getLogger("pipeline")


@dataclass
class Prepared:
    status: str                      # "ready" | "invalid" | "refused" | "not_found"
    question: str = ""
    message: str | None = None       # what to show the user when status != "ready"
    reason: str | None = None        # e.g. "too_long", "investment_advice", "low_similarity"
    tickers: list[str] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    messages: list[dict] = field(default_factory=list)


def prepare(question: str, company_filter: list[str] | None = None) -> Prepared:
    # 1. Input validation (empty, too long, invalid characters ...).
    valid = validate_question(question)
    if not valid.ok:
        return Prepared("invalid", question or "", valid.message, valid.reason)
    question = valid.text

    # 2. Scope: investment advice, live prices, prompt injection, other companies.
    scope = check_scope(question)
    if not scope.ok:
        # Privacy: log why, never what the user asked.
        log.info("Refused (%s), question length %d", scope.reason, len(question))
        return Prepared("refused", question, scope.message, scope.reason)

    # 3. Retrieval, limited to the companies chosen in the UI or named in the question.
    tickers = company_filter or mentioned_tickers(question)
    sources = retrieve(question, tickers)

    # 4. Relevance threshold: if nothing is similar enough, don't ask the LLM at all.
    best = max((s.similarity for s in sources), default=0.0)
    if best < MIN_SIMILARITY:
        log.info("Not found (best similarity %.3f), question length %d", best, len(question))
        return Prepared("not_found", question,
                        f"{NOT_FOUND} I could not find passages related to this question in the knowledge base "
                        f"(snapshot {snapshot_date()}). Try naming the company and the topic more specifically.",
                        "low_similarity", tickers, sources)

    # 5. Prompt with delimited, clearly labelled sources.
    return Prepared("ready", question, tickers=tickers, sources=sources,
                    messages=build_messages(question, sources))


def finalize(answer_text: str, prepared: Prepared) -> CitationCheck:
    return check_answer(answer_text, prepared.sources)


@dataclass
class Answer:
    status: str
    question: str
    text: str
    reason: str | None = None
    sources: list[Source] = field(default_factory=list)
    check: CitationCheck | None = None
    stats: GenerationStats | None = None


def answer(question: str, company_filter: list[str] | None = None, client: LLMClient | None = None) -> Answer:
    """Run the whole pipeline without streaming (evaluation, scripts)."""
    prepared = prepare(question, company_filter)
    if prepared.status != "ready":
        return Answer(prepared.status, prepared.question, prepared.message or "", prepared.reason, prepared.sources)
    client = client or LLMClient()
    text = client.chat(prepared.messages)
    return Answer("answered", prepared.question, text, None, prepared.sources,
                  finalize(text, prepared), client.last_stats)
