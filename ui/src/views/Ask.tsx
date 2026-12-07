import { useCallback, useEffect, useRef, useState } from "react";
import { LogoTile } from "@/components/Header";
import { IconArrow, IconCheck, ToneIcon } from "@/components/icons";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { F } from "@/data";
import type { Tone } from "@/types";

/**
 * Ask the audit: a chat over the findings, served by the local Python server (`python run_pipeline.py --serve`).
 * Opened from file:// the page has no server, so this view explains how to start it; the rest of the report is unchanged.
 * The server keeps the conversation; the page sends only a session id and the new question.
 */

interface BeliefRef {
  id: string;
  title: string;
  verdict: string;
  tone: Tone;
  headline: string;
}
interface ExploreRef {
  code: string;
  selection: string;
  quotes: number;
  win_rate_pct: number | null;
}
interface Turn {
  answer: string;
  beliefs: BeliefRef[];
  explore: ExploreRef | null;
  follow_ups: string[];
  status: "answered" | "fallback" | "blocked" | "error";
  reason: string;
  provider: string;
  model: string;
  latency_ms: number;
  trace_id: string | null;
  trace_url?: string | null;
}
interface Health {
  ok: boolean;
  providers: Array<{ name: string; model: string }>;
  local_only: boolean;
  tracing: boolean;
  limits: { max_chars: number; per_session: number; window_minutes: number };
}
type Msg = { role: "user"; text: string } | { role: "assistant"; turn: Turn };
type Conn = "checking" | "ready" | "offline" | "down";

const EXAMPLES = [
  "Do we really lose on price?",
  "Czy szybkość odpowiedzi ma znaczenie?",
  "Win rate for compressors in the Americas in 2025?",
  "Can I trust this data?",
];

// Kept outside the component so the conversation survives a visit to another tab (the server keeps it too).
let savedMsgs: Msg[] = [];

function sessionId(): string {
  const key = "qa-ask-session";
  try {
    const have = sessionStorage.getItem(key);
    if (have) return have;
    const made = Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");
    sessionStorage.setItem(key, made);
    return made;
  } catch {
    return `s${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`;
  }
}

function useConnection(): [Conn, Health | null] {
  const [conn, setConn] = useState<Conn>(location.protocol.startsWith("http") ? "checking" : "offline");
  const [health, setHealth] = useState<Health | null>(null);
  useEffect(() => {
    if (!location.protocol.startsWith("http")) return;
    let live = true;
    fetch("api/health", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then((h: Health) => {
        if (!live) return;
        setHealth(h);
        setConn(h.ok ? "ready" : "down");
      })
      .catch(() => live && setConn("offline"));
    return () => {
      live = false;
    };
  }, []);
  return [conn, health];
}

export function Ask({ onOpen, onExplore }: { onOpen: (id: string) => void; onExplore: (code: string) => void }) {
  const [conn, health] = useConnection();
  const [msgs, setMsgs] = useState<Msg[]>(savedMsgs);
  savedMsgs = msgs;
  const [busy, setBusy] = useState(false);
  const sid = useRef(sessionId());
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (msgs.length) endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [msgs, busy]);

  const ask = useCallback(
    async (text: string) => {
      const q = text.trim();
      if (!q || busy) return;
      setMsgs((m) => [...m, { role: "user", text: q }]);
      setBusy(true);
      try {
        const r = await fetch("api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: sid.current, message: q }),
        });
        const turn = (await r.json()) as Turn;
        if (!turn || typeof turn.answer !== "string") throw new Error("bad response");
        setMsgs((m) => [...m, { role: "assistant", turn }]);
      } catch {
        setMsgs((m) => [
          ...m,
          {
            role: "assistant",
            turn: {
              answer: "The assistant did not answer. Check that the local server is still running.",
              beliefs: [],
              explore: null,
              follow_ups: [],
              status: "error",
              reason: "network",
              provider: "",
              model: "",
              latency_ms: 0,
              trace_id: null,
            },
          },
        ]);
      } finally {
        setBusy(false);
      }
    },
    [busy],
  );

  const maxChars = health?.limits.max_chars ?? 600;
  const empty = msgs.length === 0;

  if (conn === "offline" || conn === "down") return <Offline down={conn === "down"} />;

  return (
    <section className="mx-auto max-w-[860px] pt-8 sm:pt-14" data-testid="ask-view">
      {empty ? (
        <div className="hero-glow relative flex min-h-[58vh] flex-col items-center justify-center text-center">
          <LogoTile size={44} />
          <h1 className="mt-5 text-[34px] leading-tight font-bold text-navy sm:text-[44px]">
            Ask the <span className="text-grad">audit</span>
          </h1>
          <p className="mt-3 max-w-[560px] text-[16px] leading-relaxed text-ink-2">
            Plain questions about the {F.meta.n_hypotheses} beliefs and the quotes behind them. Every number in an answer is looked up by
            code and checked against the analysis before you see it.
          </p>
          <div className="mt-8 w-full max-w-[680px]">
            <Composer onSend={ask} busy={busy || conn !== "ready"} maxChars={maxChars} autoFocus big />
          </div>
          <div className="mt-5 flex max-w-[680px] flex-wrap justify-center gap-2">
            {EXAMPLES.map((e) => (
              <button
                key={e}
                type="button"
                onClick={() => ask(e)}
                disabled={busy || conn !== "ready"}
                className="cursor-pointer rounded-full border border-line bg-card px-3.5 py-1.5 text-[13.5px] text-ink-2 transition-colors hover:border-line-strong hover:text-ink disabled:opacity-50"
              >
                {e}
              </button>
            ))}
          </div>
          <Meta health={health} conn={conn} />
        </div>
      ) : (
        <>
          <ol className="flex flex-col gap-6 pb-40" aria-live="polite">
            {msgs.map((m, i) =>
              m.role === "user" ? (
                <li key={i} className="flex justify-end">
                  <p className="max-w-[78%] rounded-3xl rounded-br-lg bg-card-2 px-4 py-2.5 text-[15px] leading-relaxed text-ink">{m.text}</p>
                </li>
              ) : (
                <li key={i}>
                  <Answer turn={m.turn} onOpen={onOpen} onExplore={onExplore} onAsk={ask} busy={busy} />
                </li>
              ),
            )}
            {busy && (
              <li className="flex items-center gap-3 text-[14px] text-ink-3" data-testid="ask-busy">
                <LogoTile size={26} />
                <span className="ask-dots">Looking it up</span>
              </li>
            )}
          </ol>
          <div ref={endRef} />
          <div className="fixed inset-x-0 bottom-0 z-20 bg-gradient-to-t from-canvas via-canvas/95 to-transparent pt-10 pb-5">
            <div className="mx-auto max-w-[860px] px-5 sm:px-8">
              <Composer onSend={ask} busy={busy} maxChars={maxChars} />
              <Meta health={health} conn={conn} compact />
            </div>
          </div>
        </>
      )}
    </section>
  );
}

function Composer({ onSend, busy, maxChars, autoFocus, big }: { onSend: (t: string) => void; busy: boolean; maxChars: number; autoFocus?: boolean; big?: boolean }) {
  const [text, setText] = useState("");
  const send = () => {
    if (!text.trim() || busy) return;
    onSend(text);
    setText("");
  };
  return (
    <form
      className="bg-grad rounded-full p-[1.5px]"
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
    >
      <div className="flex items-center gap-2 rounded-full bg-card pr-2 pl-5">
        <input
          value={text}
          onChange={(e) => setText(e.target.value.slice(0, maxChars))}
          placeholder="Ask about prices, speed, customers, compressors…"
          aria-label="Your question"
          data-testid="ask-input"
          autoFocus={autoFocus}
          maxLength={maxChars}
          className={`min-w-0 flex-1 bg-transparent text-ink outline-none placeholder:text-ink-3 ${big ? "h-14 text-[17px]" : "h-12 text-[15px]"}`}
        />
        {text.length > maxChars * 0.8 && <span className="font-mono text-[11px] text-ink-3">{maxChars - text.length}</span>}
        <Button type="submit" disabled={busy || !text.trim()} aria-label="Ask" data-testid="ask-send" className={big ? "h-10 px-5" : "h-9 px-4"}>
          Ask
          <IconArrow />
        </Button>
      </div>
    </form>
  );
}

const STATUS: Record<Turn["status"], string> = {
  answered: "Every number checked against the analysis",
  fallback: "Safe answer: the model's draft failed the checks, so this is the tested result as the report states it",
  blocked: "Stopped by a guard rail before reaching the model",
  error: "No answer",
};

function Answer({ turn, onOpen, onExplore, onAsk, busy }: { turn: Turn; onOpen: (id: string) => void; onExplore: (c: string) => void; onAsk: (t: string) => void; busy: boolean }) {
  return (
    <div className="flex gap-3" data-testid={`ask-answer-${turn.status}`}>
      <div className="pt-1">
        <LogoTile size={26} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="rounded-3xl rounded-tl-lg border border-line bg-card p-5">
          <p className="text-[15.5px] leading-relaxed whitespace-pre-line text-ink">{turn.answer}</p>

          {turn.beliefs.length > 0 && (
            <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
              {turn.beliefs.map((b) => (
                <button
                  key={b.id}
                  type="button"
                  onClick={() => onOpen(b.id)}
                  data-testid={`ask-belief-${b.id}`}
                  className="group cursor-pointer rounded-2xl border border-line bg-canvas/40 p-3.5 text-left transition-colors hover:border-line-strong hover:bg-wash"
                >
                  <div className="flex items-center justify-between gap-2">
                    <Badge tone={b.tone}>
                      <ToneIcon tone={b.tone} />
                      {b.verdict}
                    </Badge>
                    <span className="font-mono text-[11px] text-ink-3">Ref · {b.id}</span>
                  </div>
                  <p className="mt-2 text-[14px] font-semibold text-navy">{b.title}</p>
                  <p className="mt-1 line-clamp-2 text-[13px] leading-snug text-ink-2">{b.headline}</p>
                  <span className="mt-2 inline-flex items-center gap-1 text-[12.5px] font-medium text-steel group-hover:underline">
                    Full analysis <IconArrow width={12} height={12} />
                  </span>
                </button>
              ))}
            </div>
          )}

          {turn.explore && (
            <Button variant="outline" size="sm" className="mt-4 h-auto max-w-full py-1.5 whitespace-normal" onClick={() => onExplore(turn.explore!.code)} data-testid="ask-explore">
              <span className="text-left">
                Open in Explore: {turn.explore.selection}
                <span className="text-ink-3">
                  {" "}
                  · {turn.explore.quotes.toLocaleString("en-US")} quotes
                  {turn.explore.win_rate_pct != null ? `, ${turn.explore.win_rate_pct.toFixed(1)}% won` : ""}
                </span>
              </span>
              <IconArrow />
            </Button>
          )}
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 px-2 text-[12px] text-ink-3">
          <span className={`inline-flex items-center gap-1 ${turn.status === "answered" ? "text-forest" : turn.status === "fallback" ? "text-sand" : ""}`}>
            {turn.status === "answered" && <IconCheck width={12} height={12} />}
            {STATUS[turn.status]}
          </span>
          {turn.model && (
            <span className="font-mono">
              {turn.provider} · {turn.model.replace(/^openai\//, "")} · {(turn.latency_ms / 1000).toFixed(1)} s
            </span>
          )}
          {turn.trace_url && /^https?:\/\//.test(turn.trace_url) && (
            <a href={turn.trace_url} target="_blank" rel="noreferrer noopener" className="font-mono text-steel hover:underline" data-testid="ask-trace">
              trace ↗
            </a>
          )}
        </div>

        {turn.follow_ups.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2 px-1">
            {turn.follow_ups.map((f) => (
              <button
                key={f}
                type="button"
                disabled={busy}
                onClick={() => onAsk(f)}
                className="cursor-pointer rounded-full border border-line px-3 py-1 text-[13px] text-ink-2 transition-colors hover:border-line-strong hover:text-ink disabled:opacity-50"
              >
                {f}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function Meta({ health, conn, compact }: { health: Health | null; conn: Conn; compact?: boolean }) {
  if (conn === "checking") return <p className="mt-6 text-[12.5px] text-ink-3">Connecting to the assistant…</p>;
  if (!health) return null;
  const model = health.providers[0];
  return (
    <p className={`${compact ? "mt-2 text-center" : "mt-8"} text-[12px] leading-relaxed text-ink-3`}>
      {model ? `${model.model.replace(/^openai\//, "")} on ${model.name === "groq" ? "Groq" : "this computer (Ollama)"}` : ""}
      {health.providers.length > 1 ? ", local fallback" : ""}
      {" · "}
      {health.limits.per_session} questions per {health.limits.window_minutes} min
      {health.tracing ? " · traced in Langfuse" : ""}
      {" · "}
      AI can misread a question: the belief cards are the tested result.
    </p>
  );
}

function Offline({ down }: { down: boolean }) {
  return (
    <section className="mx-auto max-w-[680px] pt-16 text-center" data-testid="ask-offline">
      <LogoTile size={44} />
      <h1 className="mt-5 text-[30px] font-bold text-navy">
        Ask the <span className="text-grad">audit</span>
      </h1>
      <p className="mt-3 text-[15.5px] leading-relaxed text-ink-2">
        {down
          ? "The assistant's server is running but has no language model configured."
          : "The assistant needs a small local server; this copy of the report was opened as a file, so everything else works but the chat is off."}
      </p>
      <div className="mt-6 rounded-3xl border border-line bg-card p-5 text-left">
        <p className="text-[14px] text-ink-2">Start it from the project folder:</p>
        <pre className="mt-2 overflow-x-auto rounded-xl bg-canvas px-4 py-3 font-mono text-[13px] text-ink">python run_pipeline.py --serve</pre>
        <p className="mt-3 text-[13px] leading-relaxed text-ink-3">
          It uses Groq when <code className="font-mono">GROQ_API_KEY</code> is set and a local Ollama model otherwise
          (<code className="font-mono">QA_CHAT_PROVIDER=ollama</code> keeps every question on this computer).
        </p>
      </div>
    </section>
  );
}
