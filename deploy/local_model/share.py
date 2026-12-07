"""Let the hosted demo answer with this laptop's local model while this command runs; Groq takes over when it stops.

    .venv/bin/python deploy/local_model/share.py                          # model from QA_OLLAMA_MODEL, Space from .env
    .venv/bin/python deploy/local_model/share.py --model qwen9b-agent --no-think
    .venv/bin/python deploy/local_model/share.py --no-space               # gateway + tunnel only, print the URL

What it does:
1. Starts the gateway (deploy/local_model/gateway.py) on 127.0.0.1 with a new random key: only chat completions, only
   the one model, one request at a time. Ollama itself stays on 127.0.0.1.
2. Opens a Cloudflare quick tunnel to the gateway (a new random https://….trycloudflare.com address each start) and
   checks the gateway through it.
3. Writes the address and the model to the Space as variables (QA_OLLAMA_URL, QA_OLLAMA_MODEL, QA_CHAT_PROVIDER=auto,
   QA_PROVIDER_ORDER=local-first) and the key as a secret (QA_OLLAMA_API_KEY). The Space restarts (about a minute).
4. Waits. Ctrl+C closes the tunnel; the Space notices within 30 s and answers with Groq. The key dies with the run.

Needs HF_TOKEN (write access) in the environment or .env, cloudflared, and Ollama with the model pulled.
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.chat.config import load_env_file  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gateway import make_app  # noqa: E402

DEFAULT_SPACE = "sjakubiaksvj/quote-audit-ai"


def cloudflared() -> str:
    exe = shutil.which("cloudflared") or next(
        (str(p) for p in (Path.home() / ".local/bin/cloudflared", Path.home() / "bin/cloudflared") if p.is_file()), None)
    if not exe:
        raise SystemExit("cloudflared is needed: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/")
    return exe


def open_tunnel(port: int) -> tuple[subprocess.Popen, str]:
    proc = subprocess.Popen([cloudflared(), "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    found: dict[str, str] = {}

    def watch() -> None:
        for line in proc.stdout:  # type: ignore[union-attr]
            m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
            if m and "url" not in found:
                found["url"] = m.group(0)

    threading.Thread(target=watch, daemon=True).start()
    for _ in range(60):
        if "url" in found:
            return proc, found["url"]
        if proc.poll() is not None:
            break
        time.sleep(0.5)
    proc.terminate()
    raise SystemExit("cloudflared did not give a tunnel address")


def reachable(url: str, key: str, tries: int = 10) -> bool:
    """The new trycloudflare name takes a few seconds to exist. Asking too early makes some resolvers (WSL) cache the
    miss for minutes, so wait first; a miss here is only a warning, the Space checks from outside."""
    time.sleep(8)
    req = urllib.request.Request(f"{url}/v1/models", headers={"Authorization": f"Bearer {key}", "User-Agent": "qa-share"})
    for _ in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310 - our own tunnel
                if r.status == 200:
                    return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(2)
    return False


def space_uses_local(space: str, model: str, wait_s: int = 300) -> bool:
    """Poll the Space's health until the local model is first in its chain (it restarts after the variables change).
    Each variable can trigger its own restart, so it must hold on three checks in a row, 10 s apart."""
    import json

    host = space.replace("/", "-").replace("_", "-").lower()
    url = f"https://{host}.hf.space/api/health"
    end = time.time() + wait_s
    time.sleep(20)  # the old container still answers for a few seconds
    streak = 0
    while time.time() < end:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "qa-share"})
            with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 - our Space
                providers = json.load(r).get("providers", [])
            streak = streak + 1 if providers and providers[0].get("model") == model else 0
        except Exception:  # noqa: BLE001
            streak = 0
        if streak >= 3:
            return True
        time.sleep(10)
    return False


def ollama_has(model: str) -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3) as r:  # noqa: S310 - local
            import json

            names = {m["name"] for m in json.load(r).get("models", [])}
    except Exception:  # noqa: BLE001
        raise SystemExit("Ollama is not running on 127.0.0.1:11434") from None
    return model in names or f"{model}:latest" in names


def warm_up(model: str, timeout_s: int = 300) -> float:
    """Load the model onto the GPU before the Space points here. A cold load takes up to a minute or more; a question
    arriving during it would wait past the Space's per-call timeout and go to Groq instead."""
    import json

    t0 = time.time()
    body = json.dumps({"model": model, "prompt": "", "keep_alive": "30m"}).encode()
    req = urllib.request.Request("http://127.0.0.1:11434/api/generate", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout_s) as r:  # noqa: S310 - local
        r.read()
    return time.time() - t0


def main() -> None:
    load_env_file(ROOT / ".env")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default=os.environ.get("QA_OLLAMA_MODEL", "qwen9b-agent"))
    ap.add_argument("--space", default=os.environ.get("QA_HF_SPACE", DEFAULT_SPACE))
    ap.add_argument("--port", type=int, default=8790)
    ap.add_argument("--no-think", action="store_true", help="switch the model's thinking off (faster answers)")
    ap.add_argument("--no-space", action="store_true", help="do not touch the Space; print the URL and key name only")
    a = ap.parse_args()

    import socket

    with socket.socket() as probe:  # a second copy would point the Space at a tunnel whose gateway never started
        if probe.connect_ex(("127.0.0.1", a.port)) == 0:
            raise SystemExit(f"Port {a.port} is in use: share.py is probably running already (one copy at a time). "
                             "Stop it with Ctrl+C first, or pass --port.")
    if not ollama_has(a.model):
        raise SystemExit(f"Ollama has no model {a.model!r}: ollama pull / ollama create it first")
    print(f"Loading {a.model} onto the GPU ...", flush=True)
    try:
        print(f"Model ready in {warm_up(a.model):.0f} s.", flush=True)
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(f"Ollama could not load {a.model}: {exc}") from None
    key = secrets.token_urlsafe(32)  # new each run, never printed
    extra = {"reasoning_effort": "none"} if a.no_think else None

    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    server = uvicorn.Server(uvicorn.Config(make_app(key, a.model, extra=extra), host="127.0.0.1", port=a.port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    time.sleep(1.0)

    tunnel, url = open_tunnel(a.port)
    print(f"Tunnel: {url}  (gateway on 127.0.0.1:{a.port}, model {a.model}{', thinking off' if a.no_think else ''})", flush=True)
    if reachable(url, key):
        print("Gateway answers through the tunnel.", flush=True)
    else:
        print("Could not reach the tunnel from this machine (often a cached DNS miss here); the Space check below decides.",
              flush=True)

    if not a.no_space:
        token = os.environ.get("HF_TOKEN")
        if not token:
            tunnel.terminate()
            raise SystemExit("HF_TOKEN missing (environment or .env)")
        from huggingface_hub import HfApi

        api = HfApi(token=token)
        api.add_space_secret(a.space, "QA_OLLAMA_API_KEY", key)
        for name, value in (("QA_OLLAMA_URL", f"{url}/v1"), ("QA_OLLAMA_MODEL", a.model), ("QA_CHAT_PROVIDER", "auto"),
                            ("QA_PROVIDER_ORDER", "local-first")):
            api.add_space_variable(a.space, name, value)
        print(f"Space {a.space} restarts with this laptop first (about a minute) ...", flush=True)
        if space_uses_local(a.space, a.model):
            print("The Space answers with this laptop's model now. Groq takes over when this stops.", flush=True)
        else:
            print("The Space does not list the local model yet: check its Logs; it answers with Groq meanwhile.", flush=True)

    print("Running. Ctrl+C to stop.", flush=True)

    def _stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _stop)  # `kill` closes the tunnel too, not only Ctrl+C
    try:
        while tunnel.poll() is None:
            time.sleep(1)
        print("cloudflared stopped.", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        tunnel.terminate()
        print("Tunnel closed: the Space answers with Groq again.", flush=True)


if __name__ == "__main__":
    main()
