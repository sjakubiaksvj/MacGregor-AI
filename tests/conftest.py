"""Shared fixtures: the pipeline runs once per test session."""
from __future__ import annotations

import os

os.environ["PYTHONUTF8"] = "1"

import json  # noqa: E402

import pytest  # noqa: E402

from src.clean_data import build_cached  # noqa: E402
from src.evaluate_hypotheses import evaluate  # noqa: E402


@pytest.fixture(scope="session")
def data():
    return build_cached()


@pytest.fixture(scope="session")
def result(data):
    """Full evaluate() output, including the private ``_facts`` block."""
    return evaluate(data)


@pytest.fixture(scope="session")
def findings(result):
    """What findings.json contains (round-tripped through JSON like the UI sees it)."""
    payload = {k: v for k, v in result.items() if not k.startswith("_")}  # same rule as write_outputs
    return json.loads(json.dumps(payload, ensure_ascii=False, allow_nan=False))


@pytest.fixture(scope="session")
def hyp(findings):
    return {h["id"]: h for h in findings["hypotheses"]}


@pytest.fixture(autouse=True)
def _no_access_code(monkeypatch):
    """A developer's .env may hold the hosted demo's access code; tests that want one set it themselves."""
    import sys

    server = sys.modules.get("src.chat.server")
    if server is not None:
        monkeypatch.setattr(server, "ACCESS_CODE", "")
    monkeypatch.delenv("QA_ACCESS_CODE", raising=False)
