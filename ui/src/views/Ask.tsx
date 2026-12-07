import { useCallback, useEffect, useRef, useState } from "react";
import { LogoTile } from "@/components/Header";
import { IconArrow, IconCheck, IconClose, ToneIcon } from "@/components/icons";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { F } from "@/data";
import { api, forgetCode, hasQueued, newId, takeQueued, unlock, useLocked, useServer } from "@/lib/server";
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
type Msg = { role: "user"; text: string } | { role: "assistant"; turn: Turn };

interface Chat {
  id: string;
  title: string;
  updated: number;
  msgs: Msg[];
}

const STORE = "qa-ask-chats-v1";
const MAX_CHATS = 30;

/** Conversations live in this browser (localStorage); each one is its own session on the server. */
function loadChats(): Chat[] {
  try {
    const raw = JSON.parse(localStorage.getItem(STORE) ?? "[]");
    return Array.isArray(raw) ? raw.filter((c) => c && typeof c.id === "string" && Array.isArray(c.msgs)) : [];
  } catch {
    return [];
  }
}

function saveChats(chats: Chat[]) {
  try {
    localStorage.setItem(STORE, JSON.stringify(chats.slice(0, MAX_CHATS)));
  } catch {
    /* storage full or blocked: the chat still works, it just is not remembered */
  }
}

// The open conversation survives a visit to another tab.
let openChatId: string = newId();

const ERROR_TURN: Turn = {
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
};

function when(t: number): string {
  const d = new Date(t);
  const today = new Date();
  if (d.toDateString() === today.toDateString()) return d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

export function Ask({ onOpen, onExplore }: { onOpen: (id: string) => void; onExplore: (code: string) => void }) {
  const [conn, health] = useServer();
  const [chats, setChats] = useState<Chat[]>(loadChats);
  const [activeId, setActiveId] = useState(() => (hasQueued() ? (openChatId = newId()) : openChatId));
  const [busy, setBusy] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  openChatId = activeId;

  const msgs = chats.find((c) => c.id === activeId)?.msgs ?? [];

  useEffect(() => saveChats(chats), [chats]);
  useEffect(() => {
    if (msgs.length) endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [msgs.length, busy]);

  const push = useCallback((id: string, msg: Msg) => {
    setChats((all) => {
      const have = all.find((c) => c.id === id);
      const title = have?.title ?? (msg.role === "user" ? msg.text.slice(0, 70) : "Conversation");
      const chat: Chat = { id, title, updated: Date.now(), msgs: [...(have?.msgs ?? []), msg] };
      return [chat, ...all.filter((c) => c.id !== id)].slice(0, MAX_CHATS);
    });
  }, []);

  const ask = useCallback(
    async (text: string) => {
      const q = text.trim();
      if (!q || busy) return;
      const id = activeId;
      push(id, { role: "user", text: q });
      setBusy(true);
      try {
        const r = await api("api/chat", { session_id: id, message: q });
        if (r.status === 401) {
          // the code changed on the server: ask for it again
          forgetCode();
          push(id, { role: "assistant", turn: { ...ERROR_TURN, answer: LOCKED_TEXT, reason: "access_code" } });
          return;
        }
        const turn = (await r.json()) as Turn;
        if (!turn || typeof turn.answer !== "string") throw new Error("bad response");
        push(id, { role: "assistant", turn });
      } catch {
        push(id, { role: "assistant", turn: ERROR_TURN });
      } finally {
        setBusy(false);
      }
    },
    [busy, activeId, push],
  );

  // A question sent over from Explore starts its own chat as soon as the server is ready.
  useEffect(() => {
    if (conn !== "ready") return;
    const q = takeQueued();
    if (q) void ask(q);
  }, [conn, ask]);

  const newChat = useCallback(() => {
    if (busy) return;
    setActiveId(newId());
    setShowHistory(false);
    window.scrollTo({ top: 0 });
  }, [busy]);

  const openChat = useCallback(
    (id: string) => {
      if (busy) return;
      setActiveId(id);
      setShowHistory(false);
    },
    [busy],
  );

  const removeChat = useCallback(
    (id: string) => {
      setChats((all) => all.filter((c) => c.id !== id));
      if (id === activeId) setActiveId(newId());
    },
    [activeId],
  );

  const maxChars = health?.limits.max_chars ?? 600;
  const locked = useLocked(health);
  const empty = msgs.length === 0;

  if (conn === "offline" || conn === "down") return <Offline down={conn === "down"} />;

  const history = (
    <History chats={chats} activeId={activeId} busy={busy} onNew={newChat} onOpen={openChat} onRemove={removeChat} />
  );

  return (
    <section className={`flex gap-8 pt-6 sm:pt-10 ${empty ? "hero-glow relative" : ""}`} data-testid="ask-view">
      {chats.length > 0 && <aside className="sticky top-24 hidden max-h-[calc(100vh-8rem)] w-[230px] shrink-0 self-start overflow-y-auto lg:block">{history}</aside>}

      <div className="mx-auto flex min-w-0 max-w-[860px] flex-1 flex-col">
        {chats.length > 0 && (
          <div className="mb-4 flex items-center justify-end gap-2 lg:hidden">
            <Button variant="outline" size="sm" onClick={() => setShowHistory((s) => !s)} aria-expanded={showHistory}>
              History
            </Button>
            {!empty && (
              <Button variant="outline" size="sm" onClick={newChat} disabled={busy}>
                New chat
              </Button>
            )}
          </div>
        )}
        {showHistory && <div className="mb-6 rounded-3xl border border-line bg-card p-3 lg:hidden">{history}</div>}

        {empty ? (
          <div className="flex min-h-[60vh] flex-col items-center justify-center text-center">
            <LogoTile size={44} />
            <h1 className="mt-5 text-[34px] leading-tight font-bold text-navy sm:text-[44px]">
              Ask the <span className="text-grad">audit</span>
            </h1>
            <p className="mt-3 max-w-[560px] text-[16px] leading-relaxed text-ink-2">
              Plain questions about the {F.meta.n_hypotheses} beliefs and the quotes behind them. Every number in an answer is looked up by
              code and checked against the analysis before you see it.
            </p>
            <div className="mt-8 w-full max-w-[680px]">
              {locked ? <AccessGate /> : <Composer key={activeId} onSend={ask} busy={busy || conn !== "ready"} maxChars={maxChars} autoFocus big />}
            </div>
          </div>
        ) : (
          <>
            <ol className="flex flex-col gap-6 pb-10" aria-live="polite">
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
            <div className="sticky bottom-0 z-20 -mx-2 bg-gradient-to-t from-canvas via-canvas/95 to-transparent px-2 pt-8 pb-5">
              {locked ? <AccessGate /> : <Composer key={activeId} onSend={ask} busy={busy} maxChars={maxChars} />}
            </div>
          </>
        )}
      </div>
    </section>
  );
}

function History({
  chats,
  activeId,
  busy,
  onNew,
  onOpen,
  onRemove,
}: {
  chats: Chat[];
  activeId: string;
  busy: boolean;
  onNew: () => void;
  onOpen: (id: string) => void;
  onRemove: (id: string) => void;
}) {
  return (
    <nav aria-label="Conversations" data-testid="ask-history">
      <Button variant="outline" className="w-full justify-start" onClick={onNew} disabled={busy} data-testid="ask-new-chat">
        <span aria-hidden="true">+</span> New chat
      </Button>
      <p className="mt-5 mb-2 px-3 font-mono text-[11px] tracking-[0.06em] text-ink-3 uppercase">Recent</p>
      <ul className="flex flex-col gap-0.5">
        {chats.map((c) => (
          <li key={c.id} className="group relative">
            <button
              type="button"
              onClick={() => onOpen(c.id)}
              disabled={busy}
              aria-current={c.id === activeId ? "true" : undefined}
              className={`w-full cursor-pointer rounded-xl py-2 pr-8 pl-3 text-left transition-colors disabled:cursor-default ${
                c.id === activeId ? "bg-card-2 text-ink" : "text-ink-2 hover:bg-card hover:text-ink"
              }`}
            >
              <span className="block truncate text-[13.5px]">{c.title}</span>
              <span className="block font-mono text-[11px] text-ink-3">{when(c.updated)}</span>
            </button>
            <button
              type="button"
              onClick={() => onRemove(c.id)}
              aria-label={`Delete conversation: ${c.title}`}
              className="absolute top-2 right-1.5 hidden h-6 w-6 cursor-pointer items-center justify-center rounded-full text-ink-3 group-hover:flex hover:bg-wash hover:text-ink focus-visible:flex"
            >
              <IconClose width={12} height={12} />
            </button>
          </li>
        ))}
      </ul>
    </nav>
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
      className={`grad-ring rounded-full p-[1.5px] ${busy ? "is-busy" : ""}`}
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

const LOCKED_TEXT = "This demo needs the access code from the email. Enter it below; the browser remembers it.";

/** Hosted demo: the AI runs behind an access code that came with the link. Asked once, then kept in this browser. */
function AccessGate() {
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  return (
    <form
      className="rounded-3xl border border-line bg-card p-5 text-left"
      data-testid="access-gate"
      onSubmit={async (e) => {
        e.preventDefault();
        setChecking(true);
        setError(await unlock(code));
        setChecking(false);
      }}
    >
      <p className="text-[14.5px] leading-relaxed text-ink-2">
        The AI in this demo is behind an access code: it is in the email with the link. The report itself is open.
      </p>
      <div className="mt-3 flex gap-2">
        <input
          value={code}
          onChange={(e) => setCode(e.target.value.slice(0, 64))}
          placeholder="Access code"
          aria-label="Access code"
          data-testid="access-code"
          autoComplete="off"
          spellCheck={false}
          className="h-11 min-w-0 flex-1 rounded-full border border-line bg-canvas px-5 font-mono text-[15px] text-ink outline-none placeholder:text-ink-3 focus:border-steel"
        />
        <Button type="submit" disabled={checking || !code.trim()} data-testid="access-unlock" className="h-11 px-5">
          {checking ? "Checking…" : "Unlock"}
        </Button>
      </div>
      {error && (
        <p className="mt-2 text-[13.5px] text-cargo-ink" role="alert" data-testid="access-error">
          {error}
        </p>
      )}
    </form>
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
          ? "The server is running, but it has no language model yet. Everything else in the report works."
          : "The assistant needs a small local server; this copy of the report was opened as a file, so everything else works but the chat is off."}
      </p>
      <div className="mt-6 rounded-3xl border border-line bg-card p-5 text-left">
        {down ? (
          <>
            <p className="text-[14px] text-ink-2">Give it a model, then restart the server:</p>
            <ol className="mt-2 list-decimal space-y-1.5 pl-5 text-[13.5px] leading-relaxed text-ink-2">
              <li>
                Copy <code className="font-mono">.env.example</code> to <code className="font-mono">.env</code> and paste a free Groq key
                (console.groq.com/keys) after <code className="font-mono">GROQ_API_KEY=</code>, or
              </li>
              <li>
                install Ollama and run <code className="font-mono">ollama pull gpt-oss:20b</code> (everything stays on this computer).
              </li>
            </ol>
          </>
        ) : (
          <>
            <p className="text-[14px] text-ink-2">Start it from the project folder:</p>
            <pre className="mt-2 overflow-x-auto rounded-xl bg-canvas px-4 py-3 font-mono text-[13px] text-ink">python run_pipeline.py --skip-ui --serve --open</pre>
            <p className="mt-3 text-[13px] leading-relaxed text-ink-3">
              It needs a model: a free Groq key in <code className="font-mono">.env</code> (see <code className="font-mono">.env.example</code>) or a
              local Ollama model (<code className="font-mono">QA_CHAT_PROVIDER=ollama</code> keeps every question on this computer).
            </p>
          </>
        )}
      </div>
    </section>
  );
}
