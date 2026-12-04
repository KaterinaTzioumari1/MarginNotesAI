"""Tests for the web server (app/server.py): pages, streaming API, feedback, admin auth, errors.

The RAG pipeline and the LLM are replaced by fakes, and the feedback DB is a temp file.
"""

import json

import pytest
from fastapi.testclient import TestClient

from app import server
from app.db import feedback as feedback_db
from app.rag.llm_client import GenerationStats, LLMUnavailableError
from app.rag.pipeline import Prepared
from app.rag.retriever import Source


def parse_events(body: str) -> list[tuple[str, dict]]:
    events = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.split("\n"))
        events.append((lines["event"], json.loads(lines["data"])))
    return events


SOURCE = Source("S1", "Revenue | $215,938", {
    "company": "NVIDIA CORP", "ticker": "NVDA", "form": "10-K", "fiscal_period": "fiscal year ended 2026-01-25",
    "section": "Item 7. MD&A", "filing_date": "2026-02-25", "source_url": "https://www.sec.gov/x"}, 0.9)


class FakeLLM:
    def __init__(self, *args, **kwargs):
        self.last_stats = GenerationStats(ttft_seconds=1.0, total_seconds=2.0, tokens_per_second=15.0)

    def stream_chat(self, messages):
        yield "Revenue was $215.9 billion "
        yield "[S1]."

    def is_healthy(self):
        return True


@pytest.fixture
def client(monkeypatch, tmp_path):
    db = tmp_path / "feedback.sqlite3"
    for name in ("save_feedback", "list_feedback", "mark_reviewed", "summary"):
        original = getattr(feedback_db, name)
        monkeypatch.setattr(feedback_db, name, lambda *a, _f=original, **k: _f(*a, db_path=db, **k))
    monkeypatch.setattr(server, "LLMClient", FakeLLM)
    monkeypatch.setattr(server, "prepare", lambda q, c: Prepared("ready", q, sources=[SOURCE], messages=[{}]))
    monkeypatch.setenv("ADMIN_PASSWORD", "s3cret-test")
    server._responses.clear()        # every test starts with an empty response cache
    # Not used as a context manager -> the start-up (loading the embedding model) is skipped.
    yield TestClient(server.app, raise_server_exceptions=False)


def test_pages_and_info(client):
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.head("/").status_code == 200 and client.head("/healthz").status_code == 200
    info = client.get("/api/info").json()
    assert info["name"] == "Margin Notes AI" and len(info["companies"]) == 5
    assert all(len(questions) >= 3 for questions in info["suggestions"].values())


def test_ask_streams_sources_tokens_and_done(client):
    response = client.post("/api/ask", json={"question": "What was NVIDIA's revenue?", "companies": ["NVDA"]})
    events = parse_events(response.text)
    names = [name for name, _ in events]
    assert names == ["sources", "token", "token", "done"]
    done = events[-1][1]
    assert done["cited"] == ["S1"] and done["warnings"] == [] and len(done["answer_id"]) == 32


def test_identical_question_is_served_from_cache(client, monkeypatch):
    server._responses.clear()
    calls = []

    class CountingLLM(FakeLLM):
        def stream_chat(self, messages):
            calls.append(1)
            self.last_stats = GenerationStats(ttft_seconds=1.0, total_seconds=2.0, finish_reason="stop")
            yield "Revenue was $215.9 billion [S1]."

    monkeypatch.setattr(server, "LLMClient", CountingLLM)
    question = {"question": "What was NVIDIA's revenue?"}
    first = parse_events(client.post("/api/ask", json=question).text)
    second = parse_events(client.post("/api/ask", json=question).text)
    assert len(calls) == 1                                          # the LLM ran only once
    assert first[1][1]["text"] == second[1][1]["text"]              # same answer text
    assert second[-1][1]["stats"]["cached"] is True
    assert first[-1][1]["answer_id"] != second[-1][1]["answer_id"]  # feedback still per answer


def test_refusal_is_a_final_message(client, monkeypatch):
    monkeypatch.setattr(server, "prepare", lambda q, c: Prepared("refused", q, "No advice.", "investment_advice"))
    events = parse_events(client.post("/api/ask", json={"question": "Should I buy NVIDIA?"}).text)
    assert events == [("final", {"status": "refused", "reason": "investment_advice", "message": "No advice."})]


def test_errors_are_friendly_and_hide_details(client, monkeypatch):
    def broken(q, c):
        raise RuntimeError("secret internal detail")
    monkeypatch.setattr(server, "prepare", broken)
    events = parse_events(client.post("/api/ask", json={"question": "What was revenue?"}).text)
    name, data = events[0]
    assert name == "error" and "secret" not in json.dumps(data) and data["reference"]


def test_llm_down_gives_specific_message(client, monkeypatch):
    class DownLLM(FakeLLM):
        def stream_chat(self, messages):
            raise LLMUnavailableError("connection refused")
            yield  # pragma: no cover
    monkeypatch.setattr(server, "LLMClient", DownLLM)
    name, data = parse_events(client.post("/api/ask", json={"question": "What was revenue?"}).text)[-1]
    assert name == "error" and "not available" in data["message"]


def test_feedback_is_saved_and_visible_to_admin(client):
    done = parse_events(client.post("/api/ask", json={"question": "What was revenue?"}).text)[-1][1]
    saved = client.post("/api/feedback", json={"answer_id": done["answer_id"], "rating": "report",
                                               "comment": "Quarter, not year"})
    assert saved.json() == {"status": "saved"}

    assert client.get("/api/admin/feedback").status_code == 401                     # no password
    assert client.get("/api/admin/feedback", auth=("admin", "wrong")).status_code == 401
    data = client.get("/api/admin/feedback", auth=("admin", "s3cret-test")).json()
    assert data["summary"]["open_flags"] == 1
    item = data["items"][0]
    assert item["question"] == "What was revenue?" and item["comment"] == "Quarter, not year"

    reviewed = client.post(f"/api/admin/feedback/{item['id']}/review", json={"note": "ok"},
                           auth=("admin", "s3cret-test"))
    assert reviewed.json() == {"status": "reviewed"}


def test_terms_page_shows_the_eula(client):
    response = client.get("/terms")
    assert response.status_code == 200 and "does not give investment" in response.text


def test_old_feedback_is_purged(tmp_path):
    import sqlite3
    db = tmp_path / "fb.sqlite3"
    record = {"id": "a" * 32, "question": "q", "text": "t", "sources": [], "warnings": []}
    feedback_db.save_feedback(record, "up", None, db_path=db)
    feedback_db.save_feedback(record, "down", None, db_path=db)
    with sqlite3.connect(db) as conn:      # make the first row 200 days old
        conn.execute("UPDATE feedback SET created_at = '2020-01-01T00:00:00+00:00' WHERE id = 1")
    assert feedback_db.purge_older_than(180, db_path=db) == 1
    assert [r["rating"] for r in feedback_db.list_feedback(db_path=db)] == ["down"]


def test_unknown_answer_feedback_is_rejected(client):
    response = client.post("/api/feedback", json={"answer_id": "0" * 32, "rating": "up"})
    assert response.status_code == 404


def test_admin_disabled_with_default_password(client, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "change-me")
    assert client.get("/admin", auth=("admin", "change-me")).status_code == 503
