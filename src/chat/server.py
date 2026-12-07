"""Local server for the chat mode: serves the report and the chat API on 127.0.0.1.

    python run_pipeline.py --serve          # build, then serve on http://127.0.0.1:8765
    python -m src.chat.server               # serve the report that is already built

The page is the same single HTML file; served over http it finds /api/health and switches the Ask view on.
Conversation history is kept on the server per session (the client sends only its session id and the new question),
so a client cannot plant fake assistant turns in the history.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections import OrderedDict

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from ..paths import APP_FILENAME, ROOT
from . import agent, filters
from .config import CONFIG, langfuse_enabled
from .guardrails import LIMITER

log = logging.getLogger("ask-the-audit")
HOST = os.environ.get("QA_CHAT_HOST", "127.0.0.1")
PORT = int(os.environ.get("QA_CHAT_PORT", "8765"))
MAX_SESSIONS = 500


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=6, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    message: str = Field(max_length=4000)  # the guard rail gives the friendly "too long" answer below this


class Sessions:
    """Last few turns per session, in memory, oldest sessions dropped first."""

    def __init__(self) -> None:
        self._d: OrderedDict[str, list[dict]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, sid: str) -> list[dict]:
        with self._lock:
            return list(self._d.get(sid, []))

    def add(self, sid: str, question: str, answer: str) -> None:
        with self._lock:
            h = self._d.pop(sid, [])
            h += [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
            self._d[sid] = h[-2 * CONFIG.max_history_turns:]
            while len(self._d) > MAX_SESSIONS:
                self._d.popitem(last=False)


SESSIONS = Sessions()
app = FastAPI(title="Quote Audit: Ask the audit", docs_url=None, redoc_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    return resp


@app.get("/")
def index():
    return FileResponse(ROOT / APP_FILENAME, media_type="text/html")


@app.get("/api/health")
def health():
    providers = CONFIG.providers()
    return {
        "ok": bool(providers),
        "providers": [{"name": p.name, "model": p.model} for p in providers],
        "local_only": CONFIG.local_only,
        "tracing": langfuse_enabled(),
        "limits": {"max_chars": CONFIG.max_chars, "per_session": CONFIG.session_limit, "window_minutes": CONFIG.window_s // 60},
        "tokens_today": LIMITER.tokens_today,
        "daily_token_budget": CONFIG.daily_token_budget,
    }


class FilterRequest(BaseModel):
    session_id: str = Field(min_length=6, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    text: str = Field(max_length=4000)


@app.post("/api/filters")
def explore_filters(req: FilterRequest):
    """Explore with AI: a sentence -> filters from the closed lists of Explore values."""
    res = filters.read_filters(req.text, session_id=req.session_id)
    log.info("filters %s status=%s reason=%s provider=%s %s", req.session_id[:8], res.status, res.reason, res.provider, res.code)
    return JSONResponse(res.to_dict(), status_code=429 if res.reason in ("rate_limited", "busy", "budget") else 200)


@app.post("/api/chat")
def chat(req: ChatRequest):
    t0 = time.perf_counter()
    history = SESSIONS.get(req.session_id)
    turn = agent.answer(req.message, session_id=req.session_id, history=history)
    if turn.status in ("answered", "fallback"):
        SESSIONS.add(req.session_id, req.message.strip(), turn.answer)
    log.info("chat %s status=%s reason=%s provider=%s tokens=%s %.1fs", req.session_id[:8], turn.status, turn.reason,
             turn.provider, turn.tokens, time.perf_counter() - t0)
    return JSONResponse(turn.to_dict(), status_code=429 if turn.reason in ("rate_limited", "busy", "budget") else 200)


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not (ROOT / APP_FILENAME).is_file():
        raise SystemExit(f"{APP_FILENAME} not found: run `python run_pipeline.py` first.")
    names = ", ".join(f"{p.name} ({p.model})" for p in CONFIG.providers()) or "none"
    print(f"Quote Audit with Ask the audit: http://{HOST}:{PORT}/#ask")
    print(f"   models: {names}; tracing: {'Langfuse' if langfuse_enabled() else 'off'}")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
