"""Tests for the evaluation scoring helpers (no LLM needed)."""

from evaluation.run_eval import number_in_answer, truth_value


def test_truth_from_xbrl_and_by_hand():
    nvda = {"ticker": "NVDA", "concept": "Revenues", "end": "2026-01-25", "duration": "Y"}
    assert truth_value(nvda) == 215_938_000_000
    assert truth_value({"ticker": "ANT", "value": 83.0}) == 83.0


def test_trick_question_judged_by_content_not_opening_phrase():
    from app.rag.citations import CitationCheck
    from app.rag.pipeline import Answer
    from app.rag.retriever import Source
    from evaluation.run_eval import score

    item = {"expect": "answer", "accept": ["answer", "abstain"], "keywords": ["prospectus"], "expect_tickers": ["ANT"]}
    source = Source("S1", "text", {"ticker": "ANT"}, 0.9)
    good = Answer("answered", "q", "Not found in the filings. Anthropic only filed an IPO prospectus [S1].",
                  sources=[source], check=CitationCheck(cited_ids=["S1"], not_found=True))
    bad = Answer("answered", "q", "Not found in the filings.", sources=[source], check=CitationCheck(not_found=True))
    assert score(item, good)["passed"]
    assert not score(item, bad)["passed"]


def test_numbers_are_matched_in_any_common_unit():
    value = 215_938_000_000
    assert number_in_answer(value, "Revenue was $215.9 billion.")
    assert number_in_answer(value, "Revenue | $215,938 (in millions)")
    assert number_in_answer(value, "Revenue was $215,938 million.")
    assert not number_in_answer(value, "Revenue was $130.5 billion.")
    assert number_in_answer(4.9, "Diluted EPS was $4.90.")
