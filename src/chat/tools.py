"""Deterministic tools the chat model can call. Every number the chat shows comes from here.

The tools read ``outputs/findings.json``, the same file the page is built from. ``query_quotes`` decodes the packed
decided-quote columns the Explore tab uses, so a number in the chat always matches the number in Explore.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from ..paths import OUTPUTS_DIR

MIN_N = 30  # the Explore tab greys out groups smaller than this
LETTER = "abcdefghi"  # Explore filter code: one letter per dimension, in DIMS order


@dataclass(frozen=True)
class Explore:
    n: int
    dims: list[dict]
    accounts: list[dict]
    cols: dict[str, list[int]]


@lru_cache(maxsize=1)
def findings() -> dict:
    with open(OUTPUTS_DIR / "findings.json", encoding="utf-8") as fh:
        return json.load(fh)


def beliefs() -> dict[str, dict]:
    return {h["id"]: h for h in findings()["hypotheses"]}


@lru_cache(maxsize=1)
def explore() -> Explore:
    e = findings()["explore"]
    n = e["n"]

    def decode(s: str, width: int) -> list[int]:
        return [int(s[i * width:(i + 1) * width], 36) for i in range(n)]

    cols = {k: decode(v, 2 if k == "account" else 1) for k, v in e["cols"].items()}
    return Explore(n=n, dims=e["dims"], accounts=e["accounts"], cols=cols)


def pct(rate: float | None) -> float | None:
    return None if rate is None else round(rate * 100, 1)


# ---------------------------------------------------------------------------
# Filter resolution: loose words from the model -> exact Explore values
# ---------------------------------------------------------------------------

_ALIASES = {
    "office": {"americas": "M08", "america": "M08", "usa": "M08", "singapore": "M04", "china": "M05", "japan": "M06",
               "korea": "M06", "middle east": "M03", "europe north": "M01", "europe south": "M02",
               "compressor centre": "M07", "compressor center": "M07"},
    "product": {"compressor": "Compressors", "compressors": "Compressors", "express": "Spare Parts Express",
                "service": "Service Package", "spare parts": "Spare Parts"},
    "tier": {"a": "A · Priority", "priority": "A · Priority", "b": "B · Grow", "grow": "B · Grow", "c": "C · Recurring",
             "recurring": "C · Recurring", "d": "D · Account", "unclassified": "Unclassified"},
}


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).replace("–", "-").replace("—", "-").strip().lower())


def resolve_value(dim: dict, wanted: str) -> int | None:
    """Index of the Explore value that ``wanted`` names, or None. Exact, then alias, then unique partial match."""
    values = dim["values"]
    w = _norm(wanted)
    if not w:
        return None
    for i, v in enumerate(values):
        if _norm(v) == w:
            return i
    alias = _ALIASES.get(dim["key"], {}).get(w)
    if alias:
        w = _norm(alias)
        for i, v in enumerate(values):
            if _norm(v) == w or _norm(v).startswith(w):
                return i
    hits = [i for i, v in enumerate(values) if _norm(v).startswith(w) or w in _norm(v)]
    if len(hits) == 1:
        return hits[0]
    # "Spare Parts" is also the start of "Spare Parts Express": prefer the exact head before " · " or the shortest
    if len(hits) > 1:
        heads = [i for i in hits if _norm(values[i]).split(" · ")[0] == w]
        return heads[0] if len(heads) == 1 else min(hits, key=lambda i: len(values[i]))
    return None


def resolve_filters(filters: dict[str, Any] | None) -> tuple[dict[str, list[int]], list[str]]:
    """Turn ``{"product": ["compressors"], "office": ["M08"]}`` into value indexes; report what was not understood."""
    ex = explore()
    by_key = {d["key"]: d for d in ex.dims}
    out: dict[str, list[int]] = {}
    unknown: list[str] = []
    for key, raw_vals in (filters or {}).items():
        vals = raw_vals if isinstance(raw_vals, list) else [raw_vals]
        if key == "account":
            names = [_norm(a["name"]) for a in ex.accounts]
            for v in vals:
                hits = [i for i, nm in enumerate(names) if _norm(v) and _norm(v) in nm]
                if hits:
                    out.setdefault("account", []).extend(hits[:10])
                else:
                    unknown.append(f"account={v}")
            continue
        dim = by_key.get(key)
        if dim is None:
            unknown.append(str(key))
            continue
        for v in vals:
            i = resolve_value(dim, str(v))
            if i is None:
                unknown.append(f"{key}={v}")
            elif i not in out.setdefault(key, []):
                out[key].append(i)
    return {k: sorted(set(v)) for k, v in out.items() if v}, unknown


def encode_filters(sel: dict[str, list[int]]) -> str:
    """The Explore address code (same rule as ``ui/src/lib/explore.ts``)."""
    ex = explore()
    out = ""
    for k, d in enumerate(ex.dims):
        v = sel.get(d["key"])
        if v:
            out += LETTER[k] + "".join(str(x) for x in v)
    if sel.get("account"):
        out += "z" + "".join(_b36(x).rjust(2, "0") for x in sel["account"])
    return out


def _b36(x: int) -> str:
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    s = ""
    while True:
        x, r = divmod(x, 36)
        s = digits[r] + s
        if x == 0:
            return s


def describe(sel: dict[str, list[int]]) -> str:
    ex = explore()
    by_key = {d["key"]: d for d in ex.dims}
    parts = []
    for k, idx in sel.items():
        if k == "account":
            parts.append("account: " + ", ".join(ex.accounts[i]["name"] for i in idx[:3]))
        else:
            parts.append(f"{by_key[k]['label'].lower()}: " + ", ".join(by_key[k]["values"][i] for i in idx))
    return "; ".join(parts) if parts else "all decided quotes"


# ---------------------------------------------------------------------------
# The tools
# ---------------------------------------------------------------------------

def query_quotes(filters: dict[str, Any] | None = None, group_by: str | None = None) -> dict:
    """Simple win rate (won / (won + lost)) for decided quotes matching ``filters``, optionally split by a dimension."""
    ex = explore()
    sel, unknown = resolve_filters(filters)
    masks = []
    for k, idx in sel.items():
        allowed = set(idx)
        masks.append((ex.cols[k], allowed))
    won = ex.cols["won"]
    rows = [i for i in range(ex.n) if all(col[i] in allowed for col, allowed in masks)]
    n = len(rows)
    w = sum(won[i] for i in rows)
    out: dict[str, Any] = {
        "selection": describe(sel),
        "quotes": n,
        "won": w,
        "win_rate_pct": pct(w / n) if n else None,
        "all_quotes_win_rate_pct": pct(findings()["meta"]["baseline_win_rate"]),
        "too_few_to_read": n < MIN_N,
        "explore_code": encode_filters(sel),
    }
    # the gap is the first thing a reader wants, and a model left alone subtracts it itself: give it, from the rounded
    # rates shown, so the answer can quote it (minus = below the average)
    if out["win_rate_pct"] is not None:
        out["points_vs_all_quotes"] = round(out["win_rate_pct"] - out["all_quotes_win_rate_pct"], 1)
    if unknown:
        out["not_understood"] = unknown
    by_key = {d["key"]: d for d in ex.dims}
    if group_by and group_by in by_key:
        d = by_key[group_by]
        col = ex.cols[group_by]
        groups = []
        for j, label in enumerate(d["values"]):
            gi = [i for i in rows if col[i] == j]
            gn = len(gi)
            gw = sum(won[i] for i in gi)
            g_rate = pct(gw / gn) if gn else None
            groups.append({"group": label, "quotes": gn, "win_rate_pct": g_rate,
                           "points_vs_selection": round(g_rate - out["win_rate_pct"], 1)
                           if g_rate is not None and out["win_rate_pct"] is not None else None,
                           "too_few_to_read": gn < MIN_N})
        out["by"] = d["label"]
        out["groups"] = groups
        if d.get("belief"):
            h = beliefs()[d["belief"]]
            out["tested_verdict"] = {"belief": d["belief"], "verdict": h["verdict"], "headline": h["headline"]}
        if d.get("note"):
            out["note"] = d["note"]
    elif group_by:
        out.setdefault("not_understood", []).append(f"group_by={group_by}")
    out["caveat"] = "Simple win rates show where to look, not why. Whether a pattern is real is decided in the belief cards."
    return out


def _side(s: dict | None) -> dict | None:
    if not s:
        return None
    out = {"group": s.get("label"), "n": s.get("n")}
    if s.get("win_rate") is not None:
        out["rate_pct"] = pct(s["win_rate"])
    return out


def get_belief(belief_id: str) -> dict:
    """Verdict, the simple view, the like-for-like view, limits and the action for one belief."""
    h = beliefs().get(str(belief_id).strip().upper())
    if h is None:
        return {"error": f"Unknown belief {belief_id!r}. Valid ids: H1 to H16."}
    raw, ctl = h.get("raw") or {}, h.get("controlled") or {}
    out = {
        "id": h["id"],
        "title": h["business_title"],
        "belief_as_sales_wrote_it": h["belief"],
        "verdict": h["verdict"],
        "simple_pivot_said": h["raw_verdict"],
        "headline": h["headline"],
        "simple_view": {"what": raw.get("title"), "a": _side(raw.get("a")), "b": _side(raw.get("b")),
                        "gap_points": raw.get("gap_pp"), "p_value": raw.get("p_value")},
        "like_for_like_view": {"what": ctl.get("title"), "a": _side(ctl.get("a")), "b": _side(ctl.get("b")),
                               "gap_points": ctl.get("gap_pp"), "p_value": ctl.get("p_value")},
        "what_the_data_cannot_say": (h.get("cannot_say") or [])[:3],
        "recommended_action": h.get("action"),  # not "action": grounding skips narrative keys
    }
    if raw.get("metric") == "share":
        out["note"] = "rate_pct here is a share of quotes, not a win rate."
    return out


def data_checks() -> dict:
    """What was wrong in the export and how it was fixed (the 'Can I trust this?' page)."""
    f = findings()
    return {
        "decided_quotes": f["meta"]["decided_quotes"],
        "win_rate_pct": pct(f["meta"]["baseline_win_rate"]),
        "outcome_definition": f["meta"]["outcome_definition"],
        "traps": [{"title": t["title"], "what": t["what"], "fix": t["fix"]} for t in f["data_traps"]],
    }


def playbook() -> dict:
    """The ranked actions (the 'What to do' page)."""
    return {"actions": [{k: a.get(k) for k in ("rank", "lever", "do", "evidence", "refs", "owner")} for a in findings()["playbook"]]}


TOP_MIN_N = 150  # a segment must have this many decided quotes to be named as a best or worst place


def top_segments(focus: str = "best", filters: dict[str, Any] | None = None, k: int = 4) -> dict:
    """Where we win most (focus="best") or least ("worst"): every single value of every dimension, plus office x product
    pairs, inside the optional ``filters``; groups under TOP_MIN_N quotes are left out. Code ranks; nothing is estimated."""
    focus = "worst" if str(focus).lower().startswith(("worst", "lose", "low", "weak")) else "best"
    k = max(1, min(int(k or 4), 6))
    ex = explore()
    sel, unknown = resolve_filters(filters)
    won = ex.cols["won"]
    rows = [i for i in range(ex.n) if all(ex.cols[key][i] in set(idx) for key, idx in sel.items())]
    if not rows:
        return {"selection": describe(sel), "quotes": 0, "segments": [], "not_understood": unknown}
    base = sum(won[i] for i in rows) / len(rows)
    by_key = {d["key"]: d for d in ex.dims}

    def tested_by(keys_vals: list[tuple[str, int]]) -> dict | None:
        for key, j in keys_vals:
            b = by_key[key].get("belief")
            if b and not (key == "product" and by_key[key]["values"][j] != "Compressors"):
                h = beliefs()[b]
                return {"belief": b, "verdict": h["verdict"]}
        return None

    cands = []
    free = [d["key"] for d in ex.dims if d["key"] not in sel]
    groups: list[list[tuple[str, int]]] = [[(key, j)] for key in free for j in range(len(by_key[key]["values"]))]
    if "office" in free and "product" in free:
        groups += [[("office", a), ("product", b)] for a in range(len(by_key["office"]["values"]))
                   for b in range(len(by_key["product"]["values"]))]
    for g in groups:
        gi = [i for i in rows if all(ex.cols[key][i] == j for key, j in g)]
        if len(gi) < TOP_MIN_N:
            continue
        gw = sum(won[i] for i in gi)
        words = {key: [by_key[key]["values"][j]] for key, j in g}
        cands.append({
            "segment": " + ".join(f"{by_key[key]['label']}: {by_key[key]['values'][j]}" for key, j in g),
            "quotes": len(gi), "won": gw, "win_rate_pct": pct(gw / len(gi)),
            "points_vs_selection": round(abs(gw / len(gi) - base) * 100, 1),
            "filters": {**{key: [by_key[key]["values"][j] for j in idx] for key, idx in sel.items() if key != "account"},
                        **words},
            "tested_by": tested_by(g),
        })
    cands.sort(key=lambda c: c["win_rate_pct"], reverse=(focus == "best"))
    out = {
        "focus": "where we win most" if focus == "best" else "where we win least",
        "selection": describe(sel), "quotes": len(rows), "win_rate_pct": pct(base),
        "segments": cands[:k],
        "note": f"Groups with at least {TOP_MIN_N} decided quotes. Simple win rates show where to look, not why; "
                "tested_by names the belief that checks this pattern like for like.",
    }
    if unknown:
        out["not_understood"] = unknown
    return out


TOOLS = {"query_quotes": query_quotes, "get_belief": get_belief, "data_checks": data_checks, "playbook": playbook,
         "top_segments": top_segments}


def catalogue() -> str:
    """One short line per belief for the system prompt (id | topic | belief | verdict); details come from get_belief."""
    return "\n".join(f"{h['id']} | {h['card']['short']} | {h['belief']} | {h['verdict']}" for h in findings()["hypotheses"])


def dimensions_text() -> str:
    return "\n".join(f"- {d['key']} ({d['label']}): " + "; ".join(d["values"]) for d in explore().dims)


# OpenAI-style tool schemas
TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "get_belief",
            "description": "Full tested result for one sales belief: verdict, simple view, like-for-like view, limits, action.",
            "parameters": {"type": "object", "properties": {"belief_id": {"type": "string", "description": "H1 to H16"}},
                           "required": ["belief_id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_quotes",
            "description": (
                "Simple win rate of decided quotes for a slice, optionally split by one dimension. Use the dimension "
                "keys and values listed in the instructions (office, product, tier, year, price, days, lines, value, "
                "prior) or account (customer name)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "filters": {"type": ["object", "null"], "description": 'e.g. {"product": ["Compressors"], "office": ["M08"]}',
                                "additionalProperties": {"type": "array", "items": {"type": "string"}}},
                    "group_by": {"type": ["string", "null"], "description": "Optional dimension key to split by."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "top_segments",
            "description": ("Where we win most (focus best) or least (focus worst): the highest or lowest win rates over "
                            "every dimension value and office x product pair, optionally inside filters."),
            "parameters": {
                "type": "object",
                "properties": {
                    "focus": {"type": "string", "enum": ["best", "worst"]},
                    "filters": {"type": ["object", "null"], "description": "Optional slice to look inside, as in query_quotes.",
                                "additionalProperties": {"type": "array", "items": {"type": "string"}}},
                },
                "required": ["focus"],
            },
        },
    },
    {
        "type": "function",
        "function": {"name": "data_checks", "description": "Data problems found in the export and how they were fixed.",
                     "parameters": {"type": "object", "properties": {}}},
    },
    {
        "type": "function",
        "function": {"name": "playbook", "description": "The ranked list of recommended actions for sales managers.",
                     "parameters": {"type": "object", "properties": {}}},
    },
]
