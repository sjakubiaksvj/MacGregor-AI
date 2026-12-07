"""Deploy "Ask the audit" to a Hugging Face Space (Docker SDK) with one command.

    uv pip install huggingface_hub            # once, a dev tool; not needed to run the project
    python deploy/huggingface/deploy.py --space <hf-user>/quote-audit-ai

What it does:
1. Checks that the commit to deploy (default: the current HEAD) is on GitHub, because the Space downloads that exact
   commit of github.com/sjakubiaksvj/MacGregor-AI while it builds.
2. Creates the Space if needed (public, Docker SDK) and stores GROQ_API_KEY and the LANGFUSE_* keys as Space secrets.
   The values are read from the environment / the repo's .env and are never printed.
3. Uploads only Dockerfile and README.md, with the commit written in. A new commit means a new Dockerfile, so the
   Space rebuilds.

Needs HF_TOKEN (a Hugging Face token with write access) in the environment or in .env.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from src.chat.config import load_env_file  # noqa: E402  (reads .env without overriding the environment)

GITHUB_REPO = "sjakubiaksvj/MacGregor-AI"
SECRETS = ("GROQ_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "QA_ACCESS_CODE")
VARIABLES = ("LANGFUSE_BASE_URL",)


def on_github(sha: str) -> bool:
    req = urllib.request.Request(f"https://api.github.com/repos/{GITHUB_REPO}/commits/{sha}",
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": "quote-audit-deploy"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--space", default=os.environ.get("QA_HF_SPACE"), help="<hf-user>/<space-name>")
    ap.add_argument("--ref", default=None, help="commit to deploy (default: HEAD; must be pushed to GitHub)")
    ap.add_argument("--no-secrets", action="store_true", help="do not (re)write the Space secrets")
    args = ap.parse_args()
    if not args.space or "/" not in args.space:
        raise SystemExit("Give --space <hf-user>/<space-name> (or set QA_HF_SPACE).")

    load_env_file(ROOT / ".env")
    token = os.environ.get("HF_TOKEN")
    if not token:
        raise SystemExit("HF_TOKEN is missing: create a write token at https://huggingface.co/settings/tokens and put it in .env.")
    try:
        from huggingface_hub import HfApi
    except ImportError:
        raise SystemExit("pip install huggingface_hub (a dev tool for this script only)") from None

    sha = args.ref or subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    if not on_github(sha):
        raise SystemExit(f"Commit {sha[:10]} is not on github.com/{GITHUB_REPO} yet: push it first.")

    api = HfApi(token=token)
    api.create_repo(args.space, repo_type="space", space_sdk="docker", private=False, exist_ok=True)
    if not args.no_secrets:
        for name in SECRETS:
            if os.environ.get(name):
                api.add_space_secret(args.space, name, os.environ[name])
                print(f"secret set: {name}")
        for name in VARIABLES:
            if os.environ.get(name):
                api.add_space_variable(args.space, name, os.environ[name])
                print(f"variable set: {name}")

    with tempfile.TemporaryDirectory() as tmp:
        for name in ("Dockerfile", "README.md"):
            text = (HERE / name).read_text(encoding="utf-8").replace("__GIT_REF__", sha)
            (Path(tmp) / name).write_text(text, encoding="utf-8", newline="\n")
        api.upload_folder(repo_id=args.space, repo_type="space", folder_path=tmp,
                          commit_message=f"Deploy MacGregor-AI {sha[:10]}")

    user, name = args.space.split("/", 1)
    print(f"\nSpace:  https://huggingface.co/spaces/{args.space}")
    print(f"App:    https://{user.lower()}-{name.lower().replace('_', '-')}.hf.space/#ask")
    print("The first build takes a few minutes; follow it under 'Logs' on the Space page.")


if __name__ == "__main__":
    main()
