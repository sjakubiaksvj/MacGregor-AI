"""Statistical engine: tests the 16 sales beliefs and writes outputs/findings.json.

Every belief follows the hypothesis protocol (.claude/skills/hypothesis-protocol):
explicit grain, a *Naive Sales View* (the one-variable pivot a sales manager
would build) next to a *Controlled Reality* (the same driver with the obvious
confounders held fixed), n per bucket, effect size, p-value and a
"what the data cannot say" note.

Outcome = decided quote win rate: Won / (Won + Closed Lost). Abandoned and
open quotes are never in the denominator (they are analysed under H16).
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from .ai_enrichment import facts_hash, load_narrative_cache, read_json, write_json
from .clean_data import MIGRATION_DATE, CleanData, build
from .grounding import GroundingIndex
from .paths import OUTPUTS_DIR, ensure_dirs, hypotheses_csv
from .stats_utils import (
    account_residuals,
    adjusted_compare,
    adjusted_rate,
    bucket_table,
    chi2_test,
    fit_logit,
    lr_test,
    p_label,
    pval,
    r2,
    r4,
    spearman,
    two_prop,
)

os.environ.setdefault("PYTHONUTF8", "1")

PILLARS = [
    {"id": "pricing", "title": "Pricing & Discounts", "blurb": "What we charge, relative to the same part and to list."},
    {"id": "speed", "title": "Speed, Stock & Delivery", "blurb": "How fast we answer and whether we can ship."},
    {"id": "product", "title": "Product & Portfolio", "blurb": "Which product lines and part types we quote."},
    {"id": "scope", "title": "Quote Scope & Compounding Risk", "blurb": "How big and how complex the quote is."},
    {"id": "accounts", "title": "Accounts, Teams & Pipeline", "blurb": "Who we quote, who quotes, and what 'lost' really means."},
]

META = {
    "H1": ("pricing", "Unit Price Premium (Same-Part Baseline)"),
    "H2": ("pricing", "List-Price Discount Depth"),
    "H3": ("speed", "Quote Turnaround Speed"),
    "H14": ("speed", "Stock Availability (Stocked vs Bought-In)"),
    "H15": ("speed", "Delivery Lead Time"),
    "H5": ("product", "Aftermarket Copyability of Spare Parts"),
    "H7": ("product", "Shipboard Portfolio Coverage"),
    "H11": ("product", "Compressor Product-Line Gap"),
    "H13": ("product", "Service Package Structure"),
    "H6": ("scope", "Line-Item Complexity"),
    "H8": ("scope", "Total Quote Value (EUR Size Illusion)"),
    "H12": ("scope", "Compounding Risk Factors"),
    "H4": ("accounts", "Accounts That Rarely Order From Us"),
    "H9": ("accounts", "Account Tier & Repeat Relationship"),
    "H10": ("accounts", "Salesperson & Team Performance"),
    "H16": ("accounts", "Abandoned Projects in the 'Lost' Pile"),
}

CONFIRMED = "Confirmed"
PARTLY = "Partly confirmed"
WRONG_CAUSE = "Real gap, wrong cause"
NOT_SUPPORTED = "Not supported"
CANNOT = "Cannot test"
VERDICT_TONE = {
    CONFIRMED: "driver",
    PARTLY: "partial",
    WRONG_CAUSE: "myth",
    NOT_SUPPORTED: "myth",
    CANNOT: "cannot",
}
ALPHA = 0.05  # one significance level for every belief


def judge(raw_p: float | None, raw_in_belief_direction: bool, ctl_p: float | None, ctl_in_belief_direction: bool) -> str:
    """The single verdict rule used by every testable belief.

    Confirmed: the like-for-like effect points the way sales expect and p < ALPHA.
    Real gap, wrong cause: the simple pivot shows the gap (p < ALPHA) but it does not
    survive the fairer comparison (not significant, or the other way round).
    Not supported: not even the pivot shows it.
    """
    if ctl_in_belief_direction and ctl_p is not None and ctl_p < ALPHA:
        return CONFIRMED
    if raw_in_belief_direction and raw_p is not None and raw_p < ALPHA:
        return WRONG_CAUSE
    return NOT_SUPPORTED

COMP = "GSD Compressors"
PKG_ORDER = ["GSD Spare Parts", "GSD Spare Parts Express", "GSD Service Package", "GSD Compressors"]
TIER_ORDER = ["A", "B", "C", "D", "Unclassified"]
TIER_NAMES = {
    "A": "A · Priority",
    "B": "B · Grow",
    "C": "C · Recurring",
    "D": "D · Account",
    "Unclassified": "Unclassified",
}


# ---------------------------------------------------------------------------
# formatting helpers for template narratives (grounded by construction)
# ---------------------------------------------------------------------------

def pct(x: float | None, d: int = 1) -> str:
    return "n/a" if x is None else f"{x * 100:.{d}f}%"


def ppt(x: float | None, d: int = 1) -> str:
    return "n/a" if x is None else f"{abs(x):.{d}f} points"


def num(x) -> str:
    return f"{int(x):,}"


def side(label: str, rows: pd.Series | pd.DataFrame, outcome: str) -> dict:
    s = rows[outcome] if isinstance(rows, pd.DataFrame) else rows
    return {"label": label, "n": int(s.size), "wins": int(s.sum()), "win_rate": r4(s.mean()) if s.size else None}


def compare(a: dict, b: dict) -> dict:
    out = {"a": a, "b": b}
    if a["n"] and b["n"]:
        out.update(two_prop(a["wins"], a["n"], b["wins"], b["n"]))
    return out


def seg_contrast(df: pd.DataFrame, seg: str, mask_a: pd.Series, mask_b: pd.Series, outcome: str, min_n: int = 30) -> list[dict]:
    """Per-segment win rate for group A vs group B (used for plant / package breakdowns)."""
    rows = []
    for key, g in df.groupby(seg, observed=True):
        a = g.loc[mask_a.reindex(g.index, fill_value=False), outcome]
        b = g.loc[mask_b.reindex(g.index, fill_value=False), outcome]
        row = {
            "segment": str(key),
            "a_n": int(a.size), "a_win_rate": r4(a.mean()) if a.size else None,
            "b_n": int(b.size), "b_win_rate": r4(b.mean()) if b.size else None,
        }
        row["gap_pp"] = r2((a.mean() - b.mean()) * 100) if a.size >= min_n and b.size >= min_n else None
        row["small_sample"] = bool(a.size < min_n or b.size < min_n)
        rows.append(row)
    return rows


def seg_rate(df: pd.DataFrame, seg: str, outcome: str) -> list[dict]:
    g = df.groupby(seg, observed=True)[outcome].agg(["size", "mean"])
    return [{"segment": str(k), "n": int(r["size"]), "win_rate": r4(r["mean"])} for k, r in g.iterrows()]


def breakdowns(df: pd.DataFrame, mask_a: pd.Series, mask_b: pd.Series, outcome: str, a_label: str, b_label: str) -> dict:
    return {
        "a_label": a_label,
        "b_label": b_label,
        "service_package": seg_contrast(df, "service_package", mask_a, mask_b, outcome),
        "plant": seg_contrast(df, "plant", mask_a, mask_b, outcome),
    }


# ---------------------------------------------------------------------------
# context & models
# ---------------------------------------------------------------------------

class Ctx:
    def __init__(self, data: CleanData) -> None:
        self.data = data
        q = data.quotes.copy()
        q["won"] = q["quote_won"].astype(int)
        q["prem10"] = (q["mean_rel_price"] - 1) * 10
        q["log2_lines"] = np.log2(q["n_part_lines"].clip(lower=1))
        q["log2_value"] = np.log2(q["total_value_eur"].clip(lower=1))
        q["eq3"] = (q["n_eq_types"] == 3).astype(int)
        q["compressor"] = (q["service_package"] == COMP).astype(int)
        q["log1p_prior_wins"] = np.log1p(q["prior_wins"])
        self.q = q
        self.dq = q[q["decided"]].copy()
        self.dq_t = self.dq[self.dq["turnaround_days"].notna()].copy()

        p = data.part_lines.copy()
        p["won"] = p["line_won"].astype(int)
        p["prem10"] = (p["rel_price"] - 1) * 10
        p["gap10"] = p["list_price_gap"] * 10
        self.p = p
        self.dp = p[p["decided"]].copy()
        self.baseline = r4(self.dq["won"].mean())
        self.line_baseline = r4(self.dp["won"].mean())


CONTROLS_NO_PLANT = "C(service_package, Treatment('GSD Spare Parts')) + C(account_tier, Treatment('C'))"
CONTROLS = f"{CONTROLS_NO_PLANT} + C(plant)"
KAM_REF = "KAM 1"


def fit_models(c: Ctx) -> dict:
    m = {}
    m["main"] = fit_logit(f"won ~ prem10 + log2_lines + log2_value + {CONTROLS}", c.dq)
    m["main_no_value"] = fit_logit(f"won ~ prem10 + log2_lines + {CONTROLS}", c.dq)
    m["value_only"] = fit_logit("won ~ log2_value", c.dq)
    m["lines_only"] = fit_logit("won ~ log2_lines", c.dq)
    # sales groups are nested in plants (M01-A belongs to M01), so sales_group replaces plant;
    # the plant-only model is then nested in this one and the LR test is valid.
    m["main_sg"] = fit_logit(f"won ~ prem10 + log2_lines + log2_value + {CONTROLS_NO_PLANT} + C(sales_group)", c.dq)
    # "No KAM" is exactly the Unclassified tier, so a full KAM factor duplicates that tier dummy (singular
    # design; some BLAS builds refuse it, others fit it and overstate the LR dof by one). Unclassified rows
    # take the reference KAM instead: same column space, same likelihood, full rank, correct dof.
    kam = c.dq["key_account_manager"].where(c.dq["account_tier"] != "Unclassified", KAM_REF)
    m["main_kam"] = fit_logit(
        f"won ~ prem10 + log2_lines + log2_value + {CONTROLS} + C(kam, Treatment('{KAM_REF}'))", c.dq.assign(kam=kam)
    )
    m["main_prior"] = fit_logit(f"won ~ prem10 + log2_lines + log2_value + {CONTROLS} + log1p_prior_wins", c.dq)
    m["main_eq"] = fit_logit(f"won ~ prem10 + log2_lines + log2_value + {CONTROLS} + eq3", c.dq)
    m["eq_only"] = fit_logit("won ~ eq3", c.dq)
    m["time"] = fit_logit(f"won ~ turnaround_days + prem10 + log2_lines + log2_value + {CONTROLS}", c.dq_t)
    # line-level models with quote-clustered standard errors
    m["line_price"] = fit_logit(
        "won ~ prem10 + C(service_package, Treatment('GSD Spare Parts')) + C(account_tier, Treatment('C')) + C(plant)",
        c.dp, cluster="quotation_number",
    )
    lp = c.dp[c.dp["list_price_gap"].notna()].copy()
    m["line_list_only"] = fit_logit("won ~ gap10", lp, cluster="quotation_number")
    m["line_list_both"] = fit_logit("won ~ gap10 + prem10 + C(service_package, Treatment('GSD Spare Parts'))", lp, cluster="quotation_number")
    m["line_copy"] = fit_logit(
        "won ~ C(copyability_tier, Treatment('Medium')) + prem10 + C(service_package, Treatment('GSD Spare Parts'))",
        c.dp, cluster="quotation_number",
    )
    nc = c.dp[c.dp["service_package"] != COMP]
    m["line_copy_nc"] = fit_logit(
        "won ~ C(copyability_tier, Treatment('Medium')) + prem10 + C(service_package, Treatment('GSD Spare Parts'))",
        nc, cluster="quotation_number",
    )
    m["line_stock"] = fit_logit(
        "won ~ C(stock_status, Treatment('In stock (qty > 0)')) + prem10 + C(service_package, Treatment('GSD Spare Parts')) + C(plant)",
        c.dp, cluster="quotation_number",
    )
    return m


def model_table(res, label: str) -> dict:
    return {"label": label, "formula": res.formula, "n": res.n, "pseudo_r2": r4(res.pseudo_r2), "terms": res.table()}


PRETTY_TERMS = {
    "prem10": "Same-part price premium (+10 pts vs part median)",
    "log2_lines": "Part lines on quote (per doubling)",
    "log2_value": "Total quote value EUR (per doubling)",
    "turnaround_days": "Request-to-quote turnaround (per extra day)",
    "log1p_prior_wins": "Prior wins with the customer (log scale)",
    "eq3": "Ship carries 3 MacGregor equipment types (vs 2)",
}


def pretty(term: str) -> str:
    if term in PRETTY_TERMS:
        return PRETTY_TERMS[term]
    import re

    m = re.match(r"C\((\w+).*\)\[T\.(.+)\]", term)
    if m:
        var, lvl = m.groups()
        names = {"service_package": "Product line", "account_tier": "Account tier", "plant": "Sales office", "sales_group": "Sales group"}
        return f"{names.get(var, var)}: {lvl}"
    return term


# ---------------------------------------------------------------------------
# the 16 beliefs
# ---------------------------------------------------------------------------

def base_record(hid: str, hyp: dict) -> dict:
    pillar, title = META[hid]
    return {
        "id": hid,
        "ref": f"Ref · {hid}",
        "pillar": pillar,
        "business_title": title,
        "belief": hyp["hypothesis"],
        "why_sales_believe": hyp["why_sales_believe_it"],
    }


def finish(rec: dict, verdict: str, raw_verdict: str) -> dict:
    rec["verdict"] = verdict
    rec["tone"] = VERDICT_TONE[verdict]
    rec["raw_verdict"] = raw_verdict
    rec["flips"] = raw_verdict == "Looks true" and verdict in (WRONG_CAUSE, NOT_SUPPORTED)
    return rec


def lower(a: dict, b: dict) -> bool:
    """True when side a has the lower win rate (the direction most beliefs predict)."""
    return a["win_rate"] is not None and b["win_rate"] is not None and a["win_rate"] < b["win_rate"]


def quintile_labels(edges: np.ndarray, fmt) -> list[str]:
    return [f"Q{i + 1} · {fmt(edges[i])} to {fmt(edges[i + 1])}" for i in range(len(edges) - 1)]


def h1(c: Ctx, m: dict, rec: dict) -> dict:
    dp = c.dp.copy()
    dp["raw_q"], raw_edges = pd.qcut(dp["net_price_eur"], 5, labels=False, retbins=True)
    dp["rel_q"], rel_edges = pd.qcut(dp["rel_price"], 5, labels=False, retbins=True)
    raw_labels = quintile_labels(raw_edges, lambda v: f"€{v:,.0f}")
    rel_labels = quintile_labels(rel_edges, lambda v: f"{(v - 1) * 100:+.0f}%")
    dp["raw_bucket"] = dp["raw_q"].map(dict(enumerate(raw_labels)))
    dp["rel_bucket"] = dp["rel_q"].map(dict(enumerate(rel_labels)))
    raw_bars = bucket_table(dp, "raw_bucket", "won", raw_labels)
    rel_bars = bucket_table(dp, "rel_bucket", "won", rel_labels)
    raw_cmp = compare(side("Most expensive fifth (EUR)", dp[dp.raw_q == 4], "won"), side("Cheapest fifth (EUR)", dp[dp.raw_q == 0], "won"))
    rel_cmp = compare(side("Priced highest vs same part", dp[dp.rel_q == 4], "won"), side("Priced lowest vs same part", dp[dp.rel_q == 0], "won"))
    t_q = m["main"].term("prem10")
    t_l = m["line_price"].term("prem10")
    # plain-language effect: every quote at the usual price vs every quote 10% above it
    at_usual = r4(adjusted_rate(m["main"], c.dq, {"prem10": 0.0}))
    at_10_above = r4(adjusted_rate(m["main"], c.dq, {"prem10": 1.0}))
    rec.update({
        "claim": "Part lines priced above what we normally charge for the same part are won less often.",
        "grain": "clean_part_lines (decided quotes)",
        "grain_reason": "Price is a property of a line. Comparing raw EUR mixes cheap O-rings with pumps, so each line is compared with the median price of the same material_number.",
        "population": f"{num(len(dp))} part lines on decided quotes; line outcome = line has a sales order.",
        "raw": {"title": "Raw EUR unit price (the pivot sales would build)", **raw_cmp},
        "controlled": {"title": "Price compared with what we usually charge for the same part", **rel_cmp,
                        "method": "Relative price = net_price_eur / median net_price_eur of the same material_number. Quote-level logistic regression controls for line count, quote value, product line, account tier and sales office."},
        "chart": {
            "raw": {"title": "Line win rate by raw EUR unit price (five equal groups)", "bars": raw_bars},
            "controlled": {"title": "Line win rate by price vs the part's usual price (five equal groups)", "bars": rel_bars},
        },
        "stats": {
            "raw_test": chi2_test(dp, "raw_bucket", "won"),
            "controlled_test": chi2_test(dp, "rel_bucket", "won"),
            "spearman_rel_price": spearman(dp["rel_price"], dp["won"]),
            "logit_quote_prem10": t_q,
            "logit_line_prem10": t_l,
            "rel_price_q1_upper": r4(rel_edges[1]),
            "rel_price_q5_lower": r4(rel_edges[4]),
            "unclassified_mean_rel_price": r4(c.dp.loc[c.dp.account_tier == "Unclassified", "rel_price"].mean()),
            "classified_mean_rel_price": r4(c.dp.loc[c.dp.account_tier != "Unclassified", "rel_price"].mean()),
            "like_for_like_quote_at_usual_price": at_usual,
            "like_for_like_quote_10pct_above": at_10_above,
            "premium_threshold_pct": 10,
        },
        "breakdowns": breakdowns(dp, dp.rel_q == 0, dp.rel_q == 4, "won", "Lowest-priced fifth", "Highest-priced fifth"),
        "cannot_say": [
            "We never see the competitor's price, so this shows our price relative to ourselves, not to the market.",
            "A salesperson may price high where they already expect to lose (an urgent or one-off buyer), so part of this gap may run the other way: it does not prove a price cut alone would win the order.",
            "Unclassified accounts are quoted higher relative prices than classified ones, so some of the price effect overlaps with account type (the regression separates them).",
        ],
        "action": "Before a quote goes out, flag any line priced 10% or more above that part's usual price and ask for a reason.",
    })
    rec["headline"] = (f"Lines priced above that part's usual price are ordered far less often: {pct(rel_cmp['a']['win_rate'])} vs "
                       f"{pct(rel_cmp['b']['win_rate'])} (all part lines: {pct(c.line_baseline)}).")
    rec["narrative"] = (
        f"Sales say we lose on price. Raw euro prices hide it: the most expensive fifth of lines is ordered {pct(raw_cmp['a']['win_rate'])} of the time "
        f"against {pct(raw_cmp['b']['win_rate'])} for the cheapest. Compare each line with what we usually charge for the same part and the gap "
        f"is {ppt(rel_cmp['gap_pp'])}: {pct(rel_cmp['b']['win_rate'])} for the lowest-priced fifth versus {pct(rel_cmp['a']['win_rate'])} for the highest. "
        f"Like for like (same line count, value, product line, account and office), a quote at the usual price wins {pct(at_usual)} and one 10% above it {pct(at_10_above)}."
    )
    verdict = judge(raw_cmp["p_value"], lower(raw_cmp["a"], raw_cmp["b"]), t_q["p_value"], t_q["odds_ratio"] < 1)
    return finish(rec, verdict, "Looks weak")


def h2(c: Ctx, m: dict, rec: dict) -> dict:
    lp = c.dp[c.dp["list_price_gap"].notna()].copy()
    bins = [-np.inf, -0.10, 0.0, 0.10, np.inf]
    labels = ["10%+ below list", "0–10% below list", "0–10% above list", "10%+ above list"]
    lp["band"] = pd.cut(lp["list_price_gap"], bins, labels=labels, right=True).astype(str)
    bars = bucket_table(lp, "band", "won", labels)
    raw_cmp = compare(side("10%+ above list", lp[lp.band == labels[3]], "won"), side("10%+ below list", lp[lp.band == labels[0]], "won"))
    both = m["line_list_both"]
    t_only = m["line_list_only"].term("gap10")
    t_gap = both.term("gap10")
    t_prem = both.term("prem10")
    corr = spearman(lp["list_price_gap"], lp["rel_price"])
    # controlled view: same bands outside the Compressor product line (the main product confounder)
    mid = lp[lp.service_package != COMP]
    ctl_cmp = compare(side("10%+ above list (outside Compressors)", mid[mid.band == labels[3]], "won"),
                      side("10%+ below list (outside Compressors)", mid[mid.band == labels[0]], "won"))
    all_lines = c.data.lines
    coverage_all = r4(all_lines["global_base_price_eur"].notna().mean())
    coverage_parts = r4(c.p["global_base_price_eur"].notna().mean())
    materials_with_list = r4(c.p.groupby("material_number")["global_base_price_eur"].apply(lambda s: s.notna().any()).mean())
    rec.update({
        "claim": "Lines sold at a deeper discount to the global list price are won more often.",
        "grain": "clean_part_lines with a global base price (decided quotes)",
        "grain_reason": "Discount is defined per line against that part's list price, and only exists where a list price exists.",
        "population": f"{num(len(lp))} decided part lines with a list price ({pct(coverage_parts)} of part lines; {pct(coverage_all)} of all lines).",
        "raw": {"title": "Discount vs global list price", **raw_cmp},
        "controlled": {"title": "Same comparison outside Compressors, plus a model with both price measures", **ctl_cmp,
                        "method": "Bands re-tested outside GSD Compressors. A line-level logit (quote-clustered errors) holds discount-to-list and same-part premium together to see which one carries the signal."},
        "chart": {
            "raw": {"title": "Line win rate by discount vs global list price", "bars": bars},
            "controlled": {"title": "Same bands, Compressor lines removed", "bars": bucket_table(mid, "band", "won", labels)},
        },
        "stats": {
            "raw_test": chi2_test(lp, "band", "won"),
            "list_price_coverage_all_lines": coverage_all,
            "list_price_coverage_part_lines": coverage_parts,
            "materials_with_list_price": materials_with_list,
            "spearman_list_gap_vs_rel_price": corr,
            "logit_gap10_alone": t_only,
            "logit_gap10_with_prem10": t_gap,
            "logit_prem10_with_gap10": t_prem,
            "n_lines_outside_compressors": int(len(mid)),
        },
        "breakdowns": breakdowns(lp, lp.band == labels[0], lp.band == labels[3], "won", "10%+ below list", "10%+ above list"),
        "cannot_say": [
            f"Only {pct(coverage_all)} of lines carry a list price, and those parts may not be typical.",
            "Competitor discounts are not in the data, so 'our discount is too low compared with theirs' cannot be tested directly.",
            "Discount to list and premium to the same-part median move together almost perfectly, so the data cannot say which one customers react to.",
        ],
        "action": "Where a part has a list price, check the discount to list; where it has none, use the part's usual price. It is the same check as H1.",
    })
    verdict = judge(raw_cmp["p_value"], lower(raw_cmp["a"], raw_cmp["b"]), ctl_cmp["p_value"], lower(ctl_cmp["a"], ctl_cmp["b"]))
    rec["headline"] = f"Deeper discounts win more ({pct(raw_cmp['b']['win_rate'])} vs {pct(raw_cmp['a']['win_rate'])}), but it is the same price lever as H1."
    rec["narrative"] = (
        f"Lines sold 10%+ below list are ordered {pct(raw_cmp['b']['win_rate'])} of the time; lines 10%+ above list {pct(raw_cmp['a']['win_rate'])}, "
        f"and the gap holds outside Compressors ({pct(ctl_cmp['b']['win_rate'])} vs {pct(ctl_cmp['a']['win_rate'])}). "
        f"Only {pct(coverage_all)} of lines have a list price at all. Where it exists, discount to list and price against the part's usual price move together "
        f"almost perfectly, so the data cannot say which one customers react to. Treat them as one price lever."
    )
    return finish(rec, verdict, "Looks true")


def h3(c: Ctx, m: dict, rec: dict) -> dict:
    d = c.dq_t.copy()
    bins = [-1, 3, 6, 10, 30]
    labels = ["0–3 days", "4–6 days", "7–10 days", "11–30 days"]
    d["bucket"] = pd.cut(d["turnaround_days"], bins, labels=labels).astype(str)
    bars = bucket_table(d, "bucket", "won", labels)
    raw_cmp = compare(side("11–30 days", d[d.bucket == labels[3]], "won"), side("0–3 days", d[d.bucket == labels[0]], "won"))
    t = m["time"].term("turnaround_days")
    by_pkg = []
    for pkg, g in d.groupby("service_package"):
        by_pkg.append({"label": pkg, "fast": r4(g.loc[g.turnaround_days <= 3, "won"].mean()), "slow": r4(g.loc[g.turnaround_days > 6, "won"].mean()),
                       "n_fast": int((g.turnaround_days <= 3).sum()), "n_slow": int((g.turnaround_days > 6).sum())})
    fast_med = float(d.loc[d.bucket == labels[0], "turnaround_days"].median())
    slow_med = float(d.loc[d.bucket == labels[3], "turnaround_days"].median())
    n_slow_bucket = int((d.bucket == labels[3]).sum())
    n_fast_bucket = int((d.bucket == labels[0]).sum())
    ctl_cmp = adjusted_compare(m["time"], c.dq_t, f"Like for like: every quote answered in {slow_med:.0f} days", {"turnaround_days": slow_med},
                               f"Like for like: every quote answered in {fast_med:.0f} days", {"turnaround_days": fast_med}, t["p_value"],
                               a_n=n_slow_bucket, b_n=n_fast_bucket)
    points_per_day = r2((ctl_cmp["b"]["win_rate"] - ctl_cmp["a"]["win_rate"]) * 100 / (slow_med - fast_med))
    all_dec = c.dq
    mig_dec = int(all_dec["is_migration_batch"].sum())
    mig_all = int(c.q["is_migration_batch"].sum())
    timed_share = r4(len(d) / len(all_dec))
    rec.update({
        "claim": "Quotes that take longer from customer request to quote creation are won less often.",
        "grain": "clean_quotes (decided, with a logged request date, migration batch excluded)",
        "grain_reason": "Turnaround is a property of the whole quote: request date and creation date are the same on every line.",
        "population": f"{num(len(d))} of {num(len(all_dec))} decided quotes have a logged request date and can be timed; the {MIGRATION_DATE.date()} SAP migration batch ({num(mig_all)} quotes, {num(mig_dec)} of them decided) is left out.",
        "raw": {"title": "Request-to-quote turnaround", **raw_cmp},
        "controlled": {"title": "Like-for-like estimate: typical slow vs typical fast answer", **ctl_cmp,
                        "method": "Quote-level logistic regression on turnaround days with relative price, line count, value, product line, account tier and sales office. Adjusted rates = average predicted win probability if every quote had the given turnaround (median of the 0–3 and 11–30 day buckets)."},
        "chart": {
            "raw": {"title": "Quote win rate by request-to-quote turnaround", "bars": bars},
            "controlled": {"title": "Fast (0–3 days) vs late (7+ days, past the escalation point) by product line",
                            "bars": [{"label": f"{r['label']} · fast", "n": r["n_fast"], "win_rate": r["fast"]} for r in by_pkg]
                            + [{"label": f"{r['label']} · slow", "n": r["n_slow"], "win_rate": r["slow"]} for r in by_pkg]},
        },
        "stats": {
            "raw_test": chi2_test(d, "bucket", "won"),
            "spearman_turnaround": spearman(d["turnaround_days"], d["won"]),
            "logit_turnaround_per_day": t,
            "request_date_coverage_lines": c.data.hygiene["dates"]["request_date_coverage_lines"],
            "request_date_coverage_decided_quotes": r4(c.dq["has_request_date"].mean()),
            "max_turnaround_excl_migration": c.data.hygiene["dates"]["max_turnaround_days_excl_migration"],
            "max_turnaround_incl_migration": c.data.hygiene["dates"]["max_turnaround_days_all"],
            "fast_bucket_median_days": fast_med,
            "slow_bucket_median_days": slow_med,
            "points_per_extra_day": points_per_day,
            "timed_quotes": int(len(d)),
            "timed_share_of_decided": timed_share,
            "migration_quotes": mig_all,
            "migration_decided_quotes": mig_dec,
            "target_days": 3,
            "escalate_after_days": 6,
            "by_product_line": by_pkg,
        },
        "breakdowns": breakdowns(d, d.turnaround_days <= 3, d.turnaround_days > 6, "won", "0–3 days", "7+ days"),
        "cannot_say": [
            f"Only {num(len(d))} of {num(len(all_dec))} decided quotes ({pct(timed_share)}) have a logged request date; quotes without it may behave differently.",
            "Hard requests (unusual parts, sourcing needed) take longer and may be harder to win anyway; the data cannot separate that from slowness itself.",
            "We do not know when the competitor answered, so 'whoever answers first wins' cannot be checked directly.",
            f"The {MIGRATION_DATE.date()} migration batch ({num(mig_all)} quotes, {num(mig_dec)} of them decided) has fake dates, with turnarounds up to {c.data.hygiene['dates']['max_turnaround_days_all']} days; it is left out.",
        ],
        "action": "Target: every quote out within 3 days of the request. Each morning, list open requests older than 3 days; anything older than 6 days goes to the office manager.",
    })
    rec["headline"] = f"Speed wins: answered in 0–3 days, {pct(raw_cmp['b']['win_rate'])} won; after 11–30 days, {pct(raw_cmp['a']['win_rate'])}."
    rec["narrative"] = (
        f"Quotes created within 0–3 days of the customer's request win {pct(raw_cmp['b']['win_rate'])}; those taking 11–30 days win {pct(raw_cmp['a']['win_rate'])}. "
        f"It holds in every product line and like for like: with price, size, product line and account the same, a {fast_med:.0f}-day answer "
        f"wins {pct(ctl_cmp['b']['win_rate'])} and a {slow_med:.0f}-day answer {pct(ctl_cmp['a']['win_rate'])}, about {points_per_day:.1f} points per extra day. "
        f"Only {num(len(d))} of {num(len(all_dec))} decided quotes have a request date, and the {MIGRATION_DATE.date()} migration batch is left out because its dates are not real."
    )
    verdict = judge(raw_cmp["p_value"], lower(raw_cmp["a"], raw_cmp["b"]), t["p_value"], t["odds_ratio"] < 1)
    return finish(rec, verdict, "Looks true")


def h4(c: Ctx, m: dict, rec: dict) -> dict:
    dq = c.dq.copy()
    exp = m["main"].result.predict(dq)
    res = account_residuals(dq, exp, "sap_customer_id", "won", min_n=20)
    names = dict(zip(c.q.sap_customer_id, c.q.customer_master_name))
    bins = [0, 0.2, 0.3, 0.4, 0.5, 0.6, 1.01]
    labels = ["under 20%", "20–30%", "30–40%", "40–50%", "50–60%", "60%+"]
    res["band"] = pd.cut(res["win_rate"], bins, labels=labels, right=False).astype(str)
    hist = [{"label": lb, "n": int((res.band == lb).sum()), "value": int((res.band == lb).sum())} for lb in labels]
    worst = res.iloc[0]
    worst_id = res.index[0]
    best_id = res["win_rate"].idxmax()
    sig_low = res[res["z"] < -2.58]
    sig_high = res[res["z"] > 2.58]
    from scipy import stats as st

    chi2 = float((res["z"] ** 2).sum())
    p_over = 1 - st.chi2.cdf(chi2, len(res))
    low_rows = dq[dq.sap_customer_id.isin(sig_low.index)]
    parents = dict(zip(c.q.sap_customer_id, c.q.top_parent_account))
    low_list = [
        {"sap_customer_id": str(i), "name": names.get(i, ""), "group": parents.get(i) or names.get(i, ""), "n": int(r["n"]),
         "win_rate": r4(r["win_rate"]), "expected_rate": r4(r["expected_rate"]), "z": r2(r["z"])}
        for i, r in sig_low.head(12).iterrows()
    ]
    # the flagged accounts, rolled up to the customer group a key account manager owns
    lr_ = low_rows.assign(exp=exp[low_rows.index], grp=low_rows.sap_customer_id.map(lambda i: parents.get(i) or names.get(i, "")))
    grp = lr_.groupby("grp").agg(accounts=("sap_customer_id", "nunique"), quotes=("won", "size"), won=("won", "mean"), exp=("exp", "mean"))
    grp = grp.sort_values(["quotes"], ascending=False)
    low_groups = [{"group": str(g), "accounts": int(r["accounts"]), "quotes": int(r["quotes"]), "win_rate": r4(r["won"]),
                   "expected_rate": r4(r["exp"])} for g, r in grp.iterrows()]
    expected_by_chance = r2(len(res) * st.norm.cdf(-2.58))
    rec.update({
        "claim": "Some customers win far less often than their price, product mix and account tier would predict.",
        "grain": "clean_quotes aggregated per SAP customer (accounts with 20+ decided quotes)",
        "grain_reason": "Preference for a competitor is a property of the customer; 20 decided quotes is the minimum for a stable rate.",
        "population": f"{len(res)} accounts with 20+ decided quotes ({num(res['n'].sum())} decided quotes).",
        "raw": {"title": "Spread of account win rates",
                "a": {"label": f"Lowest account ({names.get(res.win_rate.idxmin(), res.win_rate.idxmin())})", "n": int(res.loc[res.win_rate.idxmin(), 'n']), "win_rate": r4(res["win_rate"].min())},
                "b": {"label": f"Highest account ({names.get(best_id, best_id)})", "n": int(res.loc[best_id, 'n']), "win_rate": r4(res["win_rate"].max())},
                "gap_pp": r2((res["win_rate"].min() - res["win_rate"].max()) * 100)},
        "controlled": {"title": f"{len(sig_low)} accounts in {len(low_groups)} customer groups win far less than their prices and mix predict",
                       "a": {"label": f"What they actually won ({len(sig_low)} accounts)", "n": int(len(low_rows)), "win_rate": r4(low_rows["won"].mean())},
                       "b": {"label": "What similar quotes usually win", "n": int(len(low_rows)), "win_rate": r4(exp[low_rows.index].mean()), "adjusted": True},
                       "gap_pp": r2((low_rows["won"].mean() - exp[low_rows.index].mean()) * 100),
                       "method": "Expected wins per account from the quote-level logit (price premium, line count, value, product line, account tier, office). z = (observed − expected) / binomial SD; |z| > 2.58 ≈ p < 0.01."},
        "chart": {
            "raw": {"title": "Number of accounts by decided win rate (20+ decided quotes)", "bars": hist, "unit": "count"},
            "controlled": {"title": "Accounts furthest below expectation: actual vs expected win rate", "unit": "win_rate_vs_expected",
                           "bars": [{"label": r["name"] or r["sap_customer_id"], "n": r["n"], "win_rate": r["win_rate"], "expected": r["expected_rate"]} for r in low_list]},
        },
        "stats": {
            "accounts_tested": int(len(res)),
            "min_win_rate": r4(res["win_rate"].min()),
            "min_account": str(res["win_rate"].idxmin()),
            "max_win_rate": r4(res["win_rate"].max()),
            "max_account": str(best_id),
            "median_win_rate": r4(res["win_rate"].median()),
            "accounts_sig_below": int(len(sig_low)),
            "accounts_sig_above": int(len(sig_high)),
            "quotes_in_sig_below_accounts": int(len(low_rows)),
            "share_of_decided_quotes_sig_below": r4(len(low_rows) / len(dq)),
            "overdispersion_chi2": r2(chi2),
            "overdispersion_dof": int(len(res)),
            "overdispersion_p": pval(p_over),
            "worst_account_z": r2(worst["z"]),
            "worst_account_expected_rate": r4(worst["expected_rate"]),
            "flag_threshold_z": 2.58,
            "accounts_expected_on_list_by_chance": expected_by_chance,
            "customer_groups_on_list": len(low_groups),
            "below_expectation_groups": low_groups,
            "below_expectation_accounts": low_list,
        },
        "breakdowns": {
            "a_label": "Accounts sig. below", "b_label": "All accounts",
            "service_package": seg_rate(low_rows, "service_package", "won"),
            "plant": seg_rate(low_rows, "plant", "won"),
        },
        "cannot_say": [
            "We see that these customers rarely order from us, not who they buy from instead or why.",
            "A low rate can mean the customer uses our quote as a price benchmark (see H16 'budget quote'), not that they prefer a competitor.",
            "Accounts with fewer than 20 decided quotes are left out; their rates are too noisy to judge.",
            f"With {len(res)} accounts checked, about {expected_by_chance:.0f} would land on this list by chance; use it to start a conversation, not to judge the customer.",
        ],
        "action": (f"This month, go through the {len(low_groups)} customer groups with their key account managers, starting with {low_groups[0]['group']}: "
                   "are we a price check for them, and should we keep quoting at full effort?"),
    })
    top = low_groups[0]
    rec["headline"] = (f"{len(sig_low)} accounts in {len(low_groups)} customer groups win far less than their prices and mix predict "
                       f"({pct(low_rows['won'].mean())} vs {pct(exp[low_rows.index].mean())}).")
    rec["narrative"] = (
        f"Across {len(res)} accounts with 20+ decided quotes, win rates run from {pct(res['win_rate'].min())} to {pct(res['win_rate'].max())}. "
        f"Most of that spread is price and product mix, but not all: {len(sig_low)} accounts still win far less than similar quotes usually do "
        f"({pct(low_rows['won'].mean())} vs {pct(exp[low_rows.index].mean())}, {num(len(low_rows))} quotes). The largest is {top['group']} "
        f"({top['accounts']} accounts, {num(top['quotes'])} quotes, {pct(top['win_rate'])} won vs {pct(top['expected_rate'])} expected). "
        f"About {expected_by_chance:.0f} of the {len(res)} accounts would be flagged by chance."
    )
    verdict = judge(pval(p_over), True, pval(p_over), len(sig_low) > 2 * expected_by_chance)
    return finish(rec, verdict, "Looks true")


def h5(c: Ctx, m: dict, rec: dict) -> dict:
    dp = c.dp
    fam = dp.groupby("base_family").agg(n=("won", "size"), wins=("won", "sum"), win_rate=("won", "mean"),
                                         compressor_share=("service_package", lambda s: (s == COMP).mean()),
                                         tier=("copyability_tier", "first")).sort_values("win_rate")
    bottom5 = fam.head(5)
    bottom5_comp_share = r4((bottom5["compressor_share"] == 1.0).mean())
    rest = fam.iloc[5:]
    b5 = dp[dp.base_family.isin(bottom5.index)]
    rs = dp[dp.base_family.isin(rest.index)]
    raw_cmp = compare(side("5 lowest-winning part families", b5, "won"), side("All other families", rs, "won"))
    nc = dp[dp.service_package != COMP]
    tiers = ["High - Commodity/Wear", "Medium", "Low - Proprietary/Complex"]
    ctl_cmp = compare(side("High copyability (outside Compressors)", nc[nc.copyability_tier == tiers[0]], "won"),
                      side("Low copyability (outside Compressors)", nc[nc.copyability_tier == tiers[2]], "won"))
    raw_tier = compare(side("High copyability (all lines)", dp[dp.copyability_tier == tiers[0]], "won"),
                       side("Low copyability (all lines)", dp[dp.copyability_tier == tiers[2]], "won"))
    nc_fam = nc.groupby("base_family")["won"].mean()
    t_high = m["line_copy_nc"].term("C(copyability_tier, Treatment('Medium'))[T.High - Commodity/Wear]")
    t_low = m["line_copy_nc"].term("C(copyability_tier, Treatment('Medium'))[T.Low - Proprietary/Complex]")
    rec.update({
        "claim": "Some part categories, especially easy-to-copy wear parts, are won much less often.",
        "grain": "clean_part_lines (decided quotes) with the AI part taxonomy",
        "grain_reason": "Part category is a property of the line; the 177 descriptions were grouped into 29 families and a copyability tier by the audited AI taxonomy.",
        "population": f"{num(len(dp))} decided part lines in {len(fam)} part families.",
        "raw": {"title": "Lowest-winning part families vs the rest", **raw_cmp},
        "controlled": {"title": "Copyable vs proprietary parts, outside the Compressor product line", **ctl_cmp,
                        "method": "All five lowest families are compressor parts, so the test is repeated outside GSD Compressors, by copyability tier, with a line-level logit controlling for price premium and product line."},
        "chart": {
            "raw": {"title": "Line win rate by part family, compressor families highlighted",
                    "bars": [{"label": f, "n": int(r["n"]), "win_rate": r4(r["win_rate"]), "highlight": bool(r["compressor_share"] == 1.0)} for f, r in fam.iterrows()]},
            "controlled": {"title": "Line win rate by copyability tier, outside Compressors",
                            "bars": bucket_table(nc, "copyability_tier", "won", tiers)},
        },
        "stats": {
            "families": int(len(fam)),
            "bottom5_families": list(bottom5.index),
            "bottom5_all_compressor_share": bottom5_comp_share,
            "non_compressor_family_min": r4(nc_fam.min()),
            "non_compressor_family_max": r4(nc_fam.max()),
            "raw_tier_compare": raw_tier,
            "controlled_test": chi2_test(nc, "copyability_tier", "won"),
            "logit_high_vs_medium_nc": t_high,
            "logit_low_vs_medium_nc": t_low,
        },
        "breakdowns": breakdowns(dp, dp.copyability_tier == tiers[0], dp.copyability_tier == tiers[2], "won", "High copyability", "Low copyability"),
        "cannot_say": [
            "Copyability is a judgement made by the AI part taxonomy (with a written reason for every family), not a measured market fact.",
            "We cannot see which competitor won or whether it sold a copied part.",
            "The compressor families are only sold in the Compressor product line, so 'compressor parts' and 'compressor business' cannot be separated.",
        ],
        "action": "Stop treating wear parts as a lost cause; put the effort into the Compressor line (H11) where the real gap is.",
    })
    rec["headline"] = (f"Real gap, wrong cause: the weakest part families are all Compressor parts; outside Compressors, copyable parts win slightly more "
                       f"({pct(ctl_cmp['a']['win_rate'])} vs {pct(ctl_cmp['b']['win_rate'])}).")
    rec["narrative"] = (
        f"The five lowest-winning part families all belong to the Compressor line and are ordered {pct(raw_cmp['a']['win_rate'])} of the time against "
        f"{pct(raw_cmp['b']['win_rate'])} for the rest, which looks like proof that some categories are uncompetitive. Outside Compressors the pattern disappears: "
        f"easy-to-copy wear parts win {pct(ctl_cmp['a']['win_rate'])} and proprietary parts {pct(ctl_cmp['b']['win_rate'])}, and every other family sits between "
        f"{pct(nc_fam.min())} and {pct(nc_fam.max())}. The gap is real, but it belongs to the product line, not to how easy a part is to copy."
    )
    verdict = judge(raw_cmp["p_value"], lower(raw_cmp["a"], raw_cmp["b"]), ctl_cmp["p_value"], lower(ctl_cmp["a"], ctl_cmp["b"]))
    return finish(rec, verdict, "Looks true")


def h6(c: Ctx, m: dict, rec: dict) -> dict:
    dq = c.dq.copy()
    bins = [0, 1, 3, 5, 10, 1000]
    labels = ["1 line", "2–3 lines", "4–5 lines", "6–10 lines", "11+ lines"]
    dq["bucket"] = pd.cut(dq["n_part_lines"], bins, labels=labels).astype(str)
    bars = bucket_table(dq, "bucket", "won", labels)
    raw_cmp = compare(side("11+ part lines", dq[dq.bucket == labels[4]], "won"), side("1 part line", dq[dq.bucket == labels[0]], "won"))
    t = m["main"].term("log2_lines")
    t_raw = m["lines_only"].term("log2_lines")
    many_med = float(dq.loc[dq.n_part_lines > 10, "n_part_lines"].median())
    ctl_cmp = adjusted_compare(m["main"], c.dq, f"Like for like: every quote with {many_med:.0f} part lines", {"log2_lines": np.log2(many_med)},
                               "Like for like: every quote with 1 part line", {"log2_lines": 0.0}, t["p_value"],
                               a_n=int((dq.n_part_lines > 10).sum()), b_n=int((dq.n_part_lines == 1).sum()))
    points_per_doubling = r2((adjusted_rate(m["main"], c.dq, {"log2_lines": 0.0}) - adjusted_rate(m["main"], c.dq, {"log2_lines": 1.0})) * 100)
    # line-count effect within quote-value quintiles
    dq["vq"] = pd.qcut(dq["total_value_eur"], 5, labels=False)
    within = []
    for v, g in dq.groupby("vq"):
        within.append({"value_quintile": int(v) + 1, "one_line": r4(g.loc[g.n_part_lines == 1, "won"].mean()), "n_one": int((g.n_part_lines == 1).sum()),
                       "many": r4(g.loc[g.n_part_lines > 10, "won"].mean()), "n_many": int((g.n_part_lines > 10).sum())})
    rec.update({
        "claim": "Quotes with more part lines are won less often.",
        "grain": "clean_quotes (decided)",
        "grain_reason": "Complexity is a property of the quote; charges (freight, handling, documents) are not counted as lines.",
        "population": f"{num(len(dq))} decided quotes.",
        "raw": {"title": "Number of part lines on the quote", **raw_cmp},
        "controlled": {"title": "Like-for-like estimate: same value, price, product line and account, different line count", **ctl_cmp,
                        "method": "Quote-level logistic regression with log2(part lines), log2(total value), same-part price premium, product line, account tier and sales office. Adjusted rates = average predicted win probability with every quote set to 1 line vs the median of the 11+ group."},
        "chart": {
            "raw": {"title": "Quote win rate by number of part lines", "bars": bars},
            "controlled": {"title": "1-line vs 11+-line win rate inside each value group (five equal groups by EUR value)",
                            "bars": [{"label": f"Value group {w['value_quintile']} · 1 line", "n": w["n_one"], "win_rate": w["one_line"]} for w in within]
                            + [{"label": f"Value group {w['value_quintile']} · 11+ lines", "n": w["n_many"], "win_rate": w["many"]} for w in within if w["n_many"] >= 30]},
        },
        "stats": {
            "raw_test": chi2_test(dq, "bucket", "won"),
            "spearman_lines": spearman(dq["n_part_lines"], dq["won"]),
            "logit_log2_lines_raw": t_raw,
            "logit_log2_lines_controlled": t,
            "many_lines_median": many_med,
            "points_per_doubling_of_lines": points_per_doubling,
            "complex_from_lines": 11,
            "within_value_quintiles": within,
        },
        "breakdowns": breakdowns(dq, dq.n_part_lines == 1, dq.n_part_lines > 10, "won", "1 line", "11+ lines"),
        "cannot_say": [
            "Line count is a proxy for complexity; we do not know how many lines the customer compared item by item.",
            "Won quotes are often only partly ordered (see Data Trust: partial wins), so 'won' does not mean every line converted.",
            "The data never tested a remedy: whether a named owner or a follow-up call helps is a trial to run, not a finding.",
        ],
        "action": "Quotes with 11+ part lines get a named owner and a follow-up call within a week. Run it as a one-office trial for a quarter and compare.",
    })
    rec["headline"] = f"More lines, lower odds: 1-line quotes win {pct(raw_cmp['b']['win_rate'])}, 11+ lines {pct(raw_cmp['a']['win_rate'])}."
    rec["narrative"] = (
        f"Single-line quotes win {pct(raw_cmp['b']['win_rate'])}; quotes with 11 or more part lines win {pct(raw_cmp['a']['win_rate'])}. "
        f"Unlike quote value, this holds like for like: with the same value, price, product line and account, each doubling of part lines costs about "
        f"{points_per_doubling:.1f} points, from {pct(ctl_cmp['b']['win_rate'])} for a 1-line quote to {pct(ctl_cmp['a']['win_rate'])} for a {many_med:.0f}-line quote."
    )
    verdict = judge(raw_cmp["p_value"], lower(raw_cmp["a"], raw_cmp["b"]), t["p_value"], t["odds_ratio"] < 1)
    return finish(rec, verdict, "Looks true")


def h7(c: Ctx, m: dict, rec: dict) -> dict:
    dq = c.dq
    ships = c.data.quotes.drop_duplicates("imo_number")
    eq3_ships = ships[ships.n_eq_types == 3]
    share_comp = r4(eq3_ships["has_air_compressor"].mean())
    raw_cmp = compare(side("Ships with 3 MacGregor equipment types", dq[dq.n_eq_types == 3], "won"), side("Ships with 2 types", dq[dq.n_eq_types == 2], "won"))
    nc = dq[dq.service_package != COMP]
    ctl_cmp = compare(side("3 types (non-compressor quotes)", nc[nc.n_eq_types == 3], "won"), side("2 types (non-compressor quotes)", nc[nc.n_eq_types == 2], "won"))
    t_raw = m["eq_only"].term("eq3")
    t = m["main_eq"].term("eq3")
    pkg_mix = (dq.groupby("n_eq_types")["service_package"].apply(lambda s: (s == COMP).mean()))
    rec.update({
        "claim": "Ships where we cover more of the installed equipment are won more often (customers want one supplier).",
        "grain": "clean_quotes (decided) with ship equipment aggregated per IMO before joining",
        "grain_reason": "Portfolio coverage is a property of the ship; equipment counts are aggregated per imo_number first, so no quote is duplicated.",
        "population": f"{num(len(dq))} decided quotes on {num(dq['imo_number'].nunique())} ships.",
        "raw": {"title": "Ships with more MacGregor equipment types", **raw_cmp},
        "controlled": {"title": "Same comparison outside the Compressor product line", **ctl_cmp,
                        "method": "Every 3-type ship carries an air compressor, so 3-type ships attract compressor quotes. Re-tested outside GSD Compressors and in the quote-level logit with product line and other controls."},
        "chart": {
            "raw": {"title": "Quote win rate by equipment types on the ship", "bars": bucket_table(dq.assign(t=dq.n_eq_types.astype(str) + " types"), "t", "won")},
            "controlled": {"title": "Same, outside Compressors", "bars": bucket_table(nc.assign(t=nc.n_eq_types.astype(str) + " types"), "t", "won")},
        },
        "stats": {
            "three_type_ships": int(len(eq3_ships)),
            "share_three_type_ships_with_air_compressor": share_comp,
            "compressor_quote_share_2_types": r4(pkg_mix.get(2)),
            "compressor_quote_share_3_types": r4(pkg_mix.get(3)),
            "logit_eq3_raw": t_raw,
            "logit_eq3_controlled": t,
            "equipment_types_in_registry": int(c.data.lines["equipment_type"].nunique()),
        },
        "breakdowns": breakdowns(dq, dq.n_eq_types == 2, dq.n_eq_types == 3, "won", "2 types", "3 types"),
        "cannot_say": [
            "The belief is about what we offer the customer. The data only shows which MacGregor equipment is installed on the ship, not what we offered or what the customer asked for.",
            "installed_equipment lists only MacGregor equipment; we cannot see the rest of the ship or what other suppliers already serve it.",
            "Every ship has 2 or 3 types, so there is no 'one supplier for everything' group to compare against, and bundling was never tested.",
        ],
        "action": "No change to how you quote. When customers ask for items we don't supply, note it on the quote so the next audit can test this.",
    })
    rec["headline"] = "Cannot test: we only see MacGregor equipment on each ship, and the apparent gap is the Compressor line again."
    rec["narrative"] = (
        f"Quotes for ships with three MacGregor equipment types win {pct(raw_cmp['a']['win_rate'])} against {pct(raw_cmp['b']['win_rate'])} for two-type ships. "
        f"But {pct(share_comp, 0)} of three-type ships carry an air compressor, so they attract the weak Compressor line; outside Compressors the gap shrinks to "
        f"{ppt(ctl_cmp['gap_pp'])} and could be chance. More importantly, the belief is about what we offer, and the export only records what is installed, "
        f"so it cannot be tested either way."
    )
    return finish(rec, CANNOT, "Looks true")


def h8(c: Ctx, m: dict, rec: dict) -> dict:
    dq = c.dq.copy()
    dq["vq"], edges = pd.qcut(dq["total_value_eur"], 5, labels=False, retbins=True)
    labels = quintile_labels(edges, lambda v: f"€{v:,.0f}")
    dq["vbucket"] = dq["vq"].map(dict(enumerate(labels)))
    bars = bucket_table(dq, "vbucket", "won", labels)
    raw_cmp = compare(side("Largest fifth of quotes (EUR)", dq[dq.vq == 4], "won"), side("Smallest fifth (EUR)", dq[dq.vq == 0], "won"))
    t_raw = m["value_only"].term("log2_value")
    t = m["main"].term("log2_value")
    lr = lr_test(m["main_no_value"], m["main"])
    corr = spearman(dq["total_value_eur"], dq["n_part_lines"])
    # controlled view: value quintile effect among single-line quotes
    one = dq[dq.n_part_lines == 1].copy()
    one["vq1"] = pd.qcut(one["total_value_eur"], 5, labels=False)
    one_cmp = compare(side("Largest fifth (1-line quotes only)", one[one.vq1 == 4], "won"), side("Smallest fifth (1-line quotes only)", one[one.vq1 == 0], "won"))
    big = float(dq.loc[dq.vq == 4, "total_value_eur"].median())
    small = float(dq.loc[dq.vq == 0, "total_value_eur"].median())
    ctl_cmp = adjusted_compare(m["main"], c.dq, f"Like for like: every quote worth €{big:,.0f}", {"log2_value": np.log2(big)},
                               f"Like for like: every quote worth €{small:,.0f}", {"log2_value": np.log2(small)}, t["p_value"],
                               a_n=int((dq.vq == 4).sum()), b_n=int((dq.vq == 0).sum()))
    adj_bars = []
    for i, lb in enumerate(labels):
        med = float(dq.loc[dq.vq == i, "total_value_eur"].median())
        adj_bars.append({"label": lb, "n": int((dq.vq == i).sum()), "win_rate": r4(adjusted_rate(m["main"], c.dq, {"log2_value": np.log2(med)})), "adjusted": True})
    rec.update({
        "claim": "Larger quotes (by EUR value) have a lower win probability.",
        "grain": "clean_quotes (decided)",
        "grain_reason": "Quote value is the sum of all lines on the quote.",
        "population": f"{num(len(dq))} decided quotes.",
        "raw": {"title": "Total quote value in EUR", **raw_cmp},
        "controlled": {"title": "Like-for-like estimate: same line count, price, product line and account, different value", **ctl_cmp, "p_value_model": t["p_value"],
                        "method": "Bigger quotes usually have more lines. The logit includes log2(value) and log2(lines) together. Adjusted rates = average predicted win probability with every quote set to the median value of the smallest vs the largest fifth."},
        "chart": {
            "raw": {"title": "Quote win rate by total value (five equal groups)", "bars": bars},
            "controlled": {"title": "Like-for-like win rate at each value group (same lines, price, product line and account)",
                            "bars": adj_bars},
        },
        "stats": {
            "raw_test": chi2_test(dq, "vbucket", "won"),
            "logit_log2_value_raw": t_raw,
            "logit_log2_value_controlled": t,
            "lr_test_value": lr,
            "spearman_value_vs_lines": corr,
            "single_line_compare": one_cmp,
            "smallest_fifth_median_eur": r2(small),
            "largest_fifth_median_eur": r2(big),
        },
        "breakdowns": breakdowns(dq, dq.vq == 0, dq.vq == 4, "won", "Smallest fifth", "Largest fifth"),
        "cannot_say": [
            "We cannot see whether large quotes were formally tendered; 'negotiated harder' is not recorded.",
            "Value and line count are strongly linked, so the data supports 'many lines' as the risk, not 'big euros'.",
        ],
        "action": "Do not discount a quote because it is large; manage it by its number of lines (H6) and its price premium (H1).",
    })
    verdict = judge(raw_cmp["p_value"], lower(raw_cmp["a"], raw_cmp["b"]), t["p_value"], t["odds_ratio"] < 1)
    rec["headline"] = (f"Big quotes do win less ({pct(raw_cmp['a']['win_rate'])} vs {pct(raw_cmp['b']['win_rate'])}), but because they have more lines, "
                       f"not because of the euros.")
    rec["narrative"] = (
        f"The largest fifth of quotes wins {pct(raw_cmp['a']['win_rate'])} against {pct(raw_cmp['b']['win_rate'])} for the smallest, so big quotes look harder to win. "
        f"But big quotes almost always have many lines. Like for like (same line count, price, product line and account), value makes no difference: "
        f"{pct(ctl_cmp['b']['win_rate'])} for a €{small:,.0f} quote and {pct(ctl_cmp['a']['win_rate'])} for a €{big:,.0f} quote."
    )
    return finish(rec, verdict, "Looks true")


def h9(c: Ctx, m: dict, rec: dict) -> dict:
    dq = c.dq.copy()
    dq["tier_label"] = dq["account_tier"].map(TIER_NAMES)
    bars = bucket_table(dq, "tier_label", "won", [TIER_NAMES[t] for t in TIER_ORDER])
    raw_cmp = compare(side("Unclassified accounts", dq[dq.account_tier == "Unclassified"], "won"), side("A · Priority accounts", dq[dq.account_tier == "A"], "won"))
    bins = [-1, 0, 2, 5, 10, 10_000]
    labels = ["0 earlier wins", "1–2", "3–5", "6–10", "11+"]
    dq["pw"] = pd.cut(dq["prior_wins"], bins, labels=labels).astype(str)
    pw_bars = bucket_table(dq, "pw", "won", labels)
    first = dq[dq.prior_wins == 0]
    loyal = dq[dq.prior_wins > 10]
    prior_cmp = compare(side("First-time buyers (0 earlier wins)", first, "won"), side("11+ earlier wins", loyal, "won"))
    loyal_med = float(loyal["prior_wins"].median())
    tier_terms = {t: m["main"].term(f"C(account_tier, Treatment('C'))[T.{t}]") for t in ["A", "B", "D", "Unclassified"]}
    tier_lr = lr_test(fit_logit(f"won ~ prem10 + log2_lines + log2_value + C(service_package, Treatment('GSD Spare Parts')) + C(plant)", c.dq), m["main"])
    tier_cmp = adjusted_compare(m["main"], c.dq, "Like for like: every quote to an unclassified account", {"account_tier": "Unclassified"},
                                "Like for like: every quote to an A · Priority account", {"account_tier": "A"}, tier_lr["p_value"],
                                a_n=int((dq.account_tier == "Unclassified").sum()), b_n=int((dq.account_tier == "A").sum()))
    t_prior = m["main_prior"].term("log1p_prior_wins")
    ctl_cmp = adjusted_compare(m["main_prior"], c.dq, "Like for like: every quote to a first-time buyer", {"log1p_prior_wins": 0.0},
                               f"Like for like: every quote to a customer with {loyal_med:.0f} earlier wins", {"log1p_prior_wins": float(np.log1p(loyal_med))},
                               t_prior["p_value"], a_n=len(first), b_n=len(loyal))
    rel = {t: r4(c.dp.loc[c.dp.account_tier == t, "rel_price"].mean()) for t in TIER_ORDER}
    uncl_above = r2((rel["Unclassified"] - 1) * 100)
    prio_below = r2((1 - rel["A"]) * 100)
    rec.update({
        "claim": "Customers with a stronger relationship (more past wins, higher account tier) are won more often.",
        "grain": "clean_quotes (decided)",
        "grain_reason": "Account tier and earlier wins are properties of the customer at the time of the quote.",
        "population": f"{num(len(dq))} decided quotes; earlier wins = won quotes of the same SAP customer created on an earlier day.",
        "raw": {"title": "Key-account tier (today's classification)", **raw_cmp},
        "controlled": {"title": "Like-for-like estimate: same price, size, product line, tier and office, different number of earlier wins", **ctl_cmp,
                       "p_value_model": t_prior["p_value"],
                       "method": "Quote-level logit with log(1 + earlier wins) added to price, size, product line, account tier and office. Rates = average predicted win probability with every quote set to 0 earlier wins vs the median of the 11+ group."},
        "chart": {
            "raw": {"title": "Quote win rate by account tier (today's classification)", "bars": bars},
            "controlled": {"title": "Quote win rate by number of earlier wins with the same customer", "bars": pw_bars},
        },
        "stats": {
            "raw_test": chi2_test(dq, "account_tier", "won"),
            "logit_tier_vs_C": tier_terms,
            "lr_test_tier": tier_lr,
            "tier_like_for_like": tier_cmp,
            "prior_wins_compare": prior_cmp,
            "logit_prior_wins": t_prior,
            "median_prior_wins_in_11_plus_group": loyal_med,
            "mean_rel_price_by_tier": rel,
            "unclassified_pct_above_usual_price": uncl_above,
            "priority_pct_below_usual_price": prio_below,
            "prior_wins_test": chi2_test(dq, "pw", "won"),
        },
        "breakdowns": breakdowns(dq, dq.account_tier == "A", dq.account_tier == "Unclassified", "won", "A · Priority", "Unclassified"),
        "cannot_say": [
            "The account classification is today's; we do not know each customer's tier on the day of each quote.",
            "Earlier wins only count quotes in this extract (from 2023); older history is invisible.",
            "Part of this runs the other way: customers become Priority accounts and pile up wins because they buy from us.",
        ],
        "action": (f"Make it easier for new customers to start buying: quote unclassified customers at the part's usual price, not above it. "
                   f"Today they are quoted {uncl_above:.1f}% above it on average, "
                   f"Priority accounts {prio_below:.1f}% below."),
    })
    rec["headline"] = (f"Customers who already buy from us win more: {pct(prior_cmp['b']['win_rate'])} with 11+ earlier wins "
                       f"vs {pct(prior_cmp['a']['win_rate'])} for first-time buyers.")
    rec["narrative"] = (
        f"Customers with 11 or more earlier wins convert {pct(prior_cmp['b']['win_rate'])} of quotes; first-time buyers convert {pct(prior_cmp['a']['win_rate'])}. "
        f"Priority (A) accounts win {pct(raw_cmp['b']['win_rate'])}, unclassified customers {pct(raw_cmp['a']['win_rate'])}. "
        f"Part of the gap is price: unclassified customers are quoted {uncl_above:.1f}% above the part's usual price, Priority accounts {prio_below:.1f}% below it. "
        f"Like for like (same price, size, product line and office), the history still matters: {pct(ctl_cmp['a']['win_rate'])} for a first-time buyer "
        f"vs {pct(ctl_cmp['b']['win_rate'])} for a customer with {loyal_med:.0f} earlier wins."
    )
    verdict = judge(prior_cmp["p_value"], lower(prior_cmp["a"], prior_cmp["b"]), t_prior["p_value"], (t_prior["odds_ratio"] or 0) > 1)
    return finish(rec, verdict, "Looks true")


def h10(c: Ctx, m: dict, rec: dict) -> dict:
    dq = c.dq
    sg = dq.groupby("sales_group")["won"].agg(["size", "mean"])
    sg_plant = dq.groupby("sales_group")["plant"].nunique()
    if (sg_plant > 1).any():
        raise ValueError("sales_group is expected to nest inside plant")
    lr_sg = lr_test(m["main"], m["main_sg"])
    lr_kam = lr_test(m["main"], m["main_kam"])
    share_multi = r4((c.q["n_sales_groups"] > 1).mean())
    worst, best = sg["mean"].idxmin(), sg["mean"].idxmax()
    raw_cmp = compare(side("Lowest-scoring team", dq[dq.sales_group == worst], "won"), side("Highest-scoring team", dq[dq.sales_group == best], "won"))
    sgm = m["main_sg"]
    sg_terms = {t: sgm.term(t) for t in sgm.params.index if t.startswith("C(sales_group)")}
    ctl_cmp = adjusted_compare(sgm, c.dq, "Like for like: lowest-scoring team", {"sales_group": worst},
                               "Like for like: highest-scoring team", {"sales_group": best}, lr_sg["p_value"],
                               a_n=int((dq.sales_group == worst).sum()), b_n=int((dq.sales_group == best).sum()))
    rec.update({
        "claim": "Win rates depend on who handles the quote.",
        "grain": "clean_quotes (decided); sales_group = most frequent group on the quote's lines",
        "grain_reason": "There is no salesperson field. sales_group is the closest proxy, but it changes between lines on many quotes.",
        "population": f"{num(len(dq))} decided quotes across {sg.shape[0]} sales groups.",
        "raw": {"title": "Sales team win rates (lowest vs highest)", **raw_cmp},
        "controlled": {"title": "Like-for-like estimate: same two teams, same price, size, product line, account and office", **ctl_cmp,
                       "method": "Likelihood-ratio test: quote-level logit with office (plant) vs with sales group in its place (each group belongs to one office, so this tests the extra team-within-office variation). Rates = average predicted win probability with every quote assigned to the team."},
        "chart": {
            "raw": {"title": "Quote win rate by sales team", "bars": bucket_table(dq, "sales_group", "won", sorted(dq.sales_group.unique()))},
            "controlled": {"title": "Quote win rate by key account manager (reflects the customers each KAM owns, not the quote handler)",
                           "bars": bucket_table(dq, "key_account_manager", "won", sorted(dq.key_account_manager.unique(), key=lambda s: (s == "No KAM", len(s), s)))},
        },
        "stats": {
            "sales_groups": int(sg.shape[0]),
            "share_quotes_with_multiple_sales_groups": share_multi,
            "lr_test_sales_group": lr_sg,
            "lr_test_key_account_manager": lr_kam,
            "raw_test": chi2_test(dq, "sales_group", "won"),
            "salesperson_field_present": False,
            "sales_group_min_rate": r4(sg["mean"].min()),
            "sales_group_max_rate": r4(sg["mean"].max()),
            "n_sales_group_terms_p_below_005": int(sum(1 for v in sg_terms.values() if (v["p_value"] or 1) < 0.05)),
        },
        "breakdowns": {"a_label": "Team", "b_label": "", "service_package": seg_rate(dq, "service_package", "won"), "plant": seg_rate(dq, "plant", "won")},
        "cannot_say": [
            "The export has no salesperson ID, so individual performance cannot be measured at all.",
            f"The sales team changes between lines on {pct(share_multi, 0)} of quotes, so it does not identify one owner per quote.",
            "Key account managers differ because each one owns different customers, not because of how they quote.",
        ],
        "action": "Do not use team or KAM win rates from this report in performance reviews. Ask Sales Ops to add the quote owner to the export.",
    })
    rec["headline"] = "Cannot test: there is no salesperson field, and team differences disappear once price, product and account are compared like for like."
    rec["narrative"] = (
        f"There is no salesperson field in the data. The closest proxy, the {sg.shape[0]} sales teams, ranges from {pct(sg['mean'].min())} to {pct(sg['mean'].max())}, "
        f"but like for like (same price, size, product line, account and office) the lowest and highest teams come out at {pct(ctl_cmp['a']['win_rate'])} and "
        f"{pct(ctl_cmp['b']['win_rate'])}, and the team adds nothing beyond the office ({p_label(lr_sg['p_value'])}). The team also changes between lines on "
        f"{pct(share_multi, 0)} of quotes. Key account managers do differ, but that reflects the customers each KAM owns, not how they quote."
    )
    return finish(rec, CANNOT, "Looks true")


def vs_usual(rel: float | None) -> str:
    """'3.8% above' / '0.9% below' the part's usual price, from a relative price like 1.038."""
    if rel is None:
        return "n/a"
    d = (rel - 1) * 100
    return f"{abs(d):.1f}% {'above' if d >= 0 else 'below'}"


NUM_WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}


def h11(c: Ctx, m: dict, rec: dict) -> dict:
    dq, dp = c.dq, c.dp
    q_bars = bucket_table(dq, "service_package", "won", PKG_ORDER)
    l_bars = bucket_table(dp, "service_package", "won", PKG_ORDER)
    is_c = dq.service_package == COMP
    raw_cmp = compare(side("GSD Compressors", dq[is_c], "won"), side("All other product lines", dq[~is_c], "won"))
    line_cmp = compare(side("Compressor part lines", dp[dp.service_package == COMP], "won"), side("Other part lines", dp[dp.service_package != COMP], "won"))
    t = m["main"].term("C(service_package, Treatment('GSD Spare Parts'))[T.GSD Compressors]")
    ctl_cmp = adjusted_compare(m["main"], c.dq, "Like for like: every quote as a Compressor quote", {"service_package": COMP},
                               "Like for like: every quote as a standard Spare Parts quote", {"service_package": "GSD Spare Parts"}, t["p_value"],
                               a_n=int(is_c.sum()), b_n=int((dq.service_package == "GSD Spare Parts").sum()))
    rel_c = r4(dp.loc[dp.service_package == COMP, "rel_price"].mean())
    rel_o = r4(dp.loc[dp.service_package != COMP, "rel_price"].mean())
    by_plant = seg_contrast(dq, "plant", is_c, ~is_c, "won")
    lower_in = [r for r in by_plant if r["a_win_rate"] is not None and r["b_win_rate"] is not None and r["a_win_rate"] < r["b_win_rate"]]
    narrowest = min(lower_in, key=lambda r: r["b_win_rate"] - r["a_win_rate"]) if lower_in else None
    comp_rej = dp[(dp.service_package == COMP) & (dp.outcome == "Lost")]["rejection_reason"].value_counts(normalize=True).round(4).to_dict()
    oth_rej = dp[(dp.service_package != COMP) & (dp.outcome == "Lost")]["rejection_reason"].value_counts(normalize=True).round(4).to_dict()
    n_off = len(by_plant)
    offices = (f"lower in all {NUM_WORDS.get(n_off, n_off)} offices" if len(lower_in) == n_off
               else f"lower in {len(lower_in)} of {n_off} offices")
    barely = (f", but barely in {narrowest['segment']} ({pct(narrowest['a_win_rate'])} vs {pct(narrowest['b_win_rate'])})" if narrowest else "")
    rec.update({
        "claim": "One product line loses no matter what we do.",
        "grain": "clean_quotes (decided) and clean_part_lines",
        "grain_reason": "Product line (service_package) is set per quote; line-level rates are shown as a cross-check.",
        "population": f"{num(len(dq))} decided quotes; {num(len(dp))} decided part lines.",
        "raw": {"title": "Compressors vs every other product line (quote level)", **raw_cmp},
        "controlled": {"title": "Like-for-like estimate: same price, size, account and office, different product line", **ctl_cmp, "odds_ratio_model": t["odds_ratio"], "p_value_model": t["p_value"],
                        "method": "Compressor coefficient in the quote-level logit (reference: GSD Spare Parts). Rates = average predicted win probability with every quote assigned to the product line. Compressor parts are not priced higher than other parts, so price does not explain the gap."},
        "chart": {
            "raw": {"title": "Quote win rate by product line", "bars": q_bars},
            "controlled": {"title": "Part-line win rate by product line", "bars": l_bars},
        },
        "stats": {
            "raw_test": chi2_test(dq, "service_package", "won"),
            "logit_compressors_vs_spare_parts": t,
            "line_level_compare": line_cmp,
            "mean_rel_price_compressors": rel_c,
            "mean_rel_price_other": rel_o,
            "compressor_pct_vs_usual_price": r2((rel_c - 1) * 100),
            "other_pct_vs_usual_price": r2((rel_o - 1) * 100),
            "compressor_gap_by_plant": by_plant,
            "offices": n_off,
            "offices_where_compressors_win_less": len(lower_in),
            "narrowest_office": narrowest,
            "lost_line_rejections_compressors": {str(k): v for k, v in comp_rej.items()},
            "lost_line_rejections_other": {str(k): v for k, v in oth_rej.items()},
            "compressor_quotes": int(is_c.sum()),
            "compressor_share_of_decided_quotes": r4(is_c.mean()),
        },
        "breakdowns": {"a_label": "Compressors", "b_label": "Other lines", "service_package": seg_rate(dq, "service_package", "won"), "plant": by_plant},
        "cannot_say": [
            "The data shows that Compressors lose more, not why: competitor strength, part quality or customer base are not recorded.",
            "Compressor parts are only sold in this product line, so 'compressor parts' and 'compressor business' are the same group.",
        ],
        "action": ("Do not cut compressor prices across the board. Send last quarter's lost compressor quotes to the Compressor product line manager"
                   + (f", and ask office {narrowest['segment']}, where the gap is smallest, what it does differently." if narrowest else ".")),
    })
    rec["headline"] = f"Confirmed: Compressor quotes win {pct(raw_cmp['a']['win_rate'])} vs {pct(raw_cmp['b']['win_rate'])} elsewhere, {offices}{barely}."
    rec["narrative"] = (
        f"GSD Compressors wins {pct(raw_cmp['a']['win_rate'])} of decided quotes against {pct(raw_cmp['b']['win_rate'])} for all other product lines "
        f"({pct(line_cmp['a']['win_rate'])} vs {pct(line_cmp['b']['win_rate'])} counted per part line). It is not a pricing issue: compressor parts are quoted "
        f"{vs_usual(rel_c)} the part's usual price, much like other parts ({vs_usual(rel_o)}). Like for like (same price, size, account and office), a compressor "
        f"quote wins {pct(ctl_cmp['a']['win_rate'])} against {pct(ctl_cmp['b']['win_rate'])} for a standard spare-parts quote. The gap shows up in every office"
        + (f", though it nearly closes in {narrowest['segment']} ({pct(narrowest['a_win_rate'])} vs {pct(narrowest['b_win_rate'])})." if narrowest else ".")
    )
    verdict = judge(raw_cmp["p_value"], lower(raw_cmp["a"], raw_cmp["b"]), t["p_value"], (t["odds_ratio"] or 1) < 1)
    return finish(rec, verdict, "Looks true")


def h12(c: Ctx, m: dict, rec: dict) -> dict:
    SLOW_DAYS, PREMIUM, COMPLEX_FROM = 3, 1.10, 11
    d = c.dq_t.copy()
    d["slow"] = (d["turnaround_days"] > SLOW_DAYS).astype(int)
    d["over"] = (d["max_rel_price"] >= PREMIUM).astype(int)
    d["complex"] = (d["n_part_lines"] >= COMPLEX_FROM).astype(int)
    d["n_risk"] = d[["slow", "over", "complex"]].sum(axis=1)
    labels = {0: "None of the three", 1: "One of the three", 2: "Two of the three", 3: "All three"}
    d["risk_label"] = d["n_risk"].map(labels)
    bars = bucket_table(d, "risk_label", "won", list(labels.values()))
    best = d[d.n_risk == 0]
    worst = d[d.n_risk == 3]
    raw_cmp = compare(side("Late + a line 10%+ above usual price + 11+ lines", worst, "won"), side("None of the three", best, "won"))
    combos = []
    for (s, o, cx), g in d.groupby(["slow", "over", "complex"]):
        name = " + ".join([("late" if s else "on time"), ("10%+ above usual price" if o else "usual price"), ("11+ lines" if cx else "up to 10 lines")])
        combos.append({"label": name, "n": int(len(g)), "win_rate": r4(g["won"].mean())})
    combos.sort(key=lambda r: -(r["win_rate"] or 0))
    add = fit_logit(f"won ~ slow + over + complex + {CONTROLS}", d)
    full = fit_logit(f"won ~ slow * over * complex + {CONTROLS}", d)
    lr = lr_test(add, full)
    restricted = fit_logit(f"won ~ {CONTROLS}", d)
    lr_joint = lr_test(restricted, add)
    ctl_cmp = adjusted_compare(add, d, "Like for like: all three risks", {"slow": 1, "over": 1, "complex": 1},
                               "Like for like: none of the three", {"slow": 0, "over": 0, "complex": 0}, lr_joint["p_value"],
                               a_n=len(worst), b_n=len(best))
    two_plus = r4((d.n_risk >= 2).mean())
    rec.update({
        "claim": "Losses come from combinations of factors that make each other worse.",
        "grain": "clean_quotes (decided, with request date, migration batch excluded)",
        "grain_reason": "All three factors (speed, price, line count) are quote properties; speed is only known where the request date was logged.",
        "population": (f"{num(len(d))} of {num(len(c.dq))} decided quotes ({pct(len(d) / len(c.dq))}): those with a logged request date, "
                       f"excluding the 2025-09-12 migration batch."),
        "raw": {"title": "All three risks vs none of them", **raw_cmp},
        "controlled": {"title": "Like-for-like estimate: same product line, account and office", **ctl_cmp, "p_value_interaction": lr["p_value"],
                        "method": "Additive logit (late, priced 10%+ above usual on at least one line, 11+ part lines, plus product line, account tier, office). Rates switch all three risks on vs off for every quote. A full three-way interaction model is compared with the additive one by likelihood-ratio test on the 4 interaction terms."},
        "chart": {
            "raw": {"title": "Quote win rate by number of risks", "bars": bars},
            "controlled": {"title": "All 8 combinations (late = over 3 days, price = a line 10%+ above its usual price, 11+ part lines)", "bars": combos},
        },
        "stats": {
            "raw_test": chi2_test(d, "n_risk", "won"),
            "definitions": {"slow_days_over": SLOW_DAYS, "price_premium_at_least_pct": 10, "complex_lines_from": COMPLEX_FROM},
            "quotes_by_number_of_risks": {str(k): int(v) for k, v in d["n_risk"].value_counts().sort_index().items()},
            "share_with_two_or_more_risks": two_plus,
            "timed_quotes": int(len(d)),
            "decided_quotes": int(len(c.dq)),
            "additive_model": {k: add.term(k) for k in ["slow", "over", "complex"]},
            "lr_test_interactions": lr,
            "lr_test_three_factors_joint": lr_joint,
            "combinations": combos,
        },
        "breakdowns": breakdowns(d, d.n_risk == 0, d.n_risk == 3, "won", "None of the three", "All three"),
        "cannot_say": [
            f"Speed is only known for {num(len(d))} of {num(len(c.dq))} decided quotes ({pct(len(d) / len(c.dq))}), those with a logged request date; the 2025-09-12 migration batch is left out because its dates are fake.",
            "The three cut-offs (3 days, 10% above usual price, 11 lines) are simple rules of thumb, not optimised thresholds.",
        ],
        "action": ("A quote that is late (over 3 days), has a line 10%+ above its usual price, or has 11+ part lines gets a second look; "
                   "two of the three means the office manager signs it off."),
    })
    adds = lr["p_value"] is not None and lr["p_value"] >= ALPHA
    rec["headline"] = (f"Risks add up: {pct(raw_cmp['b']['win_rate'])} with none of the three, {pct(raw_cmp['a']['win_rate'])} with all three; "
                       f"{pct(two_plus)} of quotes carry two or more.")
    rec["narrative"] = (
        f"Quotes sent within 3 days, at the part's usual price and with up to 10 part lines win {pct(raw_cmp['b']['win_rate'])}; quotes that are late, have a line "
        f"10% or more above its usual price and have 11+ lines win {pct(raw_cmp['a']['win_rate'])}. "
        + ("Each risk costs about the same whether or not the others are present, so fixing any one of them helps on its own. "
           if adds else "The risks make each other worse when they come together. ")
        + f"Like for like (same product line, account and office): {pct(ctl_cmp['b']['win_rate'])} with no risk and {pct(ctl_cmp['a']['win_rate'])} with all three. "
        f"{pct(two_plus)} of quotes carry two or more risks."
    )
    verdict = judge(raw_cmp["p_value"], lower(raw_cmp["a"], raw_cmp["b"]), lr_joint["p_value"], lower(ctl_cmp["a"], ctl_cmp["b"]))
    return finish(rec, verdict, "Looks true")


def h13(c: Ctx, m: dict, rec: dict) -> dict:
    dq = c.dq
    nc = dq[dq.service_package != COMP]
    pk = dq.groupby("service_package")["won"].mean()
    raw_cmp = compare(side("GSD Compressors", dq[dq.service_package == COMP], "won"), side(f"Best package ({pk.idxmax()})", dq[dq.service_package == pk.idxmax()], "won"))
    pnc = nc.groupby("service_package")["won"].mean()
    z_cmp = compare(side(f"Lowest of the other three ({pnc.idxmin()})", nc[nc.service_package == pnc.idxmin()], "won"),
                    side(f"Highest of the other three ({pnc.idxmax()})", nc[nc.service_package == pnc.idxmax()], "won"))
    ctest = chi2_test(nc, "service_package", "won")
    ctl_cmp = {**z_cmp, "p_value": ctest["p_value"]}
    terms = {lvl: m["main"].term(f"C(service_package, Treatment('GSD Spare Parts'))[T.{lvl}]") for lvl in ["GSD Spare Parts Express", "GSD Service Package", COMP]}
    lo, hi = r4(pnc.min()), r4(pnc.max())
    rec.update({
        "claim": "How the offer is packaged (spare parts, express, service package) changes the outcome.",
        "grain": "clean_quotes (decided)",
        "grain_reason": "The package is set per quote.",
        "population": f"{num(len(dq))} decided quotes.",
        "raw": {"title": "Spread across all four packages", **raw_cmp},
        "controlled": {"title": "Spread across the three packages other than Compressors", **ctl_cmp, "p_value_test": ctest["p_value"],
                        "method": "Chi-square across the three non-compressor packages (the p-value shown); the two-proportion z-test of lowest vs highest is kept in the statistics. Package terms in the quote-level logit (reference GSD Spare Parts) as a cross-check."},
        "chart": {
            "raw": {"title": "Quote win rate by package (all)", "bars": bucket_table(dq, "service_package", "won", PKG_ORDER)},
            "controlled": {"title": "Quote win rate by package, Compressors removed", "bars": bucket_table(nc, "service_package", "won", PKG_ORDER[:3])},
        },
        "stats": {"raw_test": chi2_test(dq, "service_package", "won"), "controlled_test": ctest,
                  "lowest_vs_highest_other_z_test": {k: z_cmp.get(k) for k in ("test", "gap_pp", "z", "p_value")},
                  "other_packages_min_rate": lo, "other_packages_max_rate": hi, "logit_package_terms": terms},
        "breakdowns": {"a_label": "", "b_label": "", "service_package": seg_rate(dq, "service_package", "won"), "plant": seg_rate(nc, "plant", "won")},
        "cannot_say": [
            "Package is not assigned at random: the office and the customer's request decide it, so this is not an A/B test of packaging.",
        ],
        "action": "Keep offering whichever package the customer asks for; changing the package will not change the win rate. Compressors are handled under H11.",
    })
    rec["headline"] = f"Only the Compressor package wins less; the other three win the same ({pct(lo)}–{pct(hi)})."
    rec["narrative"] = (
        f"Across all four packages, win rates range from {pct(raw_cmp['a']['win_rate'])} (Compressors) to {pct(raw_cmp['b']['win_rate'])}, which makes packaging look important. "
        f"The whole spread comes from Compressors (H11). Spare Parts, Spare Parts Express and Service Package all win between {pct(lo)} and {pct(hi)}, "
        f"a difference that could easily be chance ({p_label(ctest['p_value'])})."
    )
    verdict = judge(raw_cmp["p_value"], lower(raw_cmp["a"], raw_cmp["b"]), ctest["p_value"], lower(z_cmp["a"], z_cmp["b"]))
    return finish(rec, verdict, "Looks true")


def h14(c: Ctx, m: dict, rec: dict) -> dict:
    dp = c.dp
    order = ["In stock (qty > 0)", "Listed, zero stock", "Not in stock table"]
    raw_cmp = compare(side("Not in stock table (bought-in)", dp[dp.stock_status == order[2]], "won"), side("In stock (qty > 0)", dp[dp.stock_status == order[0]], "won"))
    nc = dp[dp.service_package != COMP]
    ctl_cmp = compare(side("Not in stock table (non-compressor)", nc[nc.stock_status == order[2]], "won"), side("In stock (non-compressor)", nc[nc.stock_status == order[0]], "won"))
    t = m["line_stock"].term("C(stock_status, Treatment('In stock (qty > 0)'))[T.Not in stock table]")
    rec.update({
        "claim": "Parts we must buy in (not stocked) lose more than stocked parts.",
        "grain": "clean_part_lines (decided) joined to stock on material_number + plant",
        "grain_reason": "Stock is held per part and sales office; charges are excluded from the join.",
        "population": f"{num(len(dp))} decided part lines.",
        "raw": {"title": "Stock status today (snapshot)", **raw_cmp},
        "controlled": {"title": "Same comparison outside Compressors", **ctl_cmp, "odds_ratio_model": t["odds_ratio"], "p_value_model": t["p_value"],
                        "method": "Line-level logit with stock status, same-part price premium, product line and office (quote-clustered errors)."},
        "chart": {
            "raw": {"title": "Line win rate by stock status (2026-11-15 snapshot)", "bars": bucket_table(dp, "stock_status", "won", order)},
            "controlled": {"title": "Same, outside Compressors", "bars": bucket_table(nc, "stock_status", "won", order)},
        },
        "stats": {
            "snapshot_date": c.data.hygiene["stock"]["snapshot_dates"][0],
            "raw_test": chi2_test(dp, "stock_status", "won"),
            "logit_not_in_table_vs_in_stock": t,
            "share_lines_in_stock": r4((dp.stock_status == order[0]).mean()),
        },
        "breakdowns": breakdowns(dp, dp.stock_status == order[0], dp.stock_status == order[2], "won", "In stock", "Not in stock table"),
        "cannot_say": [
            f"stock.csv is a single snapshot from {c.data.hygiene['stock']['snapshot_dates'][0]}, taken after every quote was decided. It shows stock today, not stock on the day we quoted.",
            "Winning an order can itself empty or refill the shelf, so the direction of cause is unclear.",
        ],
        "action": "Ask Sales Ops for a monthly stock snapshot per part and office. Nothing changes in quoting yet.",
    })
    rec["headline"] = f"Cannot test: stocked parts win {pct(raw_cmp['b']['win_rate'])} vs {pct(raw_cmp['a']['win_rate'])}, but the stock file shows stock today, not on the day we quoted."
    rec["narrative"] = (
        f"Lines for parts in stock today win {pct(raw_cmp['b']['win_rate'])}; parts not in the stock table win {pct(raw_cmp['a']['win_rate'])}, a {ppt(raw_cmp['gap_pp'])} gap. "
        f"The stock file is one snapshot from {c.data.hygiene['stock']['snapshot_dates'][0]}, after all these quotes were decided, so it cannot show whether the part "
        f"was on the shelf when we quoted. Treat the gap as a reason to collect stock history, not as proof."
    )
    return finish(rec, CANNOT, "Looks true")


def h15(c: Ctx, m: dict, rec: dict) -> dict:
    lost_q = c.q[c.q.outcome == "Lost"]
    lr = lost_q["loss_reason"].fillna("(blank)").value_counts()
    lr_share = (lr / len(lost_q)).round(4)
    lost_lines = c.p[c.p.outcome == "Lost"]
    rj = lost_lines["rejection_reason"].fillna("(no code)").value_counts()
    rj_share = (rj / len(lost_lines)).round(4)
    deliv_q = r4(lr_share.get("Delivery time or location", 0))
    y2 = r4(rj_share.get("Y2 Delivery time too long", 0))
    dq = c.dq
    exp_cmp = compare(side("GSD Spare Parts Express", dq[dq.service_package == "GSD Spare Parts Express"], "won"), side("GSD Spare Parts (standard)", dq[dq.service_package == "GSD Spare Parts"], "won"))
    rec.update({
        "claim": "Long delivery times lose quotes.",
        "grain": "Not testable directly: no quoted lead-time column. Proxies at quote and line level.",
        "grain_reason": "The export has no promised delivery date or lead time on the quote.",
        "population": f"{num(len(lost_q))} Closed Lost quotes; {num(len(lost_lines))} part lines on them.",
        "raw": {"title": "How often 'delivery' is given as the loss reason",
                "a": {"label": "Lost quotes with Salesforce reason 'Delivery time or location'", "n": int(lr.get("Delivery time or location", 0)), "win_rate": deliv_q},
                "b": {"label": "Lost part lines with SAP code 'Y2 Delivery time too long'", "n": int(rj.get("Y2 Delivery time too long", 0)), "win_rate": y2},
                "gap_pp": None, "metric": "share"},
        "controlled": {"title": "Indirect proxy: does the express product line win more?", **exp_cmp,
                        "method": "Spare Parts Express promises faster delivery than standard Spare Parts; if speed of delivery decided outcomes, Express should win clearly more."},
        "chart": {
            "raw": {"title": "Closed Lost quotes by Salesforce loss reason (share)", "unit": "share",
                    "bars": [{"label": str(k), "n": int(lr[k]), "win_rate": float(v)} for k, v in lr_share.items()]},
            "controlled": {"title": "Lost part lines by SAP rejection code (share)", "unit": "share",
                           "bars": [{"label": str(k), "n": int(rj[k]), "win_rate": float(v)} for k, v in rj_share.items()]},
        },
        "stats": {
            "lead_time_field_present": False,
            "loss_reason_delivery_share": deliv_q,
            "rejection_y2_share_lost_part_lines": y2,
            "loss_reason_shares": {str(k): float(v) for k, v in lr_share.items()},
            "rejection_shares_lost_part_lines": {str(k): float(v) for k, v in rj_share.items()},
            "express_vs_standard": exp_cmp,
        },
        "breakdowns": {"a_label": "", "b_label": "", "service_package": seg_rate(lost_q.assign(d=(lost_q.loss_reason == "Delivery time or location").astype(int)), "service_package", "d"),
                       "plant": seg_rate(lost_q.assign(d=(lost_q.loss_reason == "Delivery time or location").astype(int)), "plant", "d")},
        "cannot_say": [
            "No quoted lead time or promised delivery date exists in the export, so delivery speed cannot be linked to outcomes.",
            "Loss reasons are picked by the salesperson after the fact, so they record what the salesperson believes, not what the customer said; half of them are blank or 'not defined'.",
        ],
        "action": "From Monday, write the promised delivery date on every quote, and ask Sales Ops to include it in the export.",
    })
    rec["headline"] = f"Cannot test: no lead-time data. Delivery is the stated reason on {pct(deliv_q)} of lost quotes."
    rec["narrative"] = (
        f"The export has no quoted lead time, so this belief cannot be tested. The available proxies are weak: 'Delivery time or location' is the Salesforce loss reason "
        f"on {pct(deliv_q)} of Closed Lost quotes, and SAP code Y2 'Delivery time too long' sits on {pct(y2)} of lost part lines. The express product line wins "
        f"{pct(exp_cmp['a']['win_rate'])} against {pct(exp_cmp['b']['win_rate'])} for standard spare parts, which does not suggest delivery speed decides many deals."
    )
    return finish(rec, CANNOT, "Cannot test")


def h16(c: Ctx, m: dict, rec: dict) -> dict:
    q = c.q
    oc = q["outcome"].value_counts()
    closed_non_won = int(oc.get("Abandoned", 0) + oc.get("Lost", 0))
    abandoned = int(oc.get("Abandoned", 0))
    lost = q[q.outcome == "Lost"]
    lr = lost["loss_reason"].fillna("(blank)")
    expired = int((lr == "Expired").sum())
    budget = int((lr == "Budget quote (no purchase made)").sum())
    undefined = int(lr.isin(["Reason not defined in Salesforce", "(blank)"]).sum())
    blank = int((lr == "(blank)").sum())
    ab_status = q[q.outcome == "Abandoned"]["opportunity_status"].value_counts().to_dict()
    wr_incl = r4(oc.get("Won", 0) / (oc.get("Won", 0) + oc.get("Lost", 0) + abandoned))
    funnel = [
        {"label": "Won", "n": int(oc.get("Won", 0))},
        {"label": "Closed Lost", "n": int(oc.get("Lost", 0))},
        {"label": "Abandoned (no decision)", "n": abandoned},
        {"label": "Still open", "n": int(oc.get("Open", 0))},
    ]
    soft = expired + budget
    rec.update({
        "claim": "A large part of what is recorded as 'lost' was never a real purchase decision.",
        "grain": "clean_quotes (all 15,000)",
        "grain_reason": "Status and loss reason are quote-level fields.",
        "population": f"{num(len(q))} quotes: {num(oc.get('Won', 0))} won, {num(oc.get('Lost', 0))} Closed Lost, {num(abandoned)} abandoned, {num(oc.get('Open', 0))} open.",
        "raw": {"title": "Closed quotes that never reached a decision",
                "a": {"label": "Abandoned (Inactive, closed Quote Follow-up, Cancelled)", "n": abandoned, "win_rate": r4(abandoned / closed_non_won)},
                "b": {"label": "Closed Lost that are Expired or Budget quotes", "n": soft, "win_rate": r4(soft / len(lost))},
                "gap_pp": None, "metric": "share"},
        "controlled": {"title": "Closed Lost quotes with no usable reason",
                       "a": {"label": "No reason defined (blank or 'not defined')", "n": undefined, "win_rate": r4(undefined / len(lost))},
                       "b": {"label": "Expired", "n": expired, "win_rate": r4(expired / len(lost))},
                       "gap_pp": None, "metric": "share",
                       "method": "Descriptive: Salesforce loss_reason on Closed Lost quotes."},
        "chart": {
            "raw": {"title": "Where 15,000 quotes ended", "unit": "quotes", "bars": [{"label": f["label"], "n": f["n"], "win_rate": r4(f["n"] / len(q))} for f in funnel]},
            "controlled": {"title": "Closed Lost quotes by loss reason (share)", "unit": "share",
                           "bars": [{"label": str(k), "n": int(v), "win_rate": r4(v / len(lost))} for k, v in lr.value_counts().items()]},
        },
        "stats": {
            "quotes": int(len(q)),
            "abandoned": abandoned,
            "abandoned_by_status": {str(k): int(v) for k, v in ab_status.items()},
            "closed_non_won": closed_non_won,
            "abandoned_share_of_closed_non_won": r4(abandoned / closed_non_won),
            "closed_lost": int(len(lost)),
            "expired": expired,
            "expired_share": r4(expired / len(lost)),
            "budget_quote": budget,
            # 6 decimals: 535/7,927 = 6.749%, and r4 (0.0675) would display as 6.8%
            "budget_share": round(budget / len(lost), 6),
            "expired_or_budget_share": r4(soft / len(lost)),
            "no_reason": undefined,
            "no_reason_blank": blank,
            "no_reason_share": r4(undefined / len(lost)),
            "decided_win_rate": c.baseline,
            "win_rate_if_abandoned_counted_as_lost": wr_incl,
            "open": int(oc.get("Open", 0)),
        },
        "breakdowns": {"a_label": "", "b_label": "", "service_package": seg_rate(q[q.outcome.isin(['Lost', 'Abandoned'])].assign(ab=(q.outcome == 'Abandoned').astype(int)), "service_package", "ab"),
                       "plant": seg_rate(q[q.outcome.isin(['Lost', 'Abandoned'])].assign(ab=(q.outcome == 'Abandoned').astype(int)), "plant", "ab")},
        "cannot_say": [
            "Whether an 'Expired' quote was a real purchase that went elsewhere or a price check cannot be told apart.",
            "Loss reasons are optional and filled in after the fact; half of Closed Lost quotes have none.",
        ],
        "action": "Make the loss reason mandatory when closing a quote as Closed Lost, and close stale follow-ups as 'Inactive', not 'Closed Lost'.",
    })
    rec["headline"] = (f"Partly confirmed: {num(abandoned)} quotes ended with no decision and are not counted as losses here; "
                       f"half of Closed Lost have no reason, so the rest cannot be judged.")
    rec["narrative"] = (
        f"{num(abandoned)} closed quotes ({pct(abandoned / closed_non_won)} of closed non-won quotes) are Inactive, closed follow-ups or Cancelled: no purchase decision was made. "
        f"Inside Closed Lost, {pct(expired / len(lost))} simply expired and {pct(budget / len(lost))} were budget quotes, together {pct(soft / len(lost))}, and "
        f"{pct(undefined / len(lost))} have no usable reason. Counting abandoned quotes as losses would drop the win rate from {pct(c.baseline)} to {pct(wr_incl)}."
    )
    return finish(rec, PARTLY, "Looks true")


HANDLERS = {"H1": h1, "H2": h2, "H3": h3, "H4": h4, "H5": h5, "H6": h6, "H7": h7, "H8": h8,
            "H9": h9, "H10": h10, "H11": h11, "H12": h12, "H13": h13, "H14": h14, "H15": h15, "H16": h16}


# ---------------------------------------------------------------------------
# assembly
# ---------------------------------------------------------------------------

def data_traps(h: dict) -> list[dict]:
    d = h["dates"]
    o = h["outcomes"]
    return [
        {"id": "outcomes", "title": "What counts as won or lost", "severity": "critical",
         "what": f"Nine statuses across SAP and Salesforce. {num(o['abandoned'])} closed quotes never reached a decision and {num(o['open'])} are still open.",
         "fix": f"Won = Closed Won, Invoiced, PO Received ({num(o['won'])}). Lost = Closed Lost ({num(o['lost'])}). Win rate = won / (won + lost) = {pct(o['decided_win_rate'], 2)}; abandoned and open quotes are left out. {num(o['won_quotes_with_unconverted_lines'])} won quotes were only partly ordered.",
         "numbers": o},
        {"id": "fanout", "title": "Join fan-out", "severity": "critical",
         "what": f"Joining quote lines to ships and their equipment on the IMO number copies every line about four times: {num(h['fanout']['rows_before'])} lines become {num(h['fanout']['rows_after'])} rows ({h['fanout']['multiplier']}×).",
         "fix": "Equipment joined only on equipment_number (one row per line); ship-level counts summed per IMO before joining quotes. Two tables: one row per quote and one row per part line.",
         "numbers": h["fanout"]},
        {"id": "migration", "title": "SAP migration batch", "severity": "critical",
         "what": f"{num(d['migration_quotes'])} quotes ({num(d['migration_lines'])} lines) carry creation date {d['migration_date']}: valid-to before creation on {num(d['valid_to_before_creation_lines'])} lines, order before creation on {num(d['order_before_creation_lines'])}, turnarounds up to {d['max_turnaround_days_all']} days. All turnarounds over 30 days come from this date.",
         "fix": f"Flagged and left out of every speed and time analysis; {d['order_after_extract_lines']} lines with an order date after the {d['extract_date']} extract also flagged.",
         "numbers": d},
        {"id": "charges", "title": "Charges posing as parts", "severity": "high",
         "what": f"FREIGHT, HANDLING and DOC appear as materials on {num(h['charges']['charge_lines'])} lines.",
         "fix": f"Flagged as charges and left out of part counts, pricing and stock; {num(h['stock']['part_materials_found_in_stock_table'])} of {num(h['stock']['materials_incl_charges_quoted'])} quoted materials then match stock.",
         "numbers": {**h["charges"], **{k: h["stock"][k] for k in ("part_materials_found_in_stock_table", "materials_incl_charges_quoted")}}},
        {"id": "customers", "title": "Customer name variants", "severity": "high",
         "what": f"{h['customers']['raw_name_variants']} spellings of {h['customers']['master_records']} SAP customers (upper case, 'LIMITED.' vs 'Ltd.', 'AS' vs 'A/S').",
         "fix": f"Resolved by rules to one name per SAP customer; {h['customers']['ambiguous_strings']} ambiguous name resolved per quote from the ship's manager ({h['customers']['ambiguous_quotes_reassigned_by_vessel_manager']} of {h['customers']['ambiguous_quotes']} quotes reassigned).",
         "numbers": h["customers"]},
        {"id": "duplicates", "title": "Duplicate lines", "severity": "medium",
         "what": f"{h['duplicates']['exact_duplicate_rows']} exact duplicate lines (same quote and line number).",
         "fix": f"Dropped: {num(h['duplicates']['rows_before'])} → {num(h['duplicates']['rows_after'])} lines.",
         "numbers": h["duplicates"]},
        {"id": "net_value", "title": "Missing line values", "severity": "medium",
         "what": f"{num(h['net_value']['missing_raw_rows'])} lines have no net value ({num(h['net_value']['missing_after_dedup'])} after de-duplication).",
         "fix": "Recomputed as quantity × net price; the rule reproduces every populated value exactly.",
         "numbers": h["net_value"]},
    ]


def build_playbook(H: dict) -> list[dict]:
    h1s, h3, h6, h11, h4 = H["H1"]["stats"], H["H3"], H["H6"], H["H11"], H["H4"]["stats"]
    groups = [g["group"] for g in h4["below_expectation_groups"]]
    narrow = h11["stats"].get("narrowest_office")
    return [
        {"rank": 1, "lever": "Quote at the part's usual price", "refs": ["H1", "H2", "H9"],
         "do": ("Give every office a list of each part's usual price (the median price we have quoted for that part, across all offices). "
                "Any line more than 10% above it needs a reason before the quote goes out."),
         "evidence": (f"Like for like, a quote at the usual price wins {pct(h1s['like_for_like_quote_at_usual_price'])}; "
                      f"the same quote 10% above it wins {pct(h1s['like_for_like_quote_10pct_above'])}."),
         "owner": "Sales office manager"},
        {"rank": 2, "lever": "Answer within 3 days", "refs": ["H3", "H12"],
         "do": "Each morning, list open requests older than 3 days; anything older than 6 days goes to the office manager.",
         "evidence": f"Quotes answered in 0–3 days win {pct(h3['raw']['b']['win_rate'])}; after 11–30 days, {pct(h3['raw']['a']['win_rate'])}.",
         "owner": "Sales office manager"},
        {"rank": 3, "lever": "Give big quotes an owner", "refs": ["H6", "H8", "H12"],
         "do": "Quotes with 11+ part lines get a named owner and a follow-up call within a week. Try it in one office for a quarter and compare.",
         "evidence": f"1-line quotes win {pct(h6['raw']['b']['win_rate'])}; 11+ lines win {pct(h6['raw']['a']['win_rate'])}.",
         "owner": "Team lead"},
        {"rank": 4, "lever": "Review the Compressor line", "refs": ["H11", "H5", "H13"],
         "do": ("Do not cut compressor prices across the board. The Compressor product line manager reviews last quarter's lost compressor quotes"
                + (f" and asks office {narrow['segment']}, where the gap is smallest, what it does differently." if narrow else ".")),
         "evidence": f"Compressor quotes win {pct(h11['raw']['a']['win_rate'])} vs {pct(h11['raw']['b']['win_rate'])} for other lines.",
         "owner": "Product line manager, Compressors"},
        {"rank": 5, "lever": "Talk to the customers who rarely order", "refs": ["H4", "H9"],
         "do": ("Go through these customer groups with their key account managers: " + "; ".join(groups).rstrip(".") + ". "
                "Are we a price check for them, and should we keep quoting at full effort?"),
         "evidence": f"{h4['accounts_sig_below']} accounts in {h4['customer_groups_on_list']} groups win far less than similar quotes usually do.",
         "owner": "Key account managers"},
        {"rank": 6, "lever": "Fix the data we decide on", "refs": ["H10", "H14", "H15", "H16"],
         "do": "Ask Sales Ops to add the quote owner and promised delivery date to the export, keep a monthly stock snapshot, and make the loss reason mandatory.",
         "evidence": f"{pct(H['H16']['stats']['no_reason_share'])} of Closed Lost quotes have no usable reason; there is no salesperson or delivery-time field.",
         "owner": "Sales operations"},
    ]


# ---------------------------------------------------------------------------
# cards: what a sales manager sees first (plain question, two or four bars).
# Built from the records above, outside the facts, so the narrative cache stays valid.
# ---------------------------------------------------------------------------

def _row(side: dict, label: str) -> dict:
    return {"label": label, "rate": side.get("win_rate"), "n": side.get("n")}


def _strip_like(label: str) -> str:
    return label.replace("Like for like: ", "").replace("every quote ", "").replace("worth ", "").strip()


def build_cards(H: dict) -> None:
    g = lambda hid, view: H[hid][view]  # noqa: E731
    pw = H["H9"]["stats"]["prior_wins_compare"]
    h8c = g("H8", "controlled")
    s16 = H["H16"]["stats"]
    spec = {
        "H1": ("Do we lose because our price is too high?", None,
               [("Part lines, compared with what we usually charge for the same part", "line",
                 [_row(g("H1", "controlled")["b"], "Priced lowest"), _row(g("H1", "controlled")["a"], "Priced highest")])]),
        "H2": ("Is our discount too low?", None,
               [("Part lines, by discount to list price", "line",
                 [_row(g("H2", "raw")["b"], "10%+ below list price"), _row(g("H2", "raw")["a"], "10%+ above list price")])]),
        "H3": ("Do we quote too slowly?", None,
               [("Quotes with a logged request date (43% of quotes), by days to answer", "quote",
                 [_row(g("H3", "raw")["b"], "Answered in 0–3 days"), _row(g("H3", "raw")["a"], "Answered after 11–30 days")])]),
        "H4": ("Do some customers prefer competitors?", None,
               [("The 10 accounts that win far less than expected", "quote",
                 [_row(g("H4", "controlled")["b"], "Similar quotes usually win"), _row(g("H4", "controlled")["a"], "These accounts actually win")])]),
        "H5": ("Are some kinds of parts uncompetitive?", None,
               [("At first sight", "line",
                 [_row(g("H5", "raw")["b"], "All other part families"), _row(g("H5", "raw")["a"], "5 weakest families (all Compressor)")]),
                ("Outside Compressors", "line",
                 [_row(g("H5", "controlled")["a"], "Easy to copy"), _row(g("H5", "controlled")["b"], "Hard to copy")])]),
        "H6": ("Are quotes with many lines harder to win?", None,
               [("Quotes, by number of part lines", "quote",
                 [_row(g("H6", "raw")["b"], "1 part line"), _row(g("H6", "raw")["a"], "11+ part lines")])]),
        "H7": ("Do we lose because we don't offer enough of the portfolio?",
               "What we offer and what the ship still needs. We only see MacGregor equipment already on board.", []),
        "H8": ("Do large quotes win less?", None,
               [("At first sight", "quote",
                 [_row(g("H8", "raw")["b"], "Smallest fifth"), _row(g("H8", "raw")["a"], "Largest fifth")]),
                ("Same number of lines", "quote",
                 [_row(h8c["b"], _strip_like(h8c["b"]["label"]) + " quote"), _row(h8c["a"], _strip_like(h8c["a"]["label"]) + " quote")])]),
        "H9": ("Do existing customer relationships help us win?", None,
               [("Quotes, by earlier wins with the same customer", "quote",
                 [_row(pw["b"], "11+ earlier wins"), _row(pw["a"], "First-time buyers")])]),
        "H10": ("Do some salespeople perform differently?",
                "Who handled each quote. Teams look different at first, but not once similar quotes are compared.", []),
        "H11": ("Are we uncompetitive on certain products?", None,
                [("Quotes, by product line", "quote",
                  [_row(g("H11", "raw")["b"], "All other product lines"), _row(g("H11", "raw")["a"], "Compressors")])]),
        "H12": ("Do risks stack up on the same quote?", None,
                [("Late (over 3 days), 10%+ above usual price, 11+ lines", "quote",
                  [_row(g("H12", "raw")["b"], "None of the three"), _row(g("H12", "raw")["a"], "All three")])]),
        "H13": ("Does the type of package change the outcome?", None,
                [("At first sight", "quote",
                  [_row(g("H13", "raw")["b"], "Spare Parts Express"), _row(g("H13", "raw")["a"], "Compressors")]),
                 ("The other three packages", "quote",
                  [_row(g("H13", "controlled")["b"], "Spare Parts Express"), _row(g("H13", "controlled")["a"], "Spare Parts")])]),
        "H14": ("Do bought-in parts lose more than stocked parts?",
                "Stock on the day we quoted. The only stock file was taken after every quote was decided.", []),
        "H15": ("Do long delivery times lose quotes?", "The promised delivery date. It is not in the export.", []),
        "H16": ("Are many 'lost' quotes really abandoned projects?", None,
                [("Share of quotes", "share",
                  [{"label": "Closed Lost with no reason given", "rate": s16["no_reason_share"], "n": s16["no_reason"]},
                   {"label": "Not won: ended with no decision", "rate": s16["abandoned_share_of_closed_non_won"], "n": s16["abandoned"]}])]),
    }
    for hid, (question, missing, views) in spec.items():
        H[hid]["card"] = {
            "question": question,
            "short": SHORT_NAMES[hid],
            "missing": missing,
            "views": [{"title": t, "unit": u, "rows": rows} for t, u, rows in views],
            "fair_test": _fair_test(H[hid]),
        }


# Two- to four-word names a manager would use, for tiles, links and the overview chart.
SHORT_NAMES = {
    "H1": "Price too high", "H2": "Discount too low", "H3": "Slow answers", "H4": "Customers who prefer rivals",
    "H5": "Easy-to-copy parts", "H6": "Many-line quotes", "H7": "Too little of the portfolio", "H8": "Large quotes",
    "H9": "No relationship yet", "H10": "Some salespeople", "H11": "Weak product lines", "H12": "Risks stacking up",
    "H13": "Package type", "H14": "Bought-in parts", "H15": "Long delivery times", "H16": "Abandoned, not lost",
}

# For the overview chart: how many points less the group sales blame wins, at first sight and like for like.
# "a" is always the blamed group in the comparisons above. H4's first-sight view (lowest vs highest single
# account) is not a fair picture of a belief about groups of customers, so it shows the tested gap twice.
FAIR_TEST_FIRST_FROM_CONTROLLED = {"H4"}


def _fair_test(rec: dict) -> dict | None:
    if rec["tone"] not in ("driver", "myth"):
        return None
    raw, ctl = rec["raw"], rec["controlled"]
    first = ctl if rec["id"] in FAIR_TEST_FIRST_FROM_CONTROLLED else raw
    lower = lambda c: round((c["b"]["win_rate"] - c["a"]["win_rate"]) * 100, 1)  # noqa: E731
    return {
        "first": lower(first), "fair": lower(ctl),
        "first_groups": [first["a"]["label"], first["b"]["label"]],
        "fair_groups": [ctl["a"]["label"], ctl["b"]["label"]],
    }


# ---------------------------------------------------------------------------
# explore: a compact, column-coded copy of the decided quotes, so the page can
# filter and cross-filter live (offline, no server). Simple win rates only:
# whether a pattern is real is decided by the belief tests above.
# ---------------------------------------------------------------------------

def _codes(series: pd.Series, values: list[str], width: int = 1) -> str:
    """One base-36 code per quote, packed into a string (keeps the page small)."""
    idx = {v: i for i, v in enumerate(values)}
    return "".join(np.base_repr(idx[v], 36).rjust(width, "0") for v in series)


def explore_data(c: Ctx, H: dict) -> dict:
    d = c.dq.sort_values("quotation_number").copy()
    plants = sorted(d["plant"].unique())
    plant_names = dict(zip(d["plant"], d["plant_name"]))
    d["office"] = d["plant"]
    d["product"] = d["service_package"]
    d["tier"] = d["account_tier"].map(TIER_NAMES)
    d["year"] = np.where(d["is_migration_batch"], "Date unknown", d["creation_date"].dt.year.astype(str))
    days = ["0–3 days", "4–6 days", "7–10 days", "11–30 days", "Not logged"]
    d["days"] = pd.cut(d["turnaround_days"], [-1, 3, 6, 10, 30], labels=days[:4]).astype(object).fillna(days[4])
    lines = ["1 line", "2–3 lines", "4–10 lines", "11+ lines"]
    d["lines"] = pd.cut(d["n_part_lines"].clip(lower=1), [0, 1, 3, 10, 10_000], labels=lines).astype(str)
    _, edges = pd.qcut(d["total_value_eur"], 5, retbins=True)
    eur = lambda x: f"€{x / 1000:,.0f}k" if x >= 10_000 else f"€{x:,.0f}"  # noqa: E731
    values = ["Smallest fifth"] + [f"Fifth {i}" for i in (2, 3, 4)] + ["Largest fifth"]
    values = [f"{v} ({eur(edges[i])}–{eur(edges[i + 1])})" for i, v in enumerate(values)]
    d["value"] = pd.qcut(d["total_value_eur"], 5, labels=values).astype(str)
    price = ["5%+ below usual", "Within 5% of usual", "5–10% above usual", "10%+ above usual"]
    d["price"] = pd.cut(d["mean_rel_price"], [0, 0.95, 1.05, 1.10, 99], right=False, labels=price).astype(str)
    prior = ["First-time buyer", "1–2 earlier wins", "3–5 earlier wins", "6–10 earlier wins", "11+ earlier wins"]
    d["prior"] = pd.cut(d["prior_wins"], [-1, 0, 2, 5, 10, 10_000], labels=prior).astype(str)
    accounts = sorted(d["customer_master_name"].unique())
    acc_tier = dict(zip(d["customer_master_name"], d["tier"]))
    acc_group = dict(zip(d["customer_master_name"], d["top_parent_account"].fillna(d["customer_master_name"])))
    watch = {r["name"] for r in H["H4"]["stats"]["below_expectation_accounts"]}

    years = sorted(v for v in d["year"].unique() if v != "Date unknown")
    big = H["H8"]["card"]["views"][1]["rows"]
    s9 = H["H9"]["stats"]
    n_timed = int((d["days"] != days[4]).sum())
    # One plain sentence per chart where the simple bars could be misread; every number comes from the tested beliefs.
    notes = {
        "product": "Only the Compressor line wins less; the other three product lines are close to each other, so the package type itself is not the cause.",
        "tier": (f"Not tested as a belief on its own, and partly price: quotes to unclassified customers are on average "
                 f"{s9['unclassified_pct_above_usual_price']:.1f}% above the part's usual price, quotes to Priority accounts "
                 f"{s9['priority_pct_below_usual_price']:.1f}% below it."),
        "year": f"{years[-1]} runs only to the extract date, and open quotes are left out.",
        "price": ("Whole quotes, by their average price against each part's usual price. The belief card counts single part "
                  "lines, so its figures differ."),
        "days": (f"Only {n_timed:,} of {len(d):,} quotes ({n_timed / len(d):.0%}) have the customer's request date logged; "
                 "the speed finding rests on those."),
        "value": (f"Big quotes have more part lines. With the same number of lines, a {big[0]['label']} wins "
                  f"{big[0]['rate']:.1%} and a {big[1]['label']} {big[1]['rate']:.1%}: manage by lines and price, not by value."),
    }
    dims = [
        ("office", "Sales office", [f"{p} · {plant_names[p]}" for p in plants], plants, None),
        ("product", "Product line", [p.replace("GSD ", "") for p in PKG_ORDER], PKG_ORDER, "H11"),
        ("tier", "Account tier", [TIER_NAMES[t] for t in TIER_ORDER], [TIER_NAMES[t] for t in TIER_ORDER], None),
        ("year", "Year created", years + ["Date unknown (Sept 2025 batch)"], years + ["Date unknown"], None),
        ("price", "Average price vs the part's usual price", price, None, "H1"),
        ("days", "Days from request to quote", days, None, "H3"),
        ("lines", "Part lines on the quote", lines, None, "H6"),
        ("value", "Quote value", values, None, "H8"),
        ("prior", "Earlier wins with this customer", prior, None, "H9"),
    ]
    cols, meta = {}, []
    for key, label, labels, raw_values, belief in dims:
        cols[key] = _codes(d[key].astype(str), raw_values or labels)
        meta.append({"key": key, "label": label, "values": labels, "belief": belief, "note": notes.get(key)})
    cols["account"] = _codes(d["customer_master_name"], accounts, width=2)
    cols["won"] = "".join(d["won"].astype(int).astype(str))
    return {
        "note": "Simple win rates for the quotes you select (won ÷ won + lost). They show where to look, not why: whether a pattern is real is decided in the belief cards.",
        "n": int(len(d)),
        "undated": int(d["is_migration_batch"].sum()),
        "no_decision": int(H["H16"]["stats"]["abandoned"]),
        "dims": meta,
        "accounts": [{"name": a, "group": acc_group[a], "tier": acc_tier[a], "watch": a in watch} for a in accounts],
        "cols": cols,
    }


def story_data(c: Ctx) -> dict:
    """Plain counts for the overview charts. Descriptive only: no model, no verdict."""
    q = c.q[c.q["outcome"] != "Open"]
    lost = q[q["outcome"] == "Lost"]
    reason = lost["loss_reason"].fillna("Reason not defined in Salesforce")
    no_reason = int((reason == "Reason not defined in Salesforce").sum())
    counts = {
        "Won": int((q["outcome"] == "Won").sum()),
        "Lost, reason given": int(len(lost) - no_reason),
        "Lost, no reason given": no_reason,
        "No decision (abandoned)": int((q["outcome"] == "Abandoned").sum()),
    }
    total = sum(counts.values())
    # Largest-remainder rounding so the 100 squares add up exactly.
    raw = {k: v * 100 / total for k, v in counts.items()}
    per100 = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - per100[k], reverse=True)[: 100 - sum(per100.values())]:
        per100[k] += 1
    labels = {"Reason not defined in Salesforce": "No reason given", "Expired": "Offer expired", "Price": "Price",
              "Delivery time or location": "Delivery time or place", "Budget quote (no purchase made)": "Budget quote only",
              "Time to quote": "Too slow to quote", "Other reason": "Other"}
    reasons = [{"label": labels.get(k, k), "n": int(v), "share": r4(v / len(lost))} for k, v in reason.value_counts().items()]

    t = c.dq_t.copy()  # decided, request date logged, migration batch excluded
    # Small days are merged so no point rests on fewer than ~100 quotes.
    bins = [(0, 1, "0–1"), (2, 2, "2"), (3, 3, "3"), (4, 4, "4"), (5, 5, "5"), (6, 6, "6"), (7, 8, "7–8"), (9, 10, "9–10"), (11, 10_000, "11+")]
    days = []
    for lo, hi, label in bins:
        g = t[(t["turnaround_days"] >= lo) & (t["turnaround_days"] <= hi)]
        days.append({"label": label, "n": int(len(g)), "rate": r4(g["won"].mean())})

    d = c.dq[~c.dq["is_migration_batch"]].copy()
    d["quarter"] = d["creation_date"].dt.year.astype(str) + " Q" + d["creation_date"].dt.quarter.astype(str)
    quarters = [{"label": k, "n": int(len(g)), "rate": r4(g["won"].mean())} for k, g in d.groupby("quarter")]
    offices = [{"label": n, "code": p, "n": int(len(g)), "rate": r4(g["won"].mean())}
               for (p, n), g in c.dq.groupby(["plant", "plant_name"])]
    offices.sort(key=lambda r: -r["rate"])
    return {
        "outcomes": [{"label": k, "n": v, "per100": per100[k]} for k, v in counts.items()],
        "outcomes_total": total,
        "open_quotes": int((c.q["outcome"] == "Open").sum()),
        "lost_total": int(len(lost)),
        "loss_reasons": reasons,
        "days": days,
        "days_n": int(len(t)),
        "quarters": quarters,
        "quarters_excluded": int(c.dq["is_migration_batch"].sum()),
        "offices": offices,
    }


# Charts drawn at part-line grain (the rest are quote grain).
LINE_GRAIN_CHARTS = {
    ("H1", "raw"), ("H1", "controlled"), ("H2", "raw"), ("H2", "controlled"),
    ("H5", "raw"), ("H5", "controlled"), ("H11", "controlled"), ("H14", "raw"), ("H14", "controlled"),
}


def annotate_charts(hyps: list[dict], quote_base: float, line_base: float) -> None:
    """Make every chart self-describing for the UI: unit, grain and the matching baseline."""
    for h in hyps:
        for view in ("raw", "controlled"):
            ch = h["chart"][view]
            unit = ch.get("unit") or "win_rate"
            ch["unit"] = unit
            ch["grain"] = "line" if (h["id"], view) in LINE_GRAIN_CHARTS else "quote"
            if unit in ("win_rate", "win_rate_vs_expected"):
                ch["baseline"] = line_base if ch["grain"] == "line" else quote_base
                ch["baseline_label"] = ("Part-line" if ch["grain"] == "line" else "Quote") + " baseline"


def facts_for(rec: dict) -> dict:
    keep = {k: rec[k] for k in ("id", "business_title", "verdict", "raw_verdict", "claim", "population", "cannot_say", "action")}
    keep["raw"] = rec["raw"]
    keep["controlled"] = {k: v for k, v in rec["controlled"].items()}
    keep["stats"] = {k: v for k, v in rec["stats"].items() if not isinstance(v, list)}
    return keep


def apply_narratives(out: dict, cache) -> None:
    """Use the Claude narrative cache where it is fresh and grounded; else keep templates."""
    index = {h["id"]: h for h in out["hypotheses"]}
    for h in out["hypotheses"]:
        h["narrative_source"] = "template"
    if cache is None:
        out["meta"]["narrative_source"] = "Deterministic templates (no fresh Claude narrative cache for these exact numbers)."
        return
    used = 0
    for item in cache.items:
        h = index.get(item.id)
        if h is None:
            continue
        idx = GroundingIndex({k: v for k, v in h.items() if k not in ("headline", "narrative", "action")}, out["meta"])
        bad = idx.ungrounded(item.headline) + idx.ungrounded(item.narrative) + idx.ungrounded(item.action)
        if bad:
            h["narrative_rejected"] = {"reason": "ungrounded numbers", "tokens": bad}
            continue
        h["template_narrative"] = h["narrative"]
        h["headline"], h["narrative"], h["action"] = item.headline, item.narrative, item.action
        h["narrative_source"] = "claude-cache"
        used += 1
    idx_all = GroundingIndex({k: v for k, v in out.items() if k != "executive_summary"})
    if not idx_all.ungrounded(cache.executive_summary):
        out["executive_summary"] = cache.executive_summary
        out["meta"]["executive_summary_source"] = "claude-cache"
    n = len(out["hypotheses"])
    rest = "" if used == n else "; the rest use deterministic templates"
    out["meta"]["narrative_source"] = f"Claude narrative cache ({cache.generated_by}); {used}/{n} items passed the grounding check{rest}."
    out["meta"]["narratives_grounded"] = used


def executive_summary(H: dict, base: float, line_base: float, n_dec: int) -> str:
    counts = pd.Series([h["verdict"] for h in H.values()]).value_counts()
    n = {k: int(counts.get(k, 0)) for k in (CONFIRMED, PARTLY, WRONG_CAUSE, NOT_SUPPORTED, CANNOT)}
    ids = lambda v: ", ".join(h for h, r in H.items() if r["verdict"] == v)
    h1s = H["H1"]["stats"]
    return (
        f"Across {num(n_dec)} decided quotes we win {pct(base)} of quotes ({pct(line_base)} counted per part line). "
        f"Of the {len(H)} beliefs, {n[CONFIRMED]} are confirmed, {n[PARTLY]} partly confirmed, {n[WRONG_CAUSE]} show a real gap with the wrong explanation "
        f"({ids(WRONG_CAUSE)}) and {n[CANNOT]} cannot be tested with this export ({ids(CANNOT)}). "
        f"The clearest patterns: a quote at the part's usual price wins {pct(h1s['like_for_like_quote_at_usual_price'])} against "
        f"{pct(h1s['like_for_like_quote_10pct_above'])} at 10% above it; quotes answered in 0–3 days win {pct(H['H3']['raw']['b']['win_rate'])} against "
        f"{pct(H['H3']['raw']['a']['win_rate'])} after 11–30 days; quotes with many lines win less; and Compressor quotes win "
        f"{pct(H['H11']['raw']['a']['win_rate'])} against {pct(H['H11']['raw']['b']['win_rate'])} for other lines. "
        f"These are patterns in past quotes, not proof that changing one thing will change the result; the suggested trials are how to find out."
    )


def evaluate(data: CleanData | None = None, narrative_cache_override=None) -> dict:
    data = data or build()
    c = Ctx(data)
    models = fit_models(c)
    hyps = pd.read_csv(hypotheses_csv(), encoding="utf-8").set_index("id").to_dict("index")
    H = {}
    for hid, fn in HANDLERS.items():
        H[hid] = fn(c, models, base_record(hid, hyps[hid]))
    build_cards(H)
    order = [f"H{i}" for i in range(1, 17)]
    hyp_list = [H[h] for h in order]
    annotate_charts(hyp_list, c.baseline, c.line_baseline)
    verdict_counts = pd.Series([h["verdict"] for h in hyp_list]).value_counts().to_dict()
    lr_sg = H["H10"]["stats"]["lr_test_sales_group"]
    out = {
        "meta": {
            "title": "Why do we win or lose quotes?",
            "subtitle": "Sixteen sales beliefs tested against the quote export",
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "data_extract_date": "2026-11-15",
            "data_note": "Dummy data made up for the assignment; not MacGregor data.",
            "quotes": int(len(c.q)),
            "decided_quotes": int(len(c.dq)),
            "won_quotes": int(c.dq["won"].sum()),
            "baseline_win_rate": c.baseline,
            "line_baseline_win_rate": c.line_baseline,
            "decided_part_lines": int(len(c.dp)),
            "n_hypotheses": 16,
            "verdict_counts": {str(k): int(v) for k, v in verdict_counts.items()},
            "outcome_definition": "Decided win rate = Won (Closed Won, Invoiced, PO Received) / (Won + Closed Lost). Abandoned and open quotes are excluded from the denominator.",
            "ai_provenance": {
                "part_taxonomy": "Claude sorted the 29 part families by how easy they are to copy; the result is checked against a fixed schema and stored with the code, so every run uses the same list.",
                "customer_entity_map": "The 469 customer name spellings were matched to 240 SAP customers by fixed rules, not by AI; one ambiguous name is settled per quote from the ship's manager.",
                "narratives": "Claude drafted the headlines and explanations. Every number in them was checked automatically against the analysis; text that failed the check was replaced by fixed templates.",
            },
        },
        "pillars": PILLARS,
        "hygiene": data.hygiene,
        "data_traps": data_traps(data.hygiene),
        "hypotheses": hyp_list,
        "models": {
            "main": model_table(models["main"], "Quote-level logit: decided quotes"),
            "time": model_table(models["time"], "Quote-level logit: quotes with request date (migration batch excluded)"),
            "line_price": model_table(models["line_price"], "Line-level logit: decided part lines, quote-clustered SEs"),
            "lr_tests": {
                "sales_group": lr_sg,
                "key_account_manager": H["H10"]["stats"]["lr_test_key_account_manager"],
                "total_value": H["H8"]["stats"]["lr_test_value"],
                "h12_interactions": H["H12"]["stats"]["lr_test_interactions"],
            },
            "pretty_terms": {t["term"]: pretty(t["term"]) for t in models["main"].table() + models["time"].table()},
        },
        "playbook": build_playbook(H),
        "explore": explore_data(c, H),
        "story": story_data(c),
    }
    out["executive_summary"] = executive_summary(H, c.baseline, c.line_baseline, len(c.dq))
    facts = {"baseline": c.baseline, "hypotheses": [facts_for(h) for h in hyp_list]}
    out["meta"]["facts_hash"] = facts_hash(facts)
    cache = narrative_cache_override if narrative_cache_override is not None else load_narrative_cache(out["meta"]["facts_hash"])
    apply_narratives(out, cache)
    out["_facts"] = facts
    usual = c.p.groupby("material_number").agg(
        description=("material_description", "first"), usual_price_eur=("net_price_eur", "median"), lines_quoted=("net_price_eur", "size"))
    out["_usual_price"] = usual.reset_index().sort_values("material_number")
    return out


def write_outputs(out: dict) -> None:
    ensure_dirs()
    payload = {k: v for k, v in out.items() if not k.startswith("_")}
    write_json(OUTPUTS_DIR / "findings.json", payload)
    write_json(OUTPUTS_DIR / "narrative_facts.json", out["_facts"])
    if "_usual_price" in out:
        out["_usual_price"].round({"usual_price_eur": 2}).to_csv(OUTPUTS_DIR / "usual_price_by_part.csv", index=False, encoding="utf-8", lineterminator="\n")
    from .brief import write_brief

    write_brief(payload)


def main() -> None:
    out = evaluate()
    write_outputs(out)
    for h in out["hypotheses"]:
        print(f"{h['id']:>4} | {h['verdict']:<18} | {h['business_title']:<45} | {h['headline']}")
    print("narratives:", out["meta"]["narrative_source"])


if __name__ == "__main__":
    main()
