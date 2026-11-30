"""Client for the local llama.cpp server (OpenAI-compatible /v1/chat/completions API).

The answer is streamed token by token (Server-Sent Events), so the UI can show
text as soon as it is generated instead of waiting for the whole answer.
Each call also records latency numbers used in the evaluation and profiling:
time to first token (TTFT) and tokens per second.

Only the local llama.cpp server is contacted: no data leaves the machine.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from dataclasses import dataclass

import requests

from app.config import LLM_API_KEY, LLM_BASE_URL, LLM_MAX_TOKENS, LLM_SAMPLING, LLM_TIMEOUT_SECONDS


def auth_headers(api_key: str = LLM_API_KEY) -> dict:
    """Authorization header for llama.cpp when an API key is configured."""
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


class LLMUnavailableError(RuntimeError):
    """The LLM server cannot be reached or returned an error (shown to users as a friendly message)."""


@dataclass
class GenerationStats:
    ttft_seconds: float | None = None      # time until the first piece of text arrived
    total_seconds: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    prompt_tokens_per_second: float | None = None   # how fast the prompt was read
    tokens_per_second: float | None = None          # how fast the answer was generated
    finish_reason: str | None = None                # "stop" = finished, "length" = hit max_tokens


class LLMClient:
    def __init__(self, base_url: str = LLM_BASE_URL, timeout: float = LLM_TIMEOUT_SECONDS):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.last_stats = GenerationStats()

    def is_healthy(self) -> bool:
        """True when the server is up and the model is loaded (llama.cpp GET /health)."""
        try:
            root = self.base_url.removesuffix("/v1")
            return requests.get(f"{root}/health", timeout=5).status_code == 200
        except requests.RequestException:
            return False

    def stream_chat(self, messages: list[dict], max_tokens: int = LLM_MAX_TOKENS) -> Iterator[str]:
        """Yield the answer piece by piece. Statistics are in self.last_stats afterwards."""
        payload = {
            "messages": messages,
            "stream": True,
            "max_tokens": max_tokens,
            **LLM_SAMPLING,
            # Qwen3.5 "thinks" by default; thinking adds hundreds of tokens (= seconds on a CPU)
            # before the answer. The server is also started with --reasoning off.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        stats = GenerationStats()
        self.last_stats = stats
        started = time.perf_counter()

        try:
            response = requests.post(f"{self.base_url}/chat/completions", json=payload,
                                     headers=auth_headers(), stream=True, timeout=self.timeout)
        except requests.RequestException as exc:
            raise LLMUnavailableError(f"Cannot reach the LLM server at {self.base_url}") from exc
        if response.status_code != 200:
            raise LLMUnavailableError(f"LLM server returned HTTP {response.status_code}: {response.text[:300]}")

        with response:
            # Each event is a line "data: {json}"; the stream ends with "data: [DONE]".
            for line in response.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data: "):
                    continue
                data = line[len("data: "):]
                if data == "[DONE]":
                    break
                event = json.loads(data)

                for choice in event.get("choices", []):
                    text = (choice.get("delta") or {}).get("content")
                    if text:
                        if stats.ttft_seconds is None:
                            stats.ttft_seconds = time.perf_counter() - started
                        yield text
                    if choice.get("finish_reason"):
                        stats.finish_reason = choice["finish_reason"]

                # llama.cpp adds its own measurements ("timings") to the last event.
                if timings := event.get("timings"):
                    stats.prompt_tokens = timings.get("prompt_n")
                    stats.completion_tokens = timings.get("predicted_n")
                    stats.prompt_tokens_per_second = timings.get("prompt_per_second")
                    stats.tokens_per_second = timings.get("predicted_per_second")

        stats.total_seconds = time.perf_counter() - started

    def chat(self, messages: list[dict], max_tokens: int = LLM_MAX_TOKENS) -> str:
        """Non-streaming helper (used by the evaluation script): the full answer as one string."""
        return "".join(self.stream_chat(messages, max_tokens=max_tokens))
