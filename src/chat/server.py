"""Local server for the chat mode: serves the report and the chat API on 127.0.0.1.

    python run_pipeline.py --serve          # build, then serve on http://127.0.0.1:8765
    python -m src.chat.server               # serve the report that is already built

The page is the same single HTML file; served over http it finds /api/health and switches the Ask view on.
Conversation history is kept on the server per session (the client sends only its session id and the new question),
so a client cannot plant fake assistant turns in the history.
"""
from __future__ import annotations

import hmac
import logging
import os
import threading
import time
from collections import OrderedDict

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from ..paths import APP_FILENAME, ROOT
from . import agent, filters, llm
from .config import CONFIG, langfuse_enabled
from .guardrails import LIMITER, REFUSE, RateLimiter

log = logging.getLogger("ask-the-audit")
HOST = os.environ.get("QA_CHAT_HOST", "127.0.0.1")
PORT = int(os.environ.get("QA_CHAT_PORT", "8765"))
MAX_SESSIONS = 500

# The session id is chosen by the browser, so a visitor could start a new session for every question. Behind a shared
# link (`run_pipeline.py --share`, Cloudflare Tunnel) each visitor also gets a limit per address: Cloudflare sends the
# visitor's IP in CF-Connecting-IP. Locally every request comes from 127.0.0.1.
IP_CHAT = RateLimiter(session_limit=int(os.environ.get("QA_CHAT_PER_IP", "20")), global_limit=10**9,
                      window_s=CONFIG.window_s, daily_tokens=10**12)
IP_FILTERS = RateLimiter(session_limit=int(os.environ.get("QA_FILTERS_PER_IP", "60")), global_limit=10**9,
                         window_s=CONFIG.window_s, daily_tokens=10**12)


# Behind a hosting proxy (Hugging Face Spaces) every request comes from the proxy; QA_TRUST_FORWARDED_FOR=1 takes the
# visitor from X-Forwarded-For instead. Only set it where a proxy you trust writes that header.
TRUST_FORWARDED = os.environ.get("QA_TRUST_FORWARDED_FOR") == "1"
# Where the page may be shown in a frame (the Space page frames the app); by default only by itself.
FRAME_ANCESTORS = os.environ.get("QA_FRAME_ANCESTORS", "").strip()


# Optional access code for a public link (the hosted demo, where the chat may run on the owner's laptop): the report
# stays open, the AI endpoints want the code in the X-Access-Code header. Wrong codes are limited per address.
ACCESS_CODE = os.environ.get("QA_ACCESS_CODE", "").strip()
CODE_FAILS = RateLimiter(session_limit=8, global_limit=10**9, window_s=900, daily_tokens=10**12)
LOCKED = ("This demo needs the access code from the email. Enter it once above the chat; the browser remembers it.")


def code_required(request: Request) -> bool:
    """The owner on this computer needs no code; through a tunnel or a proxy it is asked."""
    if not ACCESS_CODE:
        return False
    direct = not (request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for"))
    return not (direct and request.client and request.client.host in ("127.0.0.1", "::1"))


def access_denied(request: Request) -> JSONResponse | None:
    """None when the request may use the AI endpoints, else the 401/429 response to send."""
    if not code_required(request):
        return None
    given = request.headers.get("x-access-code", "").strip()
    if given and hmac.compare_digest(given.encode(), ACCESS_CODE.encode()):
        return None
    if CODE_FAILS.check(client_ip(request)):  # too many wrong codes from this address
        return JSONResponse({"status": "blocked", "reason": "access_code_limit", "answer": REFUSE["rate_limited"]}, status_code=429)
    return JSONResponse({"status": "blocked", "reason": "access_code", "answer": LOCKED}, status_code=401)


def client_ip(request: Request) -> str:
    if TRUST_FORWARDED and request.headers.get("x-forwarded-for"):
        return request.headers["x-forwarded-for"].split(",")[0].strip()
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "unknown")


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
app = FastAPI(title="Quote Audit: Ask the audit", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    if FRAME_ANCESTORS:
        resp.headers["Content-Security-Policy"] = f"frame-ancestors 'self' {FRAME_ANCESTORS}"
    else:
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    return resp


@app.get("/")
def index():
    return FileResponse(ROOT / APP_FILENAME, media_type="text/html")


def ollama_up() -> bool:
    return llm.local_up()


def usable_providers():
    return llm.usable_providers()


@app.get("/api/health")
def health(request: Request):
    providers = usable_providers()
    return {
        "ok": bool(providers),
        "providers": [{"name": p.name, "model": p.model} for p in providers],
        "local_only": CONFIG.local_only,
        "tracing": langfuse_enabled(),
        "limits": {"max_chars": CONFIG.max_chars, "per_session": CONFIG.session_limit, "window_minutes": CONFIG.window_s // 60},
        "tokens_today": LIMITER.tokens_today,
        "daily_token_budget": CONFIG.daily_token_budget,
        "access": "code" if code_required(request) else "open",
    }


@app.get("/api/access")
def access(request: Request):
    """Lets the page check a code before it stores it."""
    denied = access_denied(request)
    return denied or {"ok": True}


class FilterRequest(BaseModel):
    session_id: str = Field(min_length=6, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    text: str = Field(max_length=4000)


@app.post("/api/filters")
def explore_filters(req: FilterRequest, request: Request):
    """Explore with AI: a sentence -> filters from the closed lists of Explore values."""
    denied = access_denied(request)
    if denied:
        return denied
    limited = IP_FILTERS.check(client_ip(request))
    if limited:
        res = filters.FilterResult(status="blocked", reason=limited, refusal=REFUSE[limited])
        return JSONResponse(res.to_dict(), status_code=429)
    res = filters.read_filters(req.text, session_id=req.session_id)
    log.info("filters %s status=%s reason=%s provider=%s %s", req.session_id[:8], res.status, res.reason, res.provider, res.code)
    return JSONResponse(res.to_dict(), status_code=429 if res.reason in ("rate_limited", "busy", "budget") else 200)


@app.post("/api/chat")
def chat(req: ChatRequest, request: Request):
    t0 = time.perf_counter()
    denied = access_denied(request)
    if denied:
        return denied
    limited = IP_CHAT.check(client_ip(request))
    if limited:
        turn = agent.Turn(answer=REFUSE[limited], status="blocked", reason=limited)
        return JSONResponse(turn.to_dict(), status_code=429)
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
    names = ", ".join(f"{p.name} ({p.model})" for p in usable_providers()) or "none"
    print(f"Quote Audit with Ask the audit: http://{HOST}:{PORT}/#ask")
    print(f"   models: {names}; tracing: {'Langfuse' if langfuse_enabled() else 'off'}")
    if names == "none":
        print("   No language model yet: the report works, the AI features stay off. Copy .env.example to .env and add a free\n"
              "   GROQ_API_KEY (https://console.groq.com/keys), or install Ollama and run: ollama pull gpt-oss:20b")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
