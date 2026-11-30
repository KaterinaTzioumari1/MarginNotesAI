"""Feedback storage (SQLite) for the human-in-the-loop review.

Privacy by design: questions and answers are NOT logged by default. A row is
written only when a user presses a feedback button (thumbs up / down / report),
and it stores only what the reviewer needs: the question, the answer, the
sources shown, the automatic warnings, the rating and the optional comment.
No names, IP addresses or accounts are stored. Rows older than FEEDBACK_RETENTION_DAYS
(default 180) are deleted automatically when the server starts.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import FEEDBACK_DB

RATINGS = ("up", "down", "report")

SCHEMA = """
CREATE TABLE IF NOT EXISTS feedback (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT NOT NULL,
    answer_id     TEXT NOT NULL,
    rating        TEXT NOT NULL CHECK (rating IN ('up', 'down', 'report')),
    comment       TEXT,
    question      TEXT NOT NULL,
    answer        TEXT NOT NULL,
    sources_json  TEXT NOT NULL,
    warnings_json TEXT NOT NULL,
    model         TEXT,
    reviewed      INTEGER NOT NULL DEFAULT 0,
    review_note   TEXT
)
"""


def _connect(db_path: Path = FEEDBACK_DB) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row          # rows behave like dicts
    conn.execute(SCHEMA)
    return conn


def save_feedback(answer: dict, rating: str, comment: str | None, db_path: Path = FEEDBACK_DB) -> int:
    """Store one feedback event. `answer` is the cached answer record (question, text, sources ...)."""
    if rating not in RATINGS:
        raise ValueError(f"rating must be one of {RATINGS}")
    with closing(_connect(db_path)) as conn, conn:          # `with conn` commits the transaction
        cursor = conn.execute(
            "INSERT INTO feedback (created_at, answer_id, rating, comment, question, answer, "
            "sources_json, warnings_json, model) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"), answer["id"], rating,
             (comment or "").strip() or None, answer["question"], answer["text"],
             json.dumps(answer["sources"]), json.dumps(answer["warnings"]), answer.get("model")),
        )
        return cursor.lastrowid


# Fixed, complete SQL statements (no string building): user input only ever goes in as "?"
# parameters, so SQL injection is impossible by construction (Bandit B608).
LIST_QUERIES = {
    None: ("SELECT * FROM feedback ORDER BY id DESC LIMIT ?", []),
    "flagged": ("SELECT * FROM feedback WHERE rating IN ('down', 'report') ORDER BY id DESC LIMIT ?", []),
}
LIST_BY_RATING = "SELECT * FROM feedback WHERE rating = ? ORDER BY id DESC LIMIT ?"


def list_feedback(only: str | None = None, limit: int = 200, db_path: Path = FEEDBACK_DB) -> list[dict]:
    """Newest first. only = 'flagged' (down + report), 'up', 'down', 'report' or None for all."""
    if only in RATINGS:
        sql, params = LIST_BY_RATING, [only]
    else:
        sql, params = LIST_QUERIES.get(only, LIST_QUERIES[None])
    with closing(_connect(db_path)) as conn:
        rows = conn.execute(sql, [*params, limit])
        result = []
        for row in rows:
            item = dict(row)
            item["sources"] = json.loads(item.pop("sources_json"))
            item["warnings"] = json.loads(item.pop("warnings_json"))
            item["reviewed"] = bool(item["reviewed"])
            result.append(item)
        return result


def mark_reviewed(feedback_id: int, note: str | None, db_path: Path = FEEDBACK_DB) -> bool:
    with closing(_connect(db_path)) as conn, conn:
        cursor = conn.execute("UPDATE feedback SET reviewed = 1, review_note = ? WHERE id = ?",
                              ((note or "").strip() or None, feedback_id))
        return cursor.rowcount == 1


def purge_older_than(days: int, db_path: Path = FEEDBACK_DB) -> int:
    """Delete feedback older than `days` (data retention, see EULA). Returns rows deleted."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    with closing(_connect(db_path)) as conn, conn:
        return conn.execute("DELETE FROM feedback WHERE created_at < ?", (cutoff,)).rowcount


def summary(db_path: Path = FEEDBACK_DB) -> dict:
    with closing(_connect(db_path)) as conn:
        counts = {r["rating"]: r["n"] for r in conn.execute("SELECT rating, COUNT(*) AS n FROM feedback GROUP BY rating")}
        open_flags = conn.execute(
            "SELECT COUNT(*) FROM feedback WHERE rating IN ('down', 'report') AND reviewed = 0").fetchone()[0]
    return {"up": counts.get("up", 0), "down": counts.get("down", 0), "report": counts.get("report", 0),
            "open_flags": open_flags}
