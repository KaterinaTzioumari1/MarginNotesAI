"""Unit tests for app/rag/llm_client.py using a fake streaming response (no real server)."""

import json

import pytest
import requests

from app.rag import llm_client
from app.rag.llm_client import LLMClient, LLMUnavailableError


class FakeResponse:
    """Mimics a streaming requests.Response with Server-Sent Events lines."""

    def __init__(self, events, status_code=200):
        self.status_code = status_code
        self.text = "error"
        self._lines = [f"data: {json.dumps(e)}" for e in events] + ["", "data: [DONE]"]

    def iter_lines(self, decode_unicode=True):
        return iter(self._lines)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_stream_chat_yields_text_and_records_timings(monkeypatch):
    events = [
        {"choices": [{"delta": {"content": "Revenue "}}]},
        {"choices": [{"delta": {"content": "grew."}, "finish_reason": "stop"}],
         "timings": {"prompt_n": 100, "predicted_n": 2, "prompt_per_second": 70.0, "predicted_per_second": 16.0}},
    ]
    sent = {}

    def fake_post(url, json, stream, timeout, headers=None):
        sent.update(json)
        return FakeResponse(events)

    monkeypatch.setattr(llm_client.requests, "post", fake_post)
    client = LLMClient(base_url="http://fake/v1")
    assert "".join(client.stream_chat([{"role": "user", "content": "hi"}])) == "Revenue grew."

    stats = client.last_stats
    assert stats.ttft_seconds is not None and stats.total_seconds >= stats.ttft_seconds
    assert (stats.prompt_tokens, stats.completion_tokens, stats.tokens_per_second) == (100, 2, 16.0)
    assert stats.finish_reason == "stop"
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}   # thinking disabled
    assert isinstance(sent["seed"], int)                                 # fixed seed -> repeatable answers


def test_api_key_is_sent_only_when_configured():
    assert llm_client.auth_headers("s3cret") == {"Authorization": "Bearer s3cret"}
    assert llm_client.auth_headers("") == {}


def test_connection_error_becomes_friendly_error(monkeypatch):
    def fake_post(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(llm_client.requests, "post", fake_post)
    with pytest.raises(LLMUnavailableError):
        list(LLMClient(base_url="http://fake/v1").stream_chat([]))


def test_http_error_becomes_friendly_error(monkeypatch):
    monkeypatch.setattr(llm_client.requests, "post", lambda *a, **k: FakeResponse([], status_code=503))
    with pytest.raises(LLMUnavailableError):
        list(LLMClient(base_url="http://fake/v1").stream_chat([]))
