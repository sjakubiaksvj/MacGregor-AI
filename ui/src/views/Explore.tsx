import NumberFlow from "@number-flow/react";
import { useEffect, useMemo, useState } from "react";
import { IconArrow, IconSearch, IconSpark } from "@/components/icons";
import { Card } from "@/components/ui/card";
import { VerdictChip } from "@/components/VerdictChip";
import { F, HYP } from "@/data";
import {
  ACCOUNT_DIM,
  ACCOUNTS,
  DIM,
  decodeFilters,
  encodeFilters,
  type Filters,
  MIN_N,
  N,
  parseQuery,
  type Parsed,
  selectionTotals,
  tally,
  tally2,
} from "@/lib/explore";
import { num } from "@/lib/format";
import { api, forgetCode, newId, useLocked, useServer } from "@/lib/server";
import { cn } from "@/lib/utils";

const BASE = F.meta.baseline_win_rate;
const p1 = (x: number) => `${(x * 100).toFixed(1)}%`;
const pts = (x: number) => (Math.abs(x) < 0.0005 ? "±0.0 pts" : `${x >= 0 ? "+" : "−"}${Math.abs(x * 100).toFixed(1)} pts`);
const SHORT: Record<string, string> = {
  office: "Office",
  product: "Product",
  tier: "Tier",
  year: "Year",
  price: "Price",
  days: "Days",
  lines: "Lines",
  value: "Value",
  prior: "Earlier wins",
  account: "Account",
};
const dimOf = (k: string) => (k === "account" ? ACCOUNT_DIM : DIM[k]);

/** Charts in the order a manager would ask: where, what, who, when, then the four things sales blame. */
const DRIVERS = ["price", "days", "lines", "value", "prior", "tier", "year"];
const EXAMPLES = ["Compressors in the Americas", "Big quotes 10% above usual price", "First-time buyers 2026", "Priority accounts in Singapore"];

function toggle(filters: Filters, key: string, i: number): Filters {
  const cur = filters[key] ?? [];
  const next = cur.includes(i) ? cur.filter((x) => x !== i) : [...cur, i].sort((a, b) => a - b);
  const out = { ...filters, [key]: next };
  if (!next.length) delete out[key];
  return out;
}

// ---------------------------------------------------------------------------

/** What the server's AI read in the text (src/chat/filters.py); every value is already checked against the lists. */
interface AiRead {
  status: "ok" | "blocked" | "error";
  reason: string | null;
  refusal: string | null;
  filters: Filters;
  understood: Array<{ dim: string; label: string; values: string[] }>;
  unknown: string[];
  suggestions?: string[];
  trace_url: string | null;
}
const AI_EXAMPLES = ["Big compressor quotes in Asia last year", "Slow quotes for priority accounts in Europe", "Expensive quotes to first-time buyers"];
const SID = newId();
const QUESTION = /\?\s*$|^\s*(why|how|what|should|is|are|do|does|can|czy|dlaczego|jak|co|ile)\b/i;

function AskBox({
  q,
  setQ,
  last,
  ai,
  note,
  aiOn,
  locked,
  busy,
  run,
  onAskChat,
}: {
  q: string;
  setQ: (s: string) => void;
  last: Parsed | null;
  ai: AiRead | null;
  note: string | null;
  aiOn: boolean;
  locked?: boolean;
  busy: boolean;
  run: (text: string) => void;
  onAskChat?: (q: string) => void;
}) {
  const nothing = !!ai && ai.understood.length === 0;
  const examples = ai?.suggestions?.length ? ai.suggestions : aiOn ? AI_EXAMPLES : EXAMPLES;
  const asked = ai ? q.trim() : "";
  const input = (
    <input
      value={q}
      onChange={(e) => setQ(e.target.value)}
      placeholder={aiOn ? "Describe the quotes you want, e.g. “big compressor quotes in Asia last year”" : "Type what you want to see, e.g. “compressors in the Americas 2025”"}
      aria-label="Type what you want to see"
      data-testid="ask-input"
      maxLength={600}
      className="h-11 min-w-0 flex-1 bg-transparent text-[15px] text-ink outline-none placeholder:text-ink-3"
    />
  );
  const submit = (
    <button
      type="submit"
      disabled={busy}
      className="shrink-0 cursor-pointer rounded-xl bg-navy px-3 py-1.5 text-[13px] font-medium text-canvas hover:bg-steel disabled:cursor-default disabled:opacity-60"
    >
      {busy ? "Reading…" : "Show"}
    </button>
  );
  return (
    <div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          run(q);
        }}
        className={aiOn ? `grad-ring rounded-[14px] p-[1.5px] ${busy ? "is-busy" : ""}` : ""}
        data-testid={aiOn ? "explore-ai" : undefined}
      >
        {aiOn ? (
          <div className="flex items-center gap-2 rounded-[12.5px] bg-card px-3">
            <IconSpark className="shrink-0 text-sand" width={16} height={16} />
            {input}
            {submit}
          </div>
        ) : (
          <div className="flex items-center gap-2 rounded-xl border border-line-strong bg-card px-3 focus-within:border-steel">
            <IconSearch className="shrink-0 text-ink-3" />
            {input}
            {submit}
          </div>
        )}
      </form>
      <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[12.5px]">
        {note && (
          <span className="w-full text-cargo-ink" data-testid="ask-note">
            {note}
          </span>
        )}
        {nothing && (
          <span className="w-full text-ink-2" data-testid="ask-nothing">
            Nothing in that matched a filter. You can filter by office (M01–M08 or a region), product line, account tier, year,
            price vs usual, days to quote, lines, quote value, earlier wins or a customer name.
          </span>
        )}
        {nothing && onAskChat && QUESTION.test(asked) && (
          <button
            type="button"
            onClick={() => onAskChat(asked)}
            data-testid="ask-in-chat"
            className="grad-ring cursor-pointer rounded-xl p-[1px]"
          >
            <span className="flex items-center gap-1 rounded-[11px] bg-canvas px-2 py-0.5 text-ink">
              <IconSpark width={11} height={11} className="text-sand" />
              Ask the audit instead: “{asked.length > 60 ? `${asked.slice(0, 57)}…` : asked}”
            </span>
          </button>
        )}
        {ai && !nothing && (
          <span className="flex w-full flex-wrap items-center gap-1.5" data-testid="ask-understood">
            {ai.understood.length > 0 && <span className="text-ink-3">AI read this as:</span>}
            {ai.understood.map((u) => (
              <span key={u.dim} className="rounded-xl bg-steel-soft px-1.5 py-0.5 text-steel">
                {u.dim === "account" ? "Customer" : (SHORT[u.dim] ?? u.label)} = {u.values.length > 3 ? `${u.values.slice(0, 2).join(", ")} +${u.values.length - 2}` : u.values.join(", ")}
              </span>
            ))}
            {ai.unknown.length > 0 && <span className="text-cargo-ink">Not used: {ai.unknown.join(", ")}</span>}

            {ai.trace_url && (
              <a href={ai.trace_url} target="_blank" rel="noreferrer" className="font-mono text-[11px] text-steel hover:underline">
                trace ↗
              </a>
            )}
          </span>
        )}
        {last && (
          <span className="flex w-full flex-wrap items-center gap-1.5" data-testid="ask-understood">
            {(last.understood.length > 0 || last.accountText) && <span className="text-ink-3">Understood:</span>}
            {last.understood.map((u) => (
              <span key={u.dim + u.text} className="rounded-xl bg-steel-soft px-1.5 py-0.5 text-steel">
                {SHORT[u.dim]} = “{u.text}”
              </span>
            ))}
            {last.accountText && <span className="rounded-xl bg-steel-soft px-1.5 py-0.5 text-steel">{last.accountText}</span>}
            {last.unknown.length > 0 && <span className="text-cargo-ink">Not recognised: {last.unknown.join(", ")}</span>}
            {!last.understood.length && !last.unknown.length && !last.accountText && <span className="text-ink-3">Showing all quotes.</span>}
          </span>
        )}
        <span className="text-ink-3">{ai?.suggestions?.length ? "Try instead:" : "Try:"}</span>
        {examples.map((ex) => (
          <button
            key={ex}
            type="button"
            disabled={busy}
            onClick={() => {
              setQ(ex);
              run(ex);
            }}
            className="cursor-pointer rounded-xl border border-line px-1.5 py-0.5 text-ink-2 hover:border-steel hover:text-steel disabled:cursor-default"
          >
            {ex}
          </button>
        ))}
      </div>
      <p className="mt-1 text-[12px] text-ink-3">
        {aiOn
          ? "AI turns your words into the filters below; code checks every value against the lists, and the numbers are never the model's. Typing replaces the filters you clicked."
          : "Typing replaces the filters you clicked. Words are matched to offices, product lines, tiers, years and customer names."}
        {locked && " The AI here turns on with the access code from the email: enter it once in Ask the audit."}
      </p>
    </div>
  );
}

function FilterBar({ filters, setFilters, n, onClear }: { filters: Filters; setFilters: (f: Filters) => void; n: number; onClear: () => void }) {
  const keys = Object.keys(filters);
  return (
    <div className="z-20 -mx-5 border-y border-line bg-canvas/95 px-5 py-2.5 backdrop-blur-[2px] sm:-mx-8 sm:px-8 lg:sticky lg:top-14" data-testid="filter-bar">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[13px] text-ink-2">
          <strong className="font-semibold text-ink" data-testid="selection-n">
            {num(n)}
          </strong>{" "}
          of {num(N)} decided quotes
        </span>
        {keys.length === 0 && (
          <span className="text-[13px] text-ink-3">
            · {num(F.explore.no_decision)} quotes that ended with no decision, and open quotes, are not counted · click any bar, cell or account to filter
          </span>
        )}
        {keys.map((k) => {
          const d = dimOf(k);
          const vals = filters[k].map((i) => d.values[i].split(" (")[0]);
          return (
            <button
              key={k}
              type="button"
              onClick={() => {
                const next = { ...filters };
                delete next[k];
                setFilters(next);
              }}
              aria-label={`Remove filter ${d.label}`}
              className="inline-flex max-w-full cursor-pointer items-center gap-1.5 rounded-xl border border-steel bg-steel-soft px-2 py-1 text-[12.5px] text-navy hover:bg-[#1d3d5c]"
            >
              <span className="text-ink-3">{SHORT[k]}:</span>
              <span className="truncate">{vals.length > 2 ? `${vals.slice(0, 2).join(", ")} +${vals.length - 2}` : vals.join(", ")}</span>
              <span aria-hidden="true" className="text-ink-3">
                ×
              </span>
            </button>
          );
        })}
        {keys.length > 0 && (
          <button type="button" onClick={onClear} className="cursor-pointer text-[13px] font-medium text-steel hover:underline" data-testid="clear-all">
            Clear all
          </button>
        )}
      </div>
    </div>
  );
}

function Kpis({ n, w, filtered, onClear }: { n: number; w: number; filtered: boolean; onClear: () => void }) {
  const rate = n ? w / n : 0;
  const margin = n ? 1.96 * Math.sqrt((rate * (1 - rate)) / n) : 0;
  const few = n < MIN_N;
  const gap = rate - BASE;
  const real = !few && Math.abs(gap) > margin;
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Card className="col-span-2 p-4 sm:p-5">
        <p className="text-[13px] text-ink-3">Win rate in your selection</p>
        <p className="mt-1 flex flex-wrap items-baseline gap-x-3">
          <span className={cn("text-[44px] leading-none font-semibold", few ? "text-fog" : "text-navy")} data-testid="kpi-rate" data-value={n ? p1(rate) : "—"}>
            {n ? <NumberFlow value={Number((rate * 100).toFixed(1))} format={{ minimumFractionDigits: 1, maximumFractionDigits: 1 }} suffix="%" locales="en-US" /> : "—"}
          </span>
          {n > 0 && !filtered && <span className="text-[15px] text-ink-3">all decided quotes · click any bar to compare</span>}
          {n > 0 && filtered && real && (
            <span className={cn("text-[15px] font-medium", gap > 0 ? "text-forest" : "text-cargo-ink")}>
              {pts(gap)} <span className="font-normal text-ink-3">vs {p1(BASE)} for all quotes</span>
            </span>
          )}
          {n > 0 && filtered && !real && <span className="text-[15px] text-ink-3">about the same as all quotes ({p1(BASE)})</span>}
        </p>
        <div className="relative mt-3 h-2.5 bg-wash" aria-hidden="true">
          <div className="h-full bg-steel-chart transition-[width] duration-500" style={{ width: `${rate * 100}%` }} />
          <div className="absolute -top-1 h-[18px] w-[2px] bg-navy" style={{ left: `${BASE * 100}%` }} title="All quotes" />
        </div>
        <p className="mt-2 text-[12.5px] text-ink-3">
          {n === 0 ? (
            <>
              No quotes match these filters.{" "}
              <button type="button" onClick={onClear} className="cursor-pointer font-medium text-steel hover:underline">
                Clear all
              </button>
            </>
          ) : few ? (
            `Only ${n} quotes: too few to read a win rate.`
          ) : (
            `Could be about ${(margin * 100).toFixed(1)} points either way at this size. White mark: all quotes.`
          )}
        </p>
      </Card>
      <Card className="p-4 sm:p-5">
        <p className="text-[13px] text-ink-3">Decided quotes</p>
        <p className="mt-1 text-[30px] leading-none font-semibold text-ink">{num(n)}</p>
        <p className="mt-2 text-[12.5px] text-ink-3">{((n / N) * 100).toFixed(0)}% of all won or lost quotes</p>
      </Card>
      <Card className="p-4 sm:p-5">
        <p className="text-[13px] text-ink-3">Won</p>
        <p className="mt-1 text-[30px] leading-none font-semibold text-ink">{num(w)}</p>
        <p className="mt-2 text-[12.5px] text-ink-3">{num(n - w)} lost</p>
      </Card>
    </div>
  );
}

/** Plain sentences about the biggest gaps in the current selection (simple rates, computed live). */
function StandsOut({ filters, rate, n }: { filters: Filters; rate: number; n: number }) {
  const lines = useMemo(() => {
    if (n < MIN_N * 3) return null;
    const found: Array<{ key: string; i: number; r: number; n: number; gap: number }> = [];
    for (const key of DRIVERS.concat(["office", "product"])) {
      if (filters[key]?.length) continue;
      const d = DIM[key];
      const t = tally(filters, key, d.values.length);
      d.values.forEach((_, i) => {
        if (t.n[i] >= MIN_N * 2) found.push({ key, i, r: t.w[i] / t.n[i], n: t.n[i], gap: t.w[i] / t.n[i] - rate });
      });
    }
    const lo = [...found].sort((a, b) => a.gap - b.gap)[0];
    const hi = [...found].sort((a, b) => b.gap - a.gap)[0];
    // Only gaps larger than the swing expected from the group's size (95%), and at least 3 points.
    const clear = (x: (typeof found)[number] | undefined) =>
      x && Math.abs(x.gap) >= 0.03 && Math.abs(x.gap) > 1.96 * Math.sqrt((rate * (1 - rate)) / x.n);
    return [hi, lo].filter(clear) as typeof found;
  }, [filters, rate, n]);
  if (!lines || !lines.length)
    return (
      <p className="rounded-xl border border-dashed border-line-strong px-4 py-3 text-[13.5px] text-ink-3" data-testid="stands-out">
        {lines === null
          ? `Only ${num(n)} quotes in this selection: too few to point out differences. Remove a filter to see more.`
          : "Nothing in this selection stands out beyond normal swing."}
      </p>
    );
  return (
    <Card className="border-l-[3px] border-l-steel p-4 sm:p-5" data-testid="stands-out">
      <p className="text-[13px] font-medium text-steel">What stands out in this selection</p>
      <ul className="mt-2 space-y-1.5">
        {lines.map((x) => {
          const d = DIM[x.key];
          const h = d.belief ? HYP[d.belief] : null;
          return (
            <li key={x.key + x.i} className="text-[14.5px] leading-6 text-ink">
              <strong className="font-semibold">{d.values[x.i].split(" (")[0]}</strong> ({d.label.toLowerCase()}) wins {p1(x.r)},{" "}
              <span className={x.gap >= 0 ? "text-forest" : "text-cargo-ink"}>{pts(x.gap).replace("pts", "points")}</span> against this selection ({num(x.n)}{" "}
              quotes).
              {h && (
                <span className="text-ink-3">
                  {" "}
                  Tested: “{h.card.question}” <span className="font-medium text-ink-2">{h.verdict}.</span>
                  {h.tone === "myth" && d.note && <> {d.note}</>}
                </span>
              )}
              {!h && d.note && <span className="text-ink-3"> {d.note}</span>}
            </li>
          );
        })}
      </ul>
      <p className="mt-2 text-[12.5px] text-ink-3">Simple win rates. A gap here shows where to look; the belief cards say whether it holds when similar quotes are compared.</p>
    </Card>
  );
}

function DimChart({
  dimKey,
  filters,
  setFilters,
  onOpen,
}: {
  dimKey: string;
  filters: Filters;
  setFilters: (f: Filters) => void;
  onOpen: (id: string) => void;
}) {
  const d = DIM[dimKey];
  const t = useMemo(() => tally(filters, dimKey, d.values.length), [filters, dimKey, d.values.length]);
  const sel = filters[dimKey] ?? [];
  const rates = d.values.map((_, i) => (t.n[i] ? t.w[i] / t.n[i] : 0));
  const max = Math.min(1, Math.max(0.6, ...rates) + 0.05);
  const h = d.belief ? HYP[d.belief] : null;
  return (
    <Card className="flex flex-col" data-testid={`chart-${dimKey}`}>
      <div className="flex-1 p-4 sm:p-5">
        <h3 className="text-[15.5px] leading-snug font-semibold text-ink">{d.label}</h3>
        <p className="mt-0.5 text-[12.5px] text-ink-3">Win rate · white mark = all quotes ({p1(BASE)})</p>
        <ul className="mt-3 space-y-1">
          {d.values.map((v, i) => {
            const few = t.n[i] < MIN_N;
            const on = sel.includes(i);
            const dim = sel.length > 0 && !on;
            return (
              <li key={v}>
                <button
                  type="button"
                  onClick={() => setFilters(toggle(filters, dimKey, i))}
                  aria-pressed={on}
                  title={`${v}: ${num(t.w[i])} won of ${num(t.n[i])}${few ? " (too few to read)" : ""}. Click to ${on ? "remove" : "add"} filter.`}
                  className={cn(
                    "group grid w-full cursor-pointer grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 rounded-xl px-2 py-1.5 text-left transition-colors hover:bg-wash",
                    on && "bg-steel-soft hover:bg-[#1d3d5c]",
                  )}
                >
                  <span className={cn("truncate text-[13px]", dim ? "text-ink-3" : "text-ink-2", on && "font-medium text-navy")}>{v}</span>
                  <span className="text-right whitespace-nowrap">
                    <span className={cn("text-[14px] font-semibold", few || dim ? "text-fog" : "text-ink")}>{t.n[i] ? p1(rates[i]) : "—"}</span>
                    <span className="ml-1.5 inline-block w-[78px] text-[11.5px] text-ink-3">{num(t.n[i])} quotes</span>
                  </span>
                  <span className="relative col-span-2 h-2 bg-wash" aria-hidden="true">
                    <span
                      className={cn(
                        "block h-full rounded-r-md transition-[width] duration-300",
                        few ? "bg-line-strong" : on ? "bg-steel" : dim ? "bg-[#2f5577]" : "bg-steel-chart",
                      )}
                      style={{ width: `${(rates[i] / max) * 100}%` }}
                    />
                    <span className="absolute -top-[3px] h-[14px] w-[2px] bg-navy" style={{ left: `${(BASE / max) * 100}%` }} />
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
        {d.note && (
          <p className={cn("mt-3 text-[12.5px] leading-5", h?.tone === "myth" ? "rounded-xl bg-cargo-soft px-2.5 py-2 text-ink" : "text-ink-3")} data-testid={`note-${dimKey}`}>
            {d.note}
          </p>
        )}
      </div>
      {h && (
        <button
          type="button"
          onClick={() => onOpen(h.id)}
          className="flex w-full cursor-pointer items-center justify-between gap-3 border-t border-line px-4 py-2.5 text-left hover:bg-wash sm:px-5"
          aria-label={`Open the tested answer: ${h.card.question}`}
        >
          <span className="min-w-0">
            <span className="block text-[12.5px] leading-snug text-ink-3">Tested: {h.card.question}</span>
          </span>
          <span className="flex shrink-0 items-center gap-2">
            <VerdictChip h={h} mode="controlled" />
            <IconArrow className="text-steel" />
          </span>
        </button>
      )}
    </Card>
  );
}

/** Office × product line: where we win, as a heat map. Click a cell to filter to it. */
function HeatMap({ filters, setFilters }: { filters: Filters; setFilters: (f: Filters) => void }) {
  const office = DIM.office;
  const product = DIM.product;
  const t = useMemo(() => tally2(filters, "office", "product"), [filters]);
  const cells = Array.from(t.n, (n, j) => (n >= MIN_N ? t.w[j] / n : null)).filter((x): x is number => x !== null);
  const lo = Math.min(...cells, BASE);
  const hi = Math.max(...cells, BASE);
  const shade = (r: number) => {
    const k = hi > lo ? (r - lo) / (hi - lo) : 0.5;
    const mix = (a: number, b: number) => Math.round(a + (b - a) * k);
    return `rgb(${mix(21, 142)}, ${mix(42, 193)}, ${mix(64, 236)})`;
  };
  const selO = filters.office ?? [];
  const selP = filters.product ?? [];
  const pick = (o: number, p: number) => {
    const only = selO.length === 1 && selO[0] === o && selP.length === 1 && selP[0] === p;
    const next: Filters = { ...filters, office: [o], product: [p] };
    if (only) {
      delete next.office;
      delete next.product;
    }
    setFilters(next);
  };
  return (
    <Card className="p-4 sm:p-5" data-testid="heatmap">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-[15.5px] font-semibold text-ink">Where we win: sales office × product line</h3>
        <span className="flex items-center gap-2 text-[12px] text-ink-3">
          {p1(lo)}
          <span className="h-2.5 w-24" style={{ background: `linear-gradient(90deg, ${shade(lo)}, ${shade(hi)})` }} aria-hidden="true" />
          {p1(hi)} won
        </span>
      </div>
      <p className="mt-2 text-[12px] text-ink-3 sm:hidden">Swipe the table sideways to see all four product lines →</p>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full min-w-[560px] border-separate border-spacing-[3px] text-[13px]">
          <thead>
            <tr>
              <th className="w-[170px]" />
              {product.values.map((p) => (
                <th key={p} className="px-1 pb-1 text-left text-[12px] font-medium text-ink-3">
                  {p.replace("GSD ", "")}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {office.values.map((o, oi) => (
              <tr key={o}>
                <th className="pr-2 text-left text-[12.5px] font-normal whitespace-nowrap text-ink-2">{o}</th>
                {product.values.map((p, pi) => {
                  const j = oi * t.nb + pi;
                  const n = t.n[j];
                  const r = n ? t.w[j] / n : 0;
                  const few = n < MIN_N;
                  const on = selO.includes(oi) && selP.includes(pi);
                  const dark = !few && (r - lo) / Math.max(hi - lo, 1e-9) > 0.55;
                  return (
                    <td key={p} className="p-0">
                      <button
                        type="button"
                        onClick={() => n && pick(oi, pi)}
                        disabled={!n}
                        title={`${o} · ${p}: ${num(t.w[j])} won of ${num(n)}${few && n ? " (too few to read)" : ""}`}
                        className={cn(
                          "flex h-11 w-full cursor-pointer flex-col items-start justify-center rounded-md px-2 text-left disabled:cursor-default",
                          on && "outline-2 outline-offset-1 outline-cargo",
                        )}
                        style={{
                          background: !n ? "transparent" : few ? "repeating-linear-gradient(135deg, #132639 0 4px, #0d1b29 4px 8px)" : shade(r),
                        }}
                      >
                        <span className={cn("text-[13.5px] leading-none font-semibold", few ? "text-fog" : dark ? "text-canvas" : "text-ink")}>
                          {!n ? "" : few ? "few" : p1(r)}
                        </span>
                        {n > 0 && <span className={cn("mt-0.5 text-[10.5px] leading-none", dark ? "text-canvas/80" : "text-ink-3")}>{num(n)} quotes</span>}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-[12.5px] text-ink-3">Brighter = higher win rate. Striped cells have fewer than {MIN_N} quotes. Click a cell to look only at it.</p>
    </Card>
  );
}

function Accounts({ filters, setFilters, onOpen }: { filters: Filters; setFilters: (f: Filters) => void; onOpen: (id: string) => void }) {
  const [sort, setSort] = useState<"n" | "rate" | "rateAsc" | "watch">("n");
  const [q, setQ] = useState("");
  const [all, setAll] = useState(false);
  const t = useMemo(() => tally(filters, "account", ACCOUNTS.length), [filters]);
  const sel = filters.account ?? [];
  const rows = ACCOUNTS.map((a, i) => ({ ...a, i, n: t.n[i], w: t.w[i], r: t.n[i] ? t.w[i] / t.n[i] : 0 }))
    .filter((a) => a.n > 0 && (!q || `${a.name} ${a.group}`.toLowerCase().includes(q.toLowerCase())))
    .sort((a, b) =>
      sort === "watch" ? Number(b.watch) - Number(a.watch) || b.n - a.n : sort === "n" ? b.n - a.n : sort === "rate" ? (b.n >= MIN_N ? 1 : 0) - (a.n >= MIN_N ? 1 : 0) || b.r - a.r : (b.n >= MIN_N ? 1 : 0) - (a.n >= MIN_N ? 1 : 0) || a.r - b.r,
    );
  const shown = all ? rows : rows.slice(0, 10);
  const SortBtn = ({ id, label }: { id: typeof sort; label: string }) => (
    <button
      type="button"
      onClick={() => setSort(id)}
      aria-pressed={sort === id}
      className={cn("cursor-pointer rounded-xl px-2 py-1 text-[12.5px]", sort === id ? "bg-navy text-canvas" : "text-ink-2 hover:bg-wash")}
    >
      {label}
    </button>
  );
  return (
    <Card className="p-4 sm:p-5" data-testid="accounts">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-[15.5px] font-semibold text-ink">Accounts in your selection</h3>
          <p className="mt-0.5 text-[12.5px] text-ink-3">
            <span className="mr-1 inline-block h-2 w-2 rounded-full bg-cargo align-middle" />
            Watch list: wins far less than similar quotes would.{" "}
            <button type="button" onClick={() => onOpen("H4")} className="cursor-pointer text-steel hover:underline">
              How we know
            </button>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Find an account"
            aria-label="Find an account"
            className="h-8 w-[170px] rounded-xl border border-line-strong bg-card px-2 text-[13px] outline-none focus:border-steel"
          />
          <span className="flex gap-0.5">
            <SortBtn id="n" label="Most quotes" />
            <SortBtn id="watch" label="Watch list" />
            <SortBtn id="rate" label="Best" />
            <SortBtn id="rateAsc" label="Worst" />
          </span>
        </div>
      </div>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line text-left text-[12px] text-ink-3">
              <th className="py-1.5 pr-2 font-medium">Account</th>
              <th className="hidden py-1.5 pr-2 font-medium sm:table-cell">Tier</th>
              <th className="py-1.5 pr-2 text-right font-medium">Quotes</th>
              <th className="w-[38%] py-1.5 font-medium">Win rate</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((a) => {
              const on = sel.includes(a.i);
              const few = a.n < MIN_N;
              return (
                <tr
                  key={a.i}
                  onClick={() => setFilters(toggle(filters, "account", a.i))}
                  className={cn("cursor-pointer border-b border-line last:border-0 hover:bg-wash", on && "bg-steel-soft")}
                  aria-selected={on}
                >
                  <td className="py-1.5 pr-2">
                    <span className="flex items-center gap-1.5">
                      {a.watch && <span className="inline-block h-2 w-2 shrink-0 rounded-full bg-cargo" title="Watch list: wins far less than similar quotes" />}
                      <span className={cn("truncate", on ? "font-medium text-navy" : "text-ink")}>{a.name}</span>
                    </span>
                    {a.group !== a.name && <span className="block truncate text-[11.5px] text-ink-3">{a.group}</span>}
                  </td>
                  <td className="hidden py-1.5 pr-2 whitespace-nowrap text-ink-2 sm:table-cell">{a.tier}</td>
                  <td className="py-1.5 pr-2 text-right text-ink-2">{num(a.n)}</td>
                  <td className="py-1.5">
                    <span className="flex items-center gap-2">
                      <span className={cn("w-[46px] text-right font-semibold", few ? "text-fog" : "text-ink")}>{p1(a.r)}</span>
                      <span className="relative h-2 flex-1 bg-wash">
                        <span className={cn("block h-full", few ? "bg-line-strong" : "bg-steel-chart")} style={{ width: `${a.r * 100}%` }} />
                        <span className="absolute -top-[3px] h-[14px] w-[2px] bg-navy" style={{ left: `${BASE * 100}%` }} />
                      </span>
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {rows.length > 10 && (
        <button type="button" onClick={() => setAll(!all)} className="mt-2 cursor-pointer text-[13px] font-medium text-steel hover:underline">
          {all ? "Show the top 10" : `Show all ${rows.length} accounts`}
        </button>
      )}
      <p className="mt-2 text-[12.5px] text-ink-3">Grey figures: fewer than {MIN_N} quotes. White line: {p1(BASE)}, all quotes.</p>
    </Card>
  );
}

// ---------------------------------------------------------------------------

export function Explore({
  onOpen,
  code,
  onCode,
  onAskChat,
}: {
  onOpen: (id: string) => void;
  code: string;
  onCode: (code: string) => void;
  onAskChat?: (q: string) => void;
}) {
  // Filters live in the address too, so a manager can bookmark "my office" and Back undoes the last click.
  const [filters, setFiltersState] = useState<Filters>(() => decodeFilters(code));
  useEffect(() => {
    setFiltersState((cur) => (encodeFilters(cur) === code ? cur : decodeFilters(code)));
  }, [code]);
  const setFilters = (f: Filters) => {
    setFiltersState(f);
    onCode(encodeFilters(f));
  };
  const [q, setQ] = useState("");
  const [last, setLast] = useState<Parsed | null>(null);
  const [ai, setAi] = useState<AiRead | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [conn, health] = useServer();
  const locked = useLocked(health);
  const aiOn = conn === "ready" && !locked;
  const matchWords = (text: string) => {
    const p = parseQuery(text);
    setLast(p);
    setFilters(p.filters);
  };
  const run = async (text: string) => {
    setAi(null);
    setLast(null);
    setNote(null);
    if (!aiOn || !text.trim()) return matchWords(text);
    setBusy(true);
    try {
      const r = await api("api/filters", { session_id: SID, text });
      if (r.status === 401) {
        forgetCode();
        setNote("The AI here needs the access code again (enter it in Ask the audit), so the words were matched directly.");
        return matchWords(text);
      }
      const res = (await r.json()) as AiRead;
      if (res.status === "ok") {
        setAi(res);
        setFilters(res.filters);
      } else if (res.status === "blocked" && ["injection", "too_long", "empty"].includes(res.reason ?? "")) {
        setNote(res.refusal);
      } else {
        setNote("The AI could not read that just now, so the words were matched directly.");
        matchWords(text);
      }
    } catch {
      setNote("The AI could not read that just now, so the words were matched directly.");
      matchWords(text);
    } finally {
      setBusy(false);
    }
  };
  const clear = () => {
    setFilters({});
    setQ("");
    setLast(null);
    setAi(null);
    setNote(null);
  };
  const tot = useMemo(() => selectionTotals(filters), [filters]);
  const rate = tot.n ? tot.w / tot.n : 0;
  return (
    <>
      <section className="pt-10 pb-5 sm:pt-12">
        <div className="grid gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:items-end">
          <div>
            <h1 className="font-serif text-[36px] leading-[1.05] font-medium text-navy sm:text-[44px]">Explore your quotes</h1>
            <p className="mt-3 max-w-[52ch] text-[16px] leading-7 text-ink-2">
              Pick your office, product line or customers and every chart below updates. Click any bar to filter by it; click it again to undo.
            </p>
          </div>
          <AskBox q={q} setQ={setQ} last={last} ai={ai} note={note} aiOn={aiOn} locked={conn === "ready" && locked} busy={busy} run={run} onAskChat={onAskChat} />
        </div>
      </section>

      <FilterBar filters={filters} setFilters={setFilters} n={tot.n} onClear={clear} />

      <div className="mt-5 space-y-4">
        <Kpis n={tot.n} w={tot.w} filtered={Object.keys(filters).length > 0} onClear={clear} />
        <StandsOut filters={filters} rate={rate} n={tot.n} />

        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,7fr)_minmax(0,4fr)]">
          <HeatMap filters={filters} setFilters={setFilters} />
          <DimChart dimKey="product" filters={filters} setFilters={setFilters} onOpen={onOpen} />
        </div>

        <h2 className="pt-4 font-serif text-[24px] leading-tight font-medium text-navy">The things sales blame, in your selection</h2>
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:grid-cols-2 xl:grid-cols-3">
          {DRIVERS.map((k) => (
            <DimChart key={k} dimKey={k} filters={filters} setFilters={setFilters} onOpen={onOpen} />
          ))}
          <DimChart dimKey="office" filters={filters} setFilters={setFilters} onOpen={onOpen} />
        </div>

        <Accounts filters={filters} setFilters={setFilters} onOpen={onOpen} />

        <p className="max-w-[80ch] pt-2 text-[13px] leading-6 text-ink-3">
          {F.explore.note} Days to quote are shown only where the customer's request date was logged. The {num(F.explore.undated)} quotes loaded in the
          September 2025 migration batch carry no real dates, so they appear as “Date unknown” and never count towards days to quote.
        </p>
      </div>
    </>
  );
}
