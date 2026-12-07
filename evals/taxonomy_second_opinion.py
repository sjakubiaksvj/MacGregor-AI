"""Second opinion on the AI part taxonomy, and whether the H5 verdict depends on it.

The committed taxonomy (mappings/part_taxonomy.json) was written by Claude. H5 ("some part categories are
uncompetitive") is the one belief that rests on it. This script:
  1. asks a different model family (gpt-oss-120b on Groq, or a local Ollama model) to classify the same 29 part families
     blind, with the same system prompt and the same Pydantic schema (structured output, validated);
  2. measures agreement on the copyability tier (raw agreement and Cohen's kappa, ordinal and nominal);
  3. re-runs the H5 analysis with the second model's tiers and reports whether the verdict changes.
Results: outputs/taxonomy_second_opinion.json and .md. The committed taxonomy is never changed.

    python -m evals.taxonomy_second_opinion               # Groq gpt-oss-120b
    QA_CHAT_PROVIDER=ollama python -m evals.taxonomy_second_opinion
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone

os.environ.setdefault("PYTHONUTF8", "1")

from src.ai_enrichment import TAXONOMY_SYSTEM, load_part_taxonomy, split_description  # noqa: E402
from src.chat.config import CONFIG  # noqa: E402
from src.chat.llm import chat  # noqa: E402
from src.paths import BUILD_DIR, OUTPUTS_DIR  # noqa: E402
from src.schemas import FamilyClassificationBatch  # noqa: E402

TIERS = ["High - Commodity/Wear", "Medium", "Low - Proprietary/Complex"]


def ask_second_model() -> tuple[FamilyClassificationBatch, str]:
    tax = load_part_taxonomy()
    families = sorted({e.base_family for e in tax.entries if not e.is_charge})
    schema = FamilyClassificationBatch.model_json_schema()
    user = (
        "Classify each of these spare-part families. Return exactly one entry per family, using the family string "
        "verbatim as base_family. Reply with JSON only, matching this JSON schema:\n"
        + json.dumps(schema) + "\n\nFamilies:\n" + "\n".join(f"- {f}" for f in families)
    )
    last_err = None
    for _ in range(3):
        c = chat([{"role": "system", "content": TAXONOMY_SYSTEM}, {"role": "user", "content": user}], max_tokens=6000,
                 name="taxonomy-second-opinion")
        text = c.message.content or ""
        m = re.search(r"\{.*\}", text, re.S)
        try:
            batch = FamilyClassificationBatch.model_validate_json(m.group(0) if m else text)
        except Exception as exc:  # noqa: BLE001 - invalid output: ask again
            last_err = exc
            continue
        got = {f.base_family for f in batch.families}
        if set(families) <= got:
            return batch, c.model
        last_err = RuntimeError(f"missing families: {sorted(set(families) - got)}")
    raise RuntimeError(f"no valid classification after 3 tries: {last_err}")


def kappa(a: list[str], b: list[str], weighted: bool) -> float:
    """Cohen's kappa; linear weights over the three ordered tiers when ``weighted``. Any other label (e.g. a part
    called a charge) is its own category at maximum distance."""
    cats = TIERS + sorted(set(a + b) - set(TIERS))
    k = len(cats)
    idx = {t: i for i, t in enumerate(cats)}
    n = len(a)

    def dist(i: int, j: int) -> float:
        if not weighted or i >= len(TIERS) or j >= len(TIERS):
            return float(i != j)
        return abs(i - j) / (len(TIERS) - 1)

    w = [[dist(i, j) for j in range(k)] for i in range(k)]
    obs = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[idx[x]][idx[y]] += 1 / n
    pa = [sum(obs[i]) for i in range(k)]
    pb = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    do = sum(w[i][j] * obs[i][j] for i in range(k) for j in range(k))
    de = sum(w[i][j] * pa[i] * pb[j] for i in range(k) for j in range(k))
    return round(1 - do / de, 3) if de else 1.0


def h5_with(tier_by_family: dict[str, str]) -> dict:
    from src.clean_data import build_cached
    from src.evaluate_hypotheses import evaluate

    data = build_cached()
    pl = data.part_lines.copy()
    pl["copyability_tier"] = pl["base_family"].map(tier_by_family).fillna(pl["copyability_tier"])
    if set(pl.loc[~pl["is_charge"], "copyability_tier"].unique()) < set(TIERS):
        return {"verdict": "not computable", "controlled": {}, "note": "the taxonomy does not use all three tiers"}
    h5 = next(h for h in evaluate(replace(data, part_lines=pl))["hypotheses"] if h["id"] == "H5")
    c = h5["controlled"]
    return {"verdict": h5["verdict"], "controlled": {k: c.get(k) for k in ("title", "a", "b", "gap_pp", "p_value")}}


def main() -> None:
    tax = load_part_taxonomy()
    claude = {e.base_family: e.copyability_tier for e in tax.entries if not e.is_charge}
    raw_path = BUILD_DIR / "taxonomy_second_opinion_raw.json"
    if raw_path.is_file() and os.environ.get("QA_TAXONOMY_FRESH") != "1":  # reuse the last answer: no second bill
        cached = json.loads(raw_path.read_text(encoding="utf-8"))
        batch, model = FamilyClassificationBatch.model_validate(cached["batch"]), cached["model"]
    else:
        batch, model = ask_second_model()
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(json.dumps({"model": model, "batch": batch.model_dump()}, ensure_ascii=False, indent=1), encoding="utf-8")
    other = {f.base_family: f.copyability_tier for f in batch.families if f.base_family in claude}
    # a part family the second model called a "charge" has no copyability tier: H5 keeps the committed tier for it
    other_for_h5 = {f: (t if t in TIERS else claude[f]) for f, t in other.items()}
    fams = sorted(claude)
    a, b = [claude[f] for f in fams], [other[f] for f in fams]
    agree = sum(x == y for x, y in zip(a, b))
    disagreements = [{"family": f, "claude": claude[f], "second_model": other[f],
                      "second_model_rationale": next(x.rationale for x in batch.families if x.base_family == f)}
                     for f in fams if claude[f] != other[f]]
    h5_committed = h5_with(claude)
    h5_second = h5_with(other_for_h5)
    out = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "first_model": tax.generated_by.split(",")[0],
        "second_model": model,
        "families": len(fams),
        "agreement": round(agree / len(fams), 3),
        "cohen_kappa": kappa(a, b, weighted=False),
        "cohen_kappa_linear_weighted": kappa(a, b, weighted=True),
        "tier_counts": {"claude": dict(Counter(a)), "second_model": dict(Counter(b))},
        "disagreements": disagreements,
        "h5_committed_taxonomy": h5_committed,
        "h5_second_model_taxonomy": h5_second,
        "h5_verdict_changes": h5_committed["verdict"] != h5_second["verdict"],
    }
    with open(OUTPUTS_DIR / "taxonomy_second_opinion.json", "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")

    def side(s):
        return f"{s['label']}: {s['win_rate'] * 100:.1f}% of {s['n']:,} lines" if s and s.get("win_rate") is not None else "n/a"

    md = [
        "# Second opinion on the AI part taxonomy", "",
        f"Run {out['generated_at']}. The committed taxonomy ({out['first_model']}) vs a blind re-classification by "
        f"`{model}` with the same prompt and schema.", "",
        "| Measure | Result |", "|---|---|",
        f"| Part families | {len(fams)} |",
        f"| Same copyability tier | {agree}/{len(fams)} ({out['agreement'] * 100:.0f}%) |",
        f"| Cohen's kappa (nominal / linear-weighted) | {out['cohen_kappa']} / {out['cohen_kappa_linear_weighted']} |",
        f"| H5 verdict, committed taxonomy | {h5_committed['verdict']} |",
        f"| H5 verdict, second model's taxonomy | {h5_second['verdict']} |",
        f"| H5 like-for-like view, second model | {side(h5_second['controlled']['a'])} vs {side(h5_second['controlled']['b'])} "
        f"(p = {h5_second['controlled']['p_value']}) |",
        "", "## Families the models disagree on", "", "| Family | Claude | Second model | Second model's reason |", "|---|---|---|---|",
        *[f"| {d['family']} | {d['claude']} | {d['second_model']} | {d['second_model_rationale']} |" for d in disagreements],
    ]
    (OUTPUTS_DIR / "TAXONOMY_SECOND_OPINION.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:12]))
    print(f"\nprovider: {CONFIG.provider_mode}; written outputs/taxonomy_second_opinion.json and .md")


if __name__ == "__main__":
    main()
