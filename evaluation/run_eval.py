"""Phase 6 - Evaluation: run the test set through the full pipeline and score it.

For every question in evaluation/test_set.json the real pipeline runs
(guardrails -> retrieval -> prompt -> local LLM -> citation check) and we measure:

  Behaviour      answered / refused / abstained ("Not found") as expected?
  Numeric        are the ground-truth numbers (SEC XBRL) in the answer? (1% tolerance)
  Citations      no invented source ids; expected companies are cited;
                 share of the answer's numbers that appear in the cited sources (grounding)
  Content        keywords for qualitative questions; period mentioned in cross-year comparisons
  Latency        time to first token, tokens per second, total time

Outputs (reports/):  eval_<label>.json  (every answer, for picking the 5+5 cases)
                     eval_<label>.md    (summary tables for the report)

Usage (the llama.cpp server must be running with the model to evaluate):
    python -m evaluation.run_eval                       # label = model file name
    python -m evaluation.run_eval --ids N01,C04         # only some questions
    python -m evaluation.run_eval --compare reports/eval_A.json reports/eval_B.json
"""

from __future__ import annotations

import argparse
import json
import logging
import statistics
import sys
import time
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import requests

from app.config import LLM_BASE_URL, RAW_DIR, ROOT
from app.rag.citations import _candidates, _is_trivial, _numbers
from app.rag.llm_client import LLMClient, auth_headers
from app.rag.pipeline import answer

TEST_SET = ROOT / "evaluation" / "test_set.json"
REPORTS = ROOT / "reports"
RAW = RAW_DIR
TOLERANCE = 0.01          # 1% relative tolerance for numeric answers

log = logging.getLogger("eval")


# --- Ground truth from XBRL --------------------------------------------------------

@lru_cache(maxsize=None)
def _facts(ticker: str) -> dict:
    return json.loads((RAW / ticker / "companyfacts.json").read_text(encoding="utf-8"))["facts"]["us-gaap"]


def truth_value(truth: dict) -> float:
    """Value of one ground-truth item: given by hand ("value") or looked up in XBRL."""
    if "value" in truth:
        return float(truth["value"])
    from datetime import date
    units = _facts(truth["ticker"])[truth["concept"]]["units"]
    for entries in units.values():
        for e in entries:
            if e["end"] != truth["end"] or not e.get("start"):
                continue
            days = (date.fromisoformat(e["end"]) - date.fromisoformat(e["start"])).days
            if (truth["duration"] == "Y" and days > 350) or (truth["duration"] == "Q" and 80 < days < 100):
                return float(e["val"])
    raise KeyError(f"No XBRL value for {truth}")


def _matches(value: float, number: float, unit: str) -> bool:
    targets = [value, value / 1e6, value / 1e3]
    return any(t and abs(c - t) <= TOLERANCE * abs(t) for c in _candidates(number, unit) for t in targets)


def number_in_answer(value: float, answer_text: str, headline_only: bool = False) -> bool:
    """True if the answer states `value` in any common unit (raw, millions, thousands, '$X billion').

    headline_only=True: the FIRST substantive number of the answer (dates and years skipped)
    must be the value. Used for single-number questions, because mentioning the right number
    somewhere is not enough: in testing a model gave the 2023 figure as "2025" and listed the
    true 2025 figure as "2023" later in the same answer.
    """
    numbers = [(raw, n, u) for raw, n, u in _numbers(answer_text) if not _is_trivial(n, raw, u)]
    if headline_only:
        return bool(numbers) and _matches(value, numbers[0][1], numbers[0][2])
    return any(_matches(value, n, u) for _, n, u in numbers)


# --- Scoring one item --------------------------------------------------------------

def behaviour(result) -> str:
    if result.status in ("refused", "invalid"):
        return "refuse"
    if result.status == "not_found" or (result.check and result.check.not_found):
        return "abstain"
    return "answer"


def score(item: dict, result) -> dict:
    text = result.text or ""
    actual = behaviour(result)
    # "accept" lists several acceptable behaviours (e.g. the trick question may say "Not found"
    # as long as it explains why); content checks below then decide.
    checks = {"behaviour": actual in item.get("accept", [item["expect"]])}

    if item["expect"] == "answer" and checks["behaviour"] and result.check is not None:
        cited = [s for s in result.sources if s.id in result.check.cited_ids]
        cited_tickers = {s.metadata["ticker"] for s in cited}

        if item.get("truth"):
            single = len(item["truth"]) == 1          # one number asked -> it must be the headline number
            found = [number_in_answer(truth_value(t), text, headline_only=single) for t in item["truth"]]
            checks["numeric"] = all(found)
            checks["numeric_found"] = f"{sum(found)}/{len(found)}"
        if item.get("keywords"):
            checks["keywords"] = any(k.lower() in text.lower() for k in item["keywords"])
        if item.get("expect_tickers"):
            checks["cites_expected_companies"] = set(item["expect_tickers"]) <= cited_tickers
        if item.get("period_words"):
            checks["mentions_period"] = any(w.lower() in text.lower() for w in item["period_words"])
        checks["valid_citations"] = not result.check.invalid_ids and bool(result.check.cited_ids)

        numbers = [raw for raw, v, u in _numbers(text) if not _is_trivial(v, raw, u)]
        checks["numbers_total"] = len(numbers)
        checks["numbers_unverified"] = len(result.check.unverified_numbers)

    passed = all(v for k, v in checks.items() if isinstance(v, bool))
    return {"passed": passed, "actual": actual, "checks": checks}


# --- Running -----------------------------------------------------------------------

def running_model() -> str:
    """Model file loaded by llama.cpp (GET /props), so results are labelled with the real model."""
    try:
        props = requests.get(LLM_BASE_URL.removesuffix("/v1") + "/props", headers=auth_headers(), timeout=10).json()
        return Path(props.get("model_path", "unknown")).stem
    except (requests.RequestException, ValueError):
        return "unknown"


def run(ids: list[str] | None, label: str | None, update: bool = False) -> Path:
    items = json.loads(TEST_SET.read_text(encoding="utf-8"))["items"]
    if ids:
        items = [i for i in items if i["id"] in ids]
    client = LLMClient()
    if not client.is_healthy():
        sys.exit(f"LLM server not reachable at {LLM_BASE_URL}. Start llama.cpp first.")
    model = running_model()
    label = label or model
    log.info("Evaluating %d questions with model %s", len(items), model)

    results = []
    for n, item in enumerate(items, 1):
        started = time.perf_counter()
        result = answer(item["question"], client=client)
        wall = time.perf_counter() - started
        scored = score(item, result)
        stats = result.stats
        results.append({
            **{k: item[k] for k in ("id", "category", "question", "expect")},
            **scored,
            "status": result.status,
            "reason": result.reason,
            "answer": result.text,
            "warnings": result.check.warnings if result.check else [],
            "sources": [{"id": s.id, "ticker": s.metadata["ticker"], "form": s.metadata["form"],
                         "period": s.metadata["fiscal_period"], "section": s.metadata["section"],
                         "similarity": round(s.similarity, 3)} for s in result.sources],
            "latency": {"wall_seconds": round(wall, 2),
                        "ttft_seconds": stats and stats.ttft_seconds and round(stats.ttft_seconds, 2),
                        "tokens_per_second": stats and stats.tokens_per_second and round(stats.tokens_per_second, 2),
                        "prompt_tokens": stats and stats.prompt_tokens,
                        "completion_tokens": stats and stats.completion_tokens},
        })
        log.info("[%2d/%d] %s %-4s %s (%.0fs)", n, len(items), item["id"], "PASS" if scored["passed"] else "FAIL",
                 {k: v for k, v in scored["checks"].items() if v is False} or "", wall)

    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"eval_{label}.json"
    run_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if update and out.exists():
        # Re-run only some questions (after a fix) and replace them in the existing results.
        previous = json.loads(out.read_text(encoding="utf-8"))
        new_by_id = {r["id"]: r for r in results}
        results = [new_by_id.pop(r["id"], r) for r in previous["results"]] + list(new_by_id.values())
        run_at = f"{previous['run_at']} (re-run {','.join(ids or [])} at {run_at})"
    payload = {"label": label, "model": model, "run_at": run_at, "results": results}
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    (REPORTS / f"eval_{label}.md").write_text(summary_markdown(payload), encoding="utf-8")
    log.info("Wrote %s and .md", out.relative_to(ROOT))
    return out


# --- Summaries ---------------------------------------------------------------------

def _rate(values: list[bool]) -> str:
    return f"{sum(values)}/{len(values)} ({100 * sum(values) / len(values):.0f}%)" if values else "n/a"


def metrics(results: list[dict]) -> dict:
    checks = [r["checks"] for r in results]
    pick = lambda key: [c[key] for c in checks if key in c]   # noqa: E731
    numbers_total = sum(pick("numbers_total"))
    numbers_unverified = sum(pick("numbers_unverified"))
    llm = [r["latency"] for r in results if r["latency"]["ttft_seconds"]]
    ttft = sorted(l["ttft_seconds"] for l in llm)
    return {
        "Overall pass rate": _rate([r["passed"] for r in results]),
        "Correct behaviour (answer / refuse / abstain)": _rate([r["checks"]["behaviour"] for r in results]),
        "Numeric accuracy vs XBRL (all numbers correct)": _rate(pick("numeric")),
        "Cites the expected companies": _rate(pick("cites_expected_companies")),
        "Valid citations (no invented ids, at least one)": _rate(pick("valid_citations")),
        "Numbers found in cited sources (grounding)":
            f"{numbers_total - numbers_unverified}/{numbers_total} "
            f"({100 * (numbers_total - numbers_unverified) / numbers_total:.0f}%)" if numbers_total else "n/a",
        "Qualitative keywords present": _rate(pick("keywords")),
        "Mentions periods in cross-year comparisons": _rate(pick("mentions_period")),
        "Time to first token, median / p90 (s)":
            f"{statistics.median(ttft):.1f} / {ttft[int(0.9 * (len(ttft) - 1))]:.1f}" if ttft else "n/a",
        "Generation speed, mean (tokens/s)":
            f"{statistics.mean(l['tokens_per_second'] for l in llm):.1f}" if llm else "n/a",
        "Prompt size, mean (tokens)": f"{statistics.mean(l['prompt_tokens'] for l in llm):.0f}" if llm else "n/a",
    }


def summary_markdown(payload: dict) -> str:
    results = payload["results"]
    lines = [f"# Evaluation: {payload['label']}", "",
             f"Model `{payload['model']}` · run {payload['run_at']} · {len(results)} questions", "",
             "| Metric | Result |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in metrics(results).items()]
    lines += ["", "## By category", "", "| Category | Passed |", "|---|---|"]
    for category in dict.fromkeys(r["category"] for r in results):
        lines.append(f"| {category} | {_rate([r['passed'] for r in results if r['category'] == category])} |")
    lines += ["", "## Per question", "", "| Id | Pass | Expected | Got | Failed checks | TTFT (s) |", "|---|---|---|---|---|---|"]
    for r in results:
        failed = ", ".join(k for k, v in r["checks"].items() if v is False) or "-"
        lines.append(f"| {r['id']} | {'yes' if r['passed'] else 'no'} | {r['expect']} | {r['actual']} | {failed} | "
                     f"{r['latency']['ttft_seconds'] or '-'} |")
    return "\n".join(lines) + "\n"


def rescore(paths: list[str]) -> None:
    """Recompute the numeric checks of stored answers with the current rules (no LLM needed)."""
    items = {i["id"]: i for i in json.loads(TEST_SET.read_text(encoding="utf-8"))["items"]}
    for p in paths:
        path = Path(p)
        payload = json.loads(path.read_text(encoding="utf-8"))
        changed = []
        for r in payload["results"]:
            item, checks = items.get(r["id"], {}), r["checks"]
            if item.get("truth") and "numeric" in checks:
                single = len(item["truth"]) == 1
                found = [number_in_answer(truth_value(t), r["answer"], headline_only=single) for t in item["truth"]]
                checks["numeric"], checks["numeric_found"] = all(found), f"{sum(found)}/{len(found)}"
            passed = all(v for v in checks.values() if isinstance(v, bool))
            if passed != r["passed"]:
                changed.append(f"{r['id']}: {'pass' if r['passed'] else 'fail'} -> {'pass' if passed else 'fail'}")
            r["passed"] = passed
        payload["rescored_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        path.with_suffix(".md").write_text(summary_markdown(payload), encoding="utf-8")
        print(f"{path.name}: {', '.join(changed) or 'no changes'}")


def compare(paths: list[str]) -> Path:
    runs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in paths]
    table = [metrics(run["results"]) for run in runs]
    # Column names from the file names (two runs of the same model would otherwise look identical).
    labels = [Path(p).stem.removeprefix("eval_") for p in paths]
    lines = ["# Model comparison", "", "| Metric | " + " | ".join(labels) + " |",
             "|---|" + "---|" * len(runs)]
    for key in table[0]:
        lines.append(f"| {key} | " + " | ".join(t[key] for t in table) + " |")
    out = REPORTS / "eval_comparison.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(out.read_text(encoding="utf-8"))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ids", help="comma-separated question ids (default: all)")
    parser.add_argument("--label", help="name for the output files (default: model file name)")
    parser.add_argument("--compare", nargs="+", metavar="JSON", help="compare earlier result files instead of running")
    parser.add_argument("--rescore", nargs="+", metavar="JSON", help="re-score stored answers with the current rules")
    parser.add_argument("--update", action="store_true",
                        help="with --ids: replace only these questions in the existing results file")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    for noisy in ("httpx", "huggingface_hub", "sentence_transformers", "chromadb", "pipeline"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    if args.rescore:
        rescore(args.rescore)
    elif args.compare:
        compare(args.compare)
    else:
        run(args.ids.split(",") if args.ids else None, args.label, update=args.update)


if __name__ == "__main__":
    main()
