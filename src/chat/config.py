"""Limits, models and environment for the chat. Every value can be overridden by an environment variable."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from ..paths import ROOT

os.environ.setdefault("PYTHONUTF8", "1")


def load_env_file(path: Path) -> None:
    """Minimal .env reader (KEY=VALUE lines); existing environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_env_file(ROOT / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Provider:
    name: str  # "groq" or "ollama"
    base_url: str
    api_key: str
    model: str
    timeout: float
    reasoning_effort: str | None = None  # gpt-oss on Groq only


@dataclass(frozen=True)
class ChatConfig:
    # input limits
    max_chars: int = field(default_factory=lambda: _int("QA_CHAT_MAX_CHARS", 600))
    max_history_turns: int = field(default_factory=lambda: _int("QA_CHAT_HISTORY_TURNS", 3))
    # rate limits: questions per session and for the whole server in a sliding window
    session_limit: int = field(default_factory=lambda: _int("QA_CHAT_SESSION_LIMIT", 12))
    global_limit: int = field(default_factory=lambda: _int("QA_CHAT_GLOBAL_LIMIT", 40))
    window_s: int = field(default_factory=lambda: _int("QA_CHAT_WINDOW_S", 600))
    # token budget per day for the main model (Groq free tier: 200k tokens a day per model)
    daily_token_budget: int = field(default_factory=lambda: _int("QA_CHAT_DAILY_TOKENS", 150_000))
    # agent loop
    max_rounds: int = field(default_factory=lambda: _int("QA_CHAT_MAX_ROUNDS", 5))
    max_output_tokens: int = field(default_factory=lambda: _int("QA_CHAT_MAX_TOKENS", 700))
    max_answer_chars: int = 1200
    # guard rails
    injection_threshold: float = field(default_factory=lambda: _float("QA_CHAT_INJECTION_THRESHOLD", 0.9))
    guard_model: str = "meta-llama/llama-prompt-guard-2-86m"
    scope_model: str = "openai/gpt-oss-20b"
    # "auto": Groq first, then local Ollama. "ollama": local only, nothing leaves the machine. "groq": Groq only.
    provider_mode: str = field(default_factory=lambda: os.environ.get("QA_CHAT_PROVIDER", "auto").lower())

    @property
    def groq_key(self) -> str:
        return os.environ.get("GROQ_API_KEY", "")

    @property
    def local_only(self) -> bool:
        return self.provider_mode == "ollama"

    def filter_providers(self) -> list[Provider]:
        """Explore with AI: the smaller Groq model first. Mapping words onto filters is easy, and it keeps the main
        model's per-minute token budget (8k on the free tier) for the chat."""
        chain = self.providers()
        small = os.environ.get("QA_GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b")
        return sorted(chain, key=lambda p: 0 if (p.name == "groq" and p.model == small) else 1)

    def providers(self) -> list[Provider]:
        groq = Provider(
            name="groq",
            base_url="https://api.groq.com/openai/v1",
            api_key=self.groq_key,
            model=os.environ.get("QA_GROQ_MODEL", "openai/gpt-oss-120b"),
            timeout=30.0,
            reasoning_effort="low",
        )
        ollama = Provider(
            name="ollama",
            base_url=os.environ.get("QA_OLLAMA_URL", "http://127.0.0.1:11434/v1"),
            api_key="ollama",
            model=os.environ.get("QA_OLLAMA_MODEL", "gpt-oss:20b"),
            timeout=_float("QA_OLLAMA_TIMEOUT", 300.0),
        )
        # Groq's free tier limits tokens per minute per model, so a second Groq model has its own budget
        groq_small = Provider(name="groq", base_url=groq.base_url, api_key=groq.api_key,
                              model=os.environ.get("QA_GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b"), timeout=30.0,
                              reasoning_effort="low")
        groq_chain = [groq, groq_small] if groq.api_key else []
        if self.provider_mode == "ollama":
            return [ollama]
        if self.provider_mode == "groq":
            return groq_chain
        return groq_chain + [ollama]


# USD per 1M tokens (input, output), Groq list prices; local models cost nothing per call.
PRICES = {"openai/gpt-oss-120b": (0.15, 0.60), "openai/gpt-oss-20b": (0.075, 0.30)}


def cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    i, o = PRICES.get(model, (0.0, 0.0))
    return (prompt_tokens * i + completion_tokens * o) / 1_000_000


def langfuse_enabled() -> bool:
    return bool(os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"))


CONFIG = ChatConfig()
