"""One OpenAI-compatible client for Groq and local Ollama, with a fallback chain and optional Langfuse tracing.

Both Groq and Ollama speak the OpenAI chat-completions API, so one code path serves both. When Langfuse keys are set,
the client is Langfuse's drop-in OpenAI wrapper: every call becomes a generation (model, tokens, latency) inside the
current trace. Without keys nothing is traced and nothing breaks.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from .config import CONFIG, Provider, langfuse_enabled

log = logging.getLogger(__name__)


@lru_cache(maxsize=8)
def client_for(base_url: str, api_key: str, timeout: float):
    if langfuse_enabled():
        from langfuse.openai import OpenAI  # same API, adds tracing
    else:
        from openai import OpenAI
    return OpenAI(base_url=base_url, api_key=api_key, timeout=timeout, max_retries=0)


@dataclass
class Completion:
    message: Any  # openai ChatCompletionMessage
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int


class NoProviderAvailable(RuntimeError):
    pass


_LOCAL_SEEN: dict[str, Any] = {"at": 0.0, "up": False, "url": ""}


def local_up(force: bool = False) -> bool:
    """Is the local model (Ollama, or the gateway in front of it) answering? Checked at most every 30 s, with a short
    timeout, so a laptop that is off costs about 1.5 s once instead of a timeout on every question."""
    local = next((p for p in CONFIG.providers() if p.name == "ollama"), None)
    if local is None:
        return False
    now = time.time()
    if force or now - _LOCAL_SEEN["at"] > 30 or _LOCAL_SEEN["url"] != local.base_url:
        import urllib.request

        req = urllib.request.Request(local.base_url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {local.api_key}"})
        try:
            with urllib.request.urlopen(req, timeout=1.5) as r:  # noqa: S310 - configured URL
                _LOCAL_SEEN["up"] = r.status == 200
        except Exception:  # noqa: BLE001
            _LOCAL_SEEN["up"] = False
        _LOCAL_SEEN.update(at=now, url=local.base_url)
    return bool(_LOCAL_SEEN["up"])


def mark_local_down() -> None:
    """The local model failed or timed out: skip it for the next 30 s."""
    _LOCAL_SEEN.update(at=time.time(), up=False)


def usable_providers() -> list[Provider]:
    """The configured chain without a local model that is not answering right now."""
    return [p for p in CONFIG.providers() if p.name != "ollama" or local_up()]


def _is_fallback_error(exc: Exception) -> bool:
    """Errors where trying the next provider makes sense: rate limits, timeouts, connection and server errors."""
    import openai

    if isinstance(exc, (openai.RateLimitError, openai.APIConnectionError, openai.APITimeoutError, openai.InternalServerError)):
        return True
    return isinstance(exc, openai.APIStatusError) and exc.status_code in (404, 413, 429, 498, 500, 502, 503)


MAX_WAIT_S = 20.0


def _retry_after(exc: Exception) -> float | None:
    """Seconds Groq asks us to wait on a per-minute limit (header or 'try again in 11.3s'); None for daily limits."""
    import openai

    if not isinstance(exc, openai.RateLimitError):
        return None
    msg = str(exc)
    if "per day" in msg or "(TPD)" in msg or "(RPD)" in msg:
        return None
    try:
        return float(exc.response.headers.get("retry-after"))
    except (TypeError, ValueError, AttributeError):
        pass
    m = re.search(r"try again in ([\d.]+)(ms|s)", msg)
    if not m:
        return None
    return float(m.group(1)) / (1000 if m.group(2) == "ms" else 1)


def _is_bad_tool_call(exc: Exception) -> bool:
    import openai

    return isinstance(exc, openai.BadRequestError) and "tool call" in str(exc).lower()


def chat(messages: list[dict], *, tools: list[dict] | None = None, tool_choice: str | None = None,
         providers: list[Provider] | None = None, max_tokens: int | None = None, name: str = "agent-step",
         response_format: dict | None = None) -> Completion:
    """Call the first provider that answers. Raises NoProviderAvailable when all fail."""
    chain = providers if providers is not None else CONFIG.providers()
    errors = []
    for p in chain:
        kwargs: dict[str, Any] = {"model": p.model, "messages": messages, "max_tokens": max_tokens or CONFIG.max_output_tokens,
                                  "temperature": 0.2}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = tool_choice or "auto"
        if p.reasoning_effort:
            kwargs["reasoning_effort"] = p.reasoning_effort
        if response_format:
            kwargs["response_format"] = response_format
        if langfuse_enabled():
            kwargs["name"] = name
            kwargs["metadata"] = {"provider": p.name}
        t0 = time.perf_counter()
        resp = None
        for attempt in range(2):
            try:
                resp = client_for(p.base_url, p.api_key, p.timeout).chat.completions.create(**kwargs)
                break
            except Exception as exc:  # noqa: BLE001
                # gpt-oss sometimes emits a malformed tool call; Groq rejects it with 400. One more try usually works.
                if attempt == 0 and _is_bad_tool_call(exc):
                    log.warning("provider %s returned a malformed tool call, retrying once", p.name)
                    continue
                # A short per-minute rate limit on the best model: waiting beats a weaker model's answer.
                wait = _retry_after(exc)
                if attempt == 0 and wait is not None and wait <= MAX_WAIT_S:
                    log.warning("provider %s rate-limited, waiting %.1fs", p.name, wait)
                    time.sleep(wait + 0.5)
                    continue
                if _is_fallback_error(exc) or _is_bad_tool_call(exc):
                    log.warning("provider %s failed (%s), trying the next one", p.name, type(exc).__name__)
                    import openai

                    # unreachable or too slow: skip it for a while; "busy" (503, another visitor) is not a reason
                    if p.name == "ollama" and isinstance(exc, (openai.APIConnectionError, openai.APITimeoutError)):
                        mark_local_down()
                    errors.append(f"{p.name}: {type(exc).__name__}")
                    break
                raise
        if resp is None:
            continue
        usage = getattr(resp, "usage", None)
        return Completion(
            message=resp.choices[0].message,
            provider=p.name,
            model=p.model,
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )
    raise NoProviderAvailable("; ".join(errors) or "no model provider configured")
