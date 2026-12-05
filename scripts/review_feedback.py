"""Human-in-the-loop review of user feedback, from the command line (no web page).

Users rate answers with thumbs up / down or "Report incorrect answer"; only then is the
question, answer, sources, automatic warnings and comment stored (app/db/feedback.py).
A reviewer reads the flagged answers here, checks them against the cited filings,
and records what was wrong. Patterns found feed the evaluation set and fixes.

Usage
  Local:   python scripts/review_feedback.py
  Docker:  docker compose -f docker-compose.prod.yml exec app python scripts/review_feedback.py

  python scripts/review_feedback.py                 # flagged answers (thumbs down + reports) not yet reviewed
  python scripts/review_feedback.py --all           # every feedback entry
  python scripts/review_feedback.py --review 7 --note "quarterly figure presented as annual"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import feedback as feedback_db  # noqa: E402

LABELS = {"up": "helpful", "down": "not helpful", "report": "REPORTED INCORRECT"}


def show(item: dict) -> None:
    status = "reviewed" + (f": {item['review_note']}" if item["review_note"] else "") if item["reviewed"] else "to review"
    print("=" * 90)
    print(f"#{item['id']}  {LABELS[item['rating']]}  ·  {item['created_at']}  ·  {item.get('model') or ''}  ·  {status}")
    print(f"Question: {item['question']}")
    print(f"Answer:   {item['answer'].strip()}")
    if item["comment"]:
        print(f"User comment: {item['comment']}")
    for warning in item["warnings"]:
        print(f"Warning:  {warning}")
    for s in item["sources"]:
        print(f"  {s['id']}: {s['company']} · {s['form']} · {s['period']} · {s['section']} · {s['url']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all", action="store_true", help="show all feedback, not only flagged answers")
    parser.add_argument("--review", type=int, metavar="ID", help="mark one feedback entry as reviewed")
    parser.add_argument("--note", default="", help="what was wrong (with --review)")
    args = parser.parse_args()

    if args.review is not None:
        if not feedback_db.mark_reviewed(args.review, args.note):
            sys.exit(f"No feedback with id {args.review}")
        print(f"#{args.review} marked as reviewed.")
        return

    s = feedback_db.summary()
    print(f"Feedback: {s['up']} helpful, {s['down']} not helpful, {s['report']} reported; "
          f"{s['open_flags']} flagged answers to review.")
    items = feedback_db.list_feedback(None if args.all else "flagged")
    if not args.all:
        items = [i for i in items if not i["reviewed"]]
    for item in items:
        show(item)
    if not items:
        print("Nothing to review.")


if __name__ == "__main__":
    main()
