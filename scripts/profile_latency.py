"""Latency profiling of the RAG pipeline against the running llama.cpp server.

Runs a fixed set of questions through the real pipeline (retrieval + LLM) and prints a
Markdown table: prompt size, time to first token (TTFT), generation speed (tokens/s)
and total time. Resource usage (memory / CPU per container) is measured separately on
the host with `docker stats` (see scripts/profile.sh).

Order matters and is intentional:
  1. the first question is "cold": llama.cpp must process the whole prompt incl. the
     system prompt (rules + knowledge-base catalog);
  2. the next questions reuse the cached system prompt (llama.cpp prefix cache);
  3. the last one repeats question 2: with the same sources almost the whole prompt
     is already cached, so TTFT drops sharply.

Usage (inside the app container):  python scripts/profile_latency.py
(Not named profile.py: that would shadow the standard-library "profile" module torch imports.)
"""

from __future__ import annotations

import logging
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import LLM_BASE_URL  # noqa: E402
from app.rag.llm_client import LLMClient  # noqa: E402
from app.rag.pipeline import answer  # noqa: E402

QUESTIONS = [
    ("cold start", "What was NVIDIA's total revenue in its last fiscal year?"),
    ("warm", "What are the main risks Apple mentions about China?"),
    ("warm", "What was AWS operating income in the most recent quarter?"),
    ("warm, comparison", "Compare Microsoft's and Amazon's operating income in their most recent quarters."),
    ("warm, long sources", "What does Anthropic say about its biggest risks in its IPO prospectus?"),
    ("repeat of #2", "What are the main risks Apple mentions about China?"),
]


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    client = LLMClient()
    if not client.is_healthy():
        sys.exit(f"LLM server not reachable at {LLM_BASE_URL}")

    rows = []
    for n, (kind, question) in enumerate(QUESTIONS, 1):
        started = time.perf_counter()
        result = answer(question, client=client)
        wall = time.perf_counter() - started
        s = result.stats
        rows.append((n, kind, s.prompt_tokens, s.ttft_seconds, s.tokens_per_second, s.completion_tokens, wall))
        print(f"[{n}/{len(QUESTIONS)}] {kind}: TTFT {s.ttft_seconds:.1f}s, {s.tokens_per_second:.1f} tok/s",
              file=sys.stderr)

    print("| # | Case | Prompt tokens processed | TTFT (s) | Generation (tokens/s) | Answer tokens | Total (s) |")
    print("|---|---|---|---|---|---|---|")
    for n, kind, prompt, ttft, tps, out, wall in rows:
        print(f"| {n} | {kind} | {prompt} | {ttft:.1f} | {tps:.1f} | {out} | {wall:.1f} |")
    warm = [r for r in rows if r[1].startswith("warm")]
    print()
    print(f"Warm questions: median TTFT {statistics.median(r[3] for r in warm):.1f} s, "
          f"mean generation {statistics.mean(r[4] for r in warm):.1f} tokens/s, "
          f"mean prompt {statistics.mean(r[2] for r in warm):.0f} tokens.")
    print("'Prompt tokens processed' excludes the part llama.cpp reused from its prompt cache.")


if __name__ == "__main__":
    main()
