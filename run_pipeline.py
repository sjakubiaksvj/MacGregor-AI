"""One command from raw CSVs to the offline report.

    python run_pipeline.py              # clean -> statistics -> brief -> UI build -> MacGregor-Quote-Audit.html
    uv run python run_pipeline.py       # same, inside a uv-managed environment
    python run_pipeline.py --desktop    # also copy the HTML to the Desktop and, on Windows, add a "Quote Audit" app shortcut
    python run_pipeline.py --open       # open the HTML when done
    python run_pipeline.py --test       # run pytest before building the UI
    python run_pipeline.py --refresh-ai # regenerate the Claude caches (needs ANTHROPIC_API_KEY)
    python run_pipeline.py --skip-ui    # statistics only; reuse the last HTML build
    python run_pipeline.py --serve      # build, then serve the report with the "Ask the audit" chat on 127.0.0.1:8765
    python run_pipeline.py --share      # serve, and share it through a temporary public https link (Cloudflare Tunnel)

Without uv and without the Python packages, the script creates ``.venv``,
installs ``requirements.txt`` into it and re-runs itself there.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

os.environ["PYTHONUTF8"] = "1"
ROOT = Path(__file__).resolve().parent
UI_DIR = ROOT / "ui"
APP_FILENAME = "MacGregor-Quote-Audit.html"
VENV = ROOT / ".venv"
REQUIRED = ("pandas", "numpy", "scipy", "statsmodels", "pydantic")
CHAT_REQUIRED = ("fastapi", "uvicorn", "openai", "langfuse")  # only for --serve / --share


# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------

def _venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def ensure_python_env(chat: bool = False) -> None:
    """Re-exec inside .venv (created on first run) when the packages are missing (with ``chat``, also the chat's)."""
    if sys.version_info < (3, 11):
        raise SystemExit(f"Python 3.11+ is required (found {sys.version.split()[0]}).")
    missing = []
    for mod in REQUIRED + (CHAT_REQUIRED if chat else ()):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if not missing:
        return
    if os.environ.get("QUOTE_AUDIT_BOOTSTRAPPED"):
        raise SystemExit(f"Packages still missing after bootstrap: {missing}. Install requirements.txt manually.")
    print(f"[setup] missing {', '.join(missing)}; preparing {VENV.name} ...", flush=True)
    py = _venv_python()
    if not py.exists():
        subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
    subprocess.run([str(py), "-m", "pip", "install", "--quiet", "--upgrade", "pip"], check=True)
    subprocess.run([str(py), "-m", "pip", "install", "--quiet", "-r", str(ROOT / "requirements.txt")], check=True)
    env = dict(os.environ, QUOTE_AUDIT_BOOTSTRAPPED="1")
    raise SystemExit(subprocess.run([str(py), str(Path(__file__).resolve()), *sys.argv[1:]], env=env).returncode)


def desktop_dir() -> Path:
    """The real Desktop folder: SHGetFolderPathW follows OneDrive redirection on Windows."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        CSIDL_DESKTOPDIRECTORY = 0x0010
        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        if ctypes.windll.shell32.SHGetFolderPathW(None, CSIDL_DESKTOPDIRECTORY, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    return Path.home() / "Desktop"


APP_ICON = ROOT / "assets" / "quote-audit-app.ico"


def make_app_shortcut(html: Path) -> Path | None:
    """Windows only: a "Quote Audit" shortcut on the Desktop that opens the report in its own app window
    (Edge or Chrome with --app) under the white anchor icon. Returns None where that is not possible."""
    if sys.platform != "win32":
        return None
    browsers = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ]
    exe = next((b for b in browsers if b.is_file()), None)
    if exe is None:
        return None
    lnk = html.parent / "Quote Audit.lnk"
    q = lambda x: str(x).replace("'", "''")  # noqa: E731
    ps = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('" + q(lnk) + "'); "
        "$s.TargetPath = '" + q(exe) + "'; "
        "$s.Arguments = '--app=\"" + q(html.as_uri()) + "\"'; "
        "$s.IconLocation = '" + q(APP_ICON) + ",0'; "
        "$s.Description = 'Quote Audit'; $s.Save()"
    )
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True, encoding="utf-8")
    return lnk if r.returncode == 0 and lnk.is_file() else None


def step(msg: str) -> float:
    print(f"\n== {msg}", flush=True)
    return time.perf_counter()


def done(t0: float, extra: str = "") -> None:
    print(f"   done in {time.perf_counter() - t0:.1f}s{(' · ' + extra) if extra else ''}", flush=True)


# ---------------------------------------------------------------------------
# Pipeline steps
# ---------------------------------------------------------------------------

def refresh_ai_caches() -> None:
    """Regenerate the part taxonomy and customer map with Claude (structured outputs)."""
    from src import ai_enrichment as ai
    from src.clean_data import load_raw

    raw = load_raw()
    ql = raw["quote_lines"]
    charges = (
        ql[ql["material_number"].isin(ai.CHARGE_MATERIALS)].groupby("material_number")["material_description"].first().to_dict()
    )
    tax = ai.refresh_part_taxonomy(ql["material_description"].dropna().unique(), charges)
    print(f"   part taxonomy: {len(tax.entries)} descriptions re-classified by {ai.MODEL}")

    cmap = ai.build_customer_entity_map(ql["customer_name"].dropna().unique(), raw["customers"])
    ambiguous = [e.raw_name for e in cmap.entries if e.alternative_ids]
    if ambiguous:
        vessels = raw["vessels"][["imo_number", "ship_manager"]]
        sub = ql[ql["customer_name"].isin(ambiguous)].drop_duplicates("quotation_number").merge(vessels, on="imo_number", how="left")
        evidence = {n: str(sub.loc[sub["customer_name"] == n, "ship_manager"].value_counts().head(5).to_dict()) for n in ambiguous}
        cmap = ai.adjudicate_ambiguous_customers(cmap, evidence)
    ai.write_json(ai.CUSTOMER_MAP_PATH, cmap.model_dump())
    print(f"   customer map: {len(cmap.entries)} names, {len(ambiguous)} ambiguous reviewed by {ai.MODEL}")


def run_statistics(refresh_ai: bool) -> None:
    from src import ai_enrichment as ai
    from src.clean_data import build
    from src.evaluate_hypotheses import evaluate, write_outputs
    from src.paths import BUILD_DIR, OUTPUTS_DIR, ensure_dirs

    ensure_dirs()
    if refresh_ai:
        if ai.credentials_available():
            t = step("Refreshing AI caches with Claude")
            refresh_ai_caches()
            done(t)
        else:
            print("\n[refresh-ai] ANTHROPIC_API_KEY is not set: keeping the committed caches in mappings/.")
            refresh_ai = False

    t = step("Cleaning data (two grains, six traps)")
    data = build()
    data.quotes.to_csv(BUILD_DIR / "clean_quotes.csv", index=False, encoding="utf-8")
    data.part_lines.to_csv(BUILD_DIR / "clean_part_lines.csv", index=False, encoding="utf-8")
    ai.write_json(OUTPUTS_DIR / "data_hygiene.json", data.hygiene)
    done(t, f"clean_quotes {len(data.quotes):,} rows · clean_part_lines {len(data.part_lines):,} rows")

    t = step("Testing 16 sales beliefs")
    out = evaluate(data)
    if refresh_ai:
        cache = ai.refresh_narratives(out["_facts"])
        out = evaluate(data, narrative_cache_override=cache)
    write_outputs(out)
    counts = ", ".join(f"{v} {k}" for k, v in out["meta"]["verdict_counts"].items())
    done(t, counts)
    print(f"   narratives: {out['meta']['narrative_source']}")


def run_tests() -> None:
    t = step("Running pytest")
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=ROOT, check=True)
    done(t)


def build_ui() -> Path:
    npm = shutil.which("npm")  # resolves npm.cmd on Windows
    if not npm:
        raise SystemExit(
            "npm was not found on PATH. Install Node.js 20+ (https://nodejs.org) and re-run, "
            "or use --skip-ui to keep the existing MacGregor-Quote-Audit.html."
        )
    if not (UI_DIR / "node_modules").is_dir():
        t = step("Installing UI dependencies (first run only)")
        cmd = [npm, "ci"] if (UI_DIR / "package-lock.json").is_file() else [npm, "install"]
        subprocess.run([*cmd, "--no-fund", "--no-audit"], cwd=UI_DIR, check=True)
        done(t)
    t = step("Building the single-file report (Vite + vite-plugin-singlefile)")
    subprocess.run([npm, "run", "build"], cwd=UI_DIR, check=True)
    built = UI_DIR / "dist" / "index.html"
    if not built.is_file():
        raise SystemExit("UI build finished but ui/dist/index.html is missing.")
    target = ROOT / APP_FILENAME
    shutil.copyfile(built, target)
    done(t, f"{target.name} {target.stat().st_size / 1e6:.2f} MB")
    return target


def open_file(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=False)
    else:
        webbrowser.open(path.as_uri())


def main() -> None:
    ap = argparse.ArgumentParser(description="Build the quote win/loss audit report.")
    ap.add_argument("--desktop", action="store_true", help="also copy the HTML to the Desktop (and add a Quote Audit app shortcut on Windows)")
    ap.add_argument("--open", action="store_true", help="open the HTML when done")
    ap.add_argument("--test", action="store_true", help="run pytest before building the UI")
    ap.add_argument("--refresh-ai", action="store_true", help="regenerate Claude caches (needs ANTHROPIC_API_KEY)")
    ap.add_argument("--skip-ui", action="store_true", help="skip the npm build and reuse the last HTML")
    ap.add_argument("--serve", action="store_true", help="serve the report with the 'Ask the audit' chat on http://127.0.0.1:8765")
    ap.add_argument("--share", action="store_true", help="--serve, plus a temporary public https link (needs cloudflared)")
    args = ap.parse_args()

    ensure_python_env(chat=args.serve or args.share)
    sys.path.insert(0, str(ROOT))
    t0 = time.perf_counter()
    run_statistics(args.refresh_ai)
    if args.test:
        run_tests()
    target = ROOT / APP_FILENAME
    if not args.skip_ui:
        target = build_ui()
    elif not target.is_file():
        raise SystemExit(f"--skip-ui given but {APP_FILENAME} does not exist yet.")

    if args.desktop:
        dest = desktop_dir() / APP_FILENAME
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(target, dest)
        print(f"\nCopied to Desktop: {dest}")
        lnk = make_app_shortcut(dest)
        if lnk:
            print(f"App shortcut: {lnk} (opens the report in its own window)")
    print(f"\nReport: {target}")
    print("Analyst brief: outputs/CORRELATIONS_BRIEF.md · findings: outputs/findings.json")
    print(f"Total {time.perf_counter() - t0:.1f}s")
    if args.serve or args.share:
        serve(args.open, share=args.share)
    elif args.open:
        open_file(target)


def serve(open_browser: bool, share: bool = False) -> None:
    """Start the local chat server (src/chat/server.py); the page finds it and switches the Ask view on."""
    for mod in ("fastapi", "uvicorn", "openai"):
        try:
            __import__(mod)
        except ImportError:
            raise SystemExit("The chat needs fastapi, uvicorn and openai: pip install -r requirements.txt") from None
    from src.chat import server

    tunnel = start_tunnel(server.PORT) if share else None
    if open_browser:
        webbrowser.open(f"http://{server.HOST}:{server.PORT}/#ask")
    try:
        server.main()
    finally:
        if tunnel is not None:
            tunnel.terminate()


def start_tunnel(port: int) -> subprocess.Popen:
    """A Cloudflare quick tunnel: a temporary https://….trycloudflare.com address that forwards to this machine only while
    this command runs. No account needed. The API keys stay here; visitors only see the page and its answers."""
    exe = shutil.which("cloudflared") or next(
        (str(p) for p in (Path.home() / ".local/bin/cloudflared", Path.home() / "bin/cloudflared") if p.is_file()), None)
    if not exe:
        raise SystemExit(
            "--share needs cloudflared: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/\n"
            "(Windows: winget install --id Cloudflare.cloudflared · macOS: brew install cloudflared)")
    proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")

    def watch() -> None:
        shown = False
        for line in proc.stdout:  # type: ignore[union-attr]
            m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
            if m and not shown:
                shown = True
                print(f"\n  Share this link (works while this command runs): {m.group(0)}/#ask\n"
                      f"  Explore with AI: {m.group(0)}/#explore\n", flush=True)

    threading.Thread(target=watch, daemon=True).start()
    print("Opening a public link through Cloudflare Tunnel ...", flush=True)
    return proc


if __name__ == "__main__":
    main()
