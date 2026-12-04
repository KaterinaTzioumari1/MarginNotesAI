"""Web server (FastAPI): serves the HTML pages and a small JSON / streaming API.

Pages
  GET  /                 chat page            (app/web/index.html)
  GET  /admin            feedback review page (HTTP Basic auth, password from .env)

API
  GET  /api/info         companies, knowledge-base snapshot date, model name
  POST /api/ask          answer a question, streamed as Server-Sent Events:
                           sources -> token, token, ... -> done   (or: final / error)
  POST /api/feedback     thumbs up / down / report for an answer
  GET  /api/admin/...    feedback list, summary, mark as reviewed (admin only)
  GET  /healthz          liveness check (Docker HEALTHCHECK)

Error handling: users only ever see short friendly messages with a reference id.
Full stack traces go to the server log, never to the browser.

Run locally:  uvicorn app.server:app --reload --port 8000
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from threading import Lock

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import (ANSWER_CACHE_SIZE, APP_NAME, APP_TAGLINE, COMPANIES, LLM_MODEL_KEY, LLM_SAMPLING,
                        MAX_QUESTION_CHARS, RESPONSE_CACHE_SIZE, ROOT, SUGGESTED_QUESTIONS, WEB_DIR,
                        EULA_FILE, FEEDBACK_RETENTION_DAYS, load_models_lock, snapshot_date)
from app.db import feedback as feedback_db
from app.rag.llm_client import LLMClient, LLMUnavailableError
from app.rag.pipeline import finalize, prepare
from app.rag.prompts import FORM_NAMES

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
for noisy in ("httpx", "huggingface_hub", "sentence_transformers", "chromadb"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
log = logging.getLogger("server")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Load the embedding model once at start-up, so the first user does not wait for it.
    from app.rag.embedder import embed
    embed(["warm-up"])
    # Data retention (EULA): delete feedback older than FEEDBACK_RETENTION_DAYS.
    deleted = feedback_db.purge_older_than(FEEDBACK_RETENTION_DAYS)
    log.info("Embedding model loaded; %d old feedback rows deleted; %s is ready", deleted, APP_NAME)
    yield


app = FastAPI(title=APP_NAME, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")


# --- Answers kept in memory until feedback (privacy: nothing is written by default) ---

_answers: OrderedDict[str, dict] = OrderedDict()
_answers_lock = Lock()


def _remember(record: dict) -> None:
    with _answers_lock:
        _answers[record["id"]] = record
        while len(_answers) > ANSWER_CACHE_SIZE:      # forget the oldest
            _answers.popitem(last=False)


# --- Response cache: identical prompt -> identical answer, served instantly ------------
# The key is a hash of everything that decides the answer: the full prompt (rules,
# knowledge-base catalog, retrieved sources, question), the model and the sampling
# settings (incl. the fixed seed). If any of these change, the old entry is never used.

_responses: OrderedDict[str, dict] = OrderedDict()
_responses_lock = Lock()


def _cache_key(messages: list[dict]) -> str:
    payload = json.dumps({"model": _model_name(), "sampling": LLM_SAMPLING, "messages": messages}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _cache_get(key: str) -> dict | None:
    with _responses_lock:
        entry = _responses.get(key)
        if entry is not None:
            _responses.move_to_end(key)          # recently used -> keep longer
        return entry


def _cache_put(key: str, entry: dict) -> None:
    with _responses_lock:
        _responses[key] = entry
        while len(_responses) > RESPONSE_CACHE_SIZE:
            _responses.popitem(last=False)


def _model_name() -> str:
    spec = load_models_lock()["llm"].get(LLM_MODEL_KEY, {})
    return spec.get("file", "unknown").removesuffix(".gguf")


# --- Helpers ---------------------------------------------------------------------

def _event(name: str, data: dict) -> str:
    """One Server-Sent Event."""
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


def _source_payload(source) -> dict:
    m = source.metadata
    return {
        "id": source.id,
        "company": COMPANIES.get(m["ticker"], {}).get("name", m["company"]),
        "ticker": m["ticker"],
        "form": m["form"],
        "form_name": FORM_NAMES.get(m["form"], m["form"]),
        "period": m["fiscal_period"],
        "section": m["section"],
        "filing_date": m["filing_date"],
        "url": m["source_url"],
        "snippet": source.text[:600],
        "similarity": round(source.similarity, 3),
    }


def _friendly_error(error_id: str) -> dict:
    return {"message": "Sorry, something went wrong while answering. Please try again.",
            "reference": error_id}


# --- Pages -------------------------------------------------------------------------

# GET and HEAD: HEAD lets tools such as `curl -I` read the headers without the page body.
@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def index():
    return FileResponse(WEB_DIR / "index.html")


@app.api_route("/healthz", methods=["GET", "HEAD"], include_in_schema=False)
def healthz():
    return {"status": "ok"}


@app.get("/terms", include_in_schema=False)
def terms():
    """Terms of use (EULA.md), shown as plain text."""
    if not EULA_FILE.exists():
        raise HTTPException(404, "Terms of use not found")
    return PlainTextResponse(EULA_FILE.read_text(encoding="utf-8"))


@app.get("/api/info")
def info():
    return {
        "name": APP_NAME,
        "tagline": APP_TAGLINE,
        "snapshot_date": snapshot_date(),
        "model": _model_name(),
        "max_question_chars": MAX_QUESTION_CHARS,
        "companies": [{"ticker": t, "name": c["name"]} for t, c in COMPANIES.items()],
        "suggestions": SUGGESTED_QUESTIONS,
        "llm_available": LLMClient().is_healthy(),
    }


# --- Ask (streaming) -----------------------------------------------------------------

class AskRequest(BaseModel):
    # Generous hard limit; the friendly length check (MAX_QUESTION_CHARS) happens in the guardrails.
    question: str = Field(max_length=4000)
    companies: list[str] = Field(default_factory=list, max_length=len(COMPANIES))


@app.post("/api/ask")
def ask(request: AskRequest):
    companies = [t for t in request.companies if t in COMPANIES] or None

    def stream():
        answer_id = uuid.uuid4().hex
        try:
            prepared = prepare(request.question, companies)
            if prepared.status != "ready":
                # invalid input / refused / not found: no LLM call, just a message.
                yield _event("final", {"status": prepared.status, "reason": prepared.reason,
                                       "message": prepared.message})
                return

            sources = [_source_payload(s) for s in prepared.sources]
            yield _event("sources", {"sources": sources})

            key = _cache_key(prepared.messages)
            cached = _cache_get(key)
            if cached is not None:
                # Same prompt answered before: send the stored answer at once (no LLM call).
                log.info("Answer served from cache (answer %s)", answer_id[:8])
                text, stats = cached["text"], {**cached["stats"], "cached": True}
                yield _event("token", {"text": text})
            else:
                client = LLMClient()
                parts = []
                for piece in client.stream_chat(prepared.messages):
                    parts.append(piece)
                    yield _event("token", {"text": piece})
                text = "".join(parts)
                s = client.last_stats
                stats = {"ttft_seconds": s.ttft_seconds, "total_seconds": s.total_seconds,
                         "tokens_per_second": s.tokens_per_second, "prompt_tokens": s.prompt_tokens,
                         "completion_tokens": s.completion_tokens, "finish_reason": s.finish_reason,
                         "cached": False}
                if s.finish_reason == "stop":        # only complete answers are cached
                    _cache_put(key, {"text": text, "stats": stats})

            check = finalize(text, prepared)
            _remember({"id": answer_id, "question": prepared.question, "text": text, "sources": sources,
                       "warnings": check.warnings, "model": _model_name()})
            yield _event("done", {
                "answer_id": answer_id,
                "cited": check.cited_ids,
                "warnings": check.warnings,
                "not_found": check.not_found,
                "stats": stats,
            })
        except LLMUnavailableError:
            log.exception("LLM unavailable (answer %s)", answer_id)
            yield _event("error", {"message": "The language model is not available right now. "
                                              "Please try again in a minute.", "reference": answer_id[:8]})
        except Exception:
            log.exception("Unexpected error while answering (answer %s)", answer_id)
            yield _event("error", _friendly_error(answer_id[:8]))

    # X-Accel-Buffering: tells nginx not to buffer, so tokens reach the browser immediately.
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# --- Feedback --------------------------------------------------------------------------

class FeedbackRequest(BaseModel):
    answer_id: str = Field(min_length=32, max_length=32)
    rating: str = Field(pattern="^(up|down|report)$")
    comment: str | None = Field(default=None, max_length=1000)


@app.post("/api/feedback")
def feedback(request: FeedbackRequest):
    with _answers_lock:
        record = _answers.get(request.answer_id)
    if record is None:
        raise HTTPException(404, "This answer is too old to rate. Please ask again.")
    feedback_db.save_feedback(record, request.rating, request.comment)
    log.info("Feedback '%s' saved for answer %s", request.rating, request.answer_id[:8])
    return {"status": "saved"}


# --- Admin (human-in-the-loop review) --------------------------------------------------

security = HTTPBasic()


def _admin_password() -> str:
    """From the environment (Docker), else from .env (local run). Only this one value is read from .env."""
    from dotenv import dotenv_values
    return os.getenv("ADMIN_PASSWORD") or dotenv_values(ROOT / ".env").get("ADMIN_PASSWORD") or ""


def require_admin(credentials: HTTPBasicCredentials = Depends(security)) -> None:
    expected = _admin_password()
    if not expected or expected == "change-me":
        # Secure default: no admin access until a real password is configured.
        raise HTTPException(503, "Admin page disabled: set ADMIN_PASSWORD in .env")
    # compare_digest: constant-time comparison (no timing attacks).
    ok = secrets.compare_digest(credentials.username.encode(), b"admin") and \
        secrets.compare_digest(credentials.password.encode(), expected.encode())
    if not ok:
        raise HTTPException(401, "Wrong username or password", headers={"WWW-Authenticate": "Basic"})


@app.get("/admin", include_in_schema=False, dependencies=[Depends(require_admin)])
def admin_page():
    return FileResponse(WEB_DIR / "admin.html")


@app.get("/api/admin/feedback", dependencies=[Depends(require_admin)])
def admin_feedback(only: str | None = None):
    return {"summary": feedback_db.summary(), "items": feedback_db.list_feedback(only)}


class ReviewRequest(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


@app.post("/api/admin/feedback/{feedback_id}/review", dependencies=[Depends(require_admin)])
def admin_review(feedback_id: int, request: ReviewRequest):
    if not feedback_db.mark_reviewed(feedback_id, request.note):
        raise HTTPException(404, "Feedback not found")
    return {"status": "reviewed"}


# --- Errors: friendly JSON for users, full trace only in the log ---------------------------

@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    error_id = uuid.uuid4().hex[:8]
    log.exception("Unhandled error %s on %s %s", error_id, request.method, request.url.path)
    return JSONResponse(status_code=500, content=_friendly_error(error_id))
