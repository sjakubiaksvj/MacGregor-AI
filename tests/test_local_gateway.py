"""The gateway that lets the hosted demo use the owner's laptop: only chat completions, only one model, only with the key."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy" / "local_model"))
from gateway import make_app  # noqa: E402

KEY = "k" * 40
seen: list[dict] = []


def _ollama(request: httpx.Request) -> httpx.Response:
    seen.append(json.loads(request.content))
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "ok"}}],
                                     "usage": {"prompt_tokens": 3, "completion_tokens": 1}})


def client(**kw) -> TestClient:
    seen.clear()
    return TestClient(make_app(KEY, "qwen9b-agent", keep_warm_s=0, transport=httpx.MockTransport(_ollama), **kw))


AUTH = {"Authorization": f"Bearer {KEY}"}


def test_key_is_required():
    c = client()
    body = {"messages": [{"role": "user", "content": "hi"}]}
    assert c.post("/v1/chat/completions", json=body).status_code == 401
    assert c.post("/v1/chat/completions", json=body, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.get("/v1/models").status_code == 401
    assert c.get("/v1/models", headers=AUTH).json()["data"][0]["id"] == "qwen9b-agent"
    assert not seen


def test_model_forced_tokens_capped_unknown_fields_dropped():
    c = client(max_tokens=1500, extra={"reasoning_effort": "none"})
    r = c.post("/v1/chat/completions", headers=AUTH, json={
        "model": "some-other-model", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 99999,
        "stream": True, "keep_alive": -1, "options": {"num_gpu": 0}, "tools": []})
    assert r.status_code == 200 and r.json()["choices"][0]["message"]["content"] == "ok"
    sent = seen[-1]
    assert sent["model"] == "qwen9b-agent" and sent["max_tokens"] == 1500 and sent["stream"] is False
    assert "keep_alive" not in sent and "options" not in sent and sent["reasoning_effort"] == "none"


def test_nothing_but_chat_completions():
    c = client()
    for method, path in (("POST", "/api/pull"), ("DELETE", "/api/delete"), ("POST", "/api/generate"), ("GET", "/api/tags"),
                         ("POST", "/v1/embeddings")):
        assert c.request(method, path, headers=AUTH).status_code == 404
    assert c.post("/v1/chat/completions", headers=AUTH, content=b"x" * (300 * 1024)).status_code == 413
    assert c.post("/v1/chat/completions", headers=AUTH, json={"prompt": "raw"}).status_code == 400
    assert not seen


def test_key_must_be_long():
    import pytest

    with pytest.raises(ValueError):
        make_app("short", "m", keep_warm_s=0)
