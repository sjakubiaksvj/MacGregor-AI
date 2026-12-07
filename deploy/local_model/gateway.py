"""A small gateway in front of the local Ollama, so the hosted demo can use the owner's laptop as its first model.

Ollama's own API must never face the internet: it can also pull, copy and delete models, and it has no key. This gateway
passes on exactly one thing, OpenAI-style chat completions for one model, and only with the secret key the Space holds:

- POST /v1/chat/completions  key required; the model is forced, max_tokens is capped, the body size is limited,
                             streaming is off, unknown fields are dropped. One request at a time (the GPU answers one
                             anyway): a second visitor gets 503 at once and the Space answers them with Groq.
- GET  /v1/models            key required; the Space's reachability check.
- everything else            404.

Request bodies (the questions) are never logged; the log has status, time and token counts only.
Started by deploy/local_model/share.py, which also opens the tunnel and points the Space at it.
"""
from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import threading
import time

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

log = logging.getLogger("local-gateway")

MAX_BODY = 256 * 1024
# what the chat sends; anything else (keep_alive, options, raw prompts, ...) is dropped
ALLOWED = {"messages", "tools", "tool_choice", "temperature", "top_p", "max_tokens", "response_format", "stop", "seed",
           "reasoning_effort"}


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": {"message": message, "type": "gateway"}}, status_code=status)


def make_app(key: str, model: str, upstream: str = "http://127.0.0.1:11434", max_tokens: int = 2000,
             timeout_s: float = 120.0, extra: dict | None = None, keep_warm_s: float = 240.0,
             transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    """``extra`` is merged into every request (e.g. {"reasoning_effort": "none"} to switch thinking off)."""
    if len(key) < 24:
        raise ValueError("the gateway key must be long and random")
    def warm() -> None:
        # an empty prompt only loads the model; keep_alive holds it in GPU memory between questions
        while True:
            try:
                httpx.post(f"{upstream}/api/generate", json={"model": model, "keep_alive": "30m"}, timeout=120)
            except httpx.HTTPError:
                pass
            time.sleep(keep_warm_s)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        if keep_warm_s > 0:
            threading.Thread(target=warm, daemon=True, name="keep-warm").start()
        yield

    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, lifespan=lifespan)
    gpu = asyncio.Lock()
    expected = f"Bearer {key}".encode()

    def authorized(request: Request) -> bool:
        return hmac.compare_digest(request.headers.get("authorization", "").encode(), expected)

    @app.get("/v1/models")
    def models(request: Request):
        if not authorized(request):
            return _error(401, "unauthorized")
        return {"object": "list", "data": [{"id": model, "object": "model", "owned_by": "local"}]}

    @app.post("/v1/chat/completions")
    async def completions(request: Request):
        if not authorized(request):
            return _error(401, "unauthorized")
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            return _error(413, "request too large")
        raw = await request.body()
        if len(raw) > MAX_BODY:
            return _error(413, "request too large")
        try:
            data = json.loads(raw)
        except ValueError:
            return _error(400, "body is not JSON")
        if not isinstance(data, dict) or not isinstance(data.get("messages"), list):
            return _error(400, "messages missing")
        body = {k: v for k, v in data.items() if k in ALLOWED}
        try:
            asked = int(body.get("max_tokens") or 700)
        except (TypeError, ValueError):
            asked = 700
        body.update(model=model, stream=False, max_tokens=max(1, min(asked, max_tokens)), **(extra or {}))
        if gpu.locked():
            return _error(503, "busy")  # the Space moves on to Groq at once
        async with gpu:
            t0 = time.perf_counter()
            try:
                async with httpx.AsyncClient(timeout=timeout_s, transport=transport) as client:
                    r = await client.post(f"{upstream}/v1/chat/completions", json=body)
            except httpx.HTTPError as exc:
                log.warning("upstream failed: %s", type(exc).__name__)
                return _error(502, "local model unavailable")
            usage = {}
            try:
                usage = r.json().get("usage") or {}
            except ValueError:
                pass
            log.info("chat %s %.1fs tokens=%s/%s", r.status_code, time.perf_counter() - t0, usage.get("prompt_tokens"),
                     usage.get("completion_tokens"))
            return JSONResponse(r.json() if r.headers.get("content-type", "").startswith("application/json")
                                else {"error": {"message": "bad upstream reply"}}, status_code=r.status_code)

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"])
    def anything_else(path: str):
        return _error(404, "not found")

    return app
