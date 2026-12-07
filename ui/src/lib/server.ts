import { useEffect, useState } from "react";

/**
 * The local Python server (`python run_pipeline.py --serve`) adds the AI features: the Ask view and Explore with AI.
 * Opened from file:// there is no server and the page works exactly as before. One health check is shared by all views.
 */

export interface Health {
  ok: boolean;
  providers: Array<{ name: string; model: string }>;
  local_only: boolean;
  tracing: boolean;
  limits: { max_chars: number; per_session: number; window_minutes: number };
  /** "code": the AI endpoints want the access code sent with the link (hosted demo); "open": no code. */
  access?: "code" | "open";
}
export type Conn = "checking" | "ready" | "offline" | "down";

const served = () => location.protocol.startsWith("http");
let pending: Promise<Health | null> | null = null;

function check(): Promise<Health | null> {
  pending ??= fetch("api/health", { cache: "no-store" })
    .then((r) => (r.ok ? (r.json() as Promise<Health>) : null))
    .catch(() => null);
  return pending;
}

export function useServer(): [Conn, Health | null] {
  const [conn, setConn] = useState<Conn>(served() ? "checking" : "offline");
  const [health, setHealth] = useState<Health | null>(null);
  useEffect(() => {
    if (!served()) return;
    let live = true;
    check().then((h) => {
      if (!live) return;
      setHealth(h);
      setConn(h ? (h.ok ? "ready" : "down") : "offline");
    });
    return () => {
      live = false;
    };
  }, []);
  return [conn, health];
}

export function newId(): string {
  try {
    return Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");
  } catch {
    return `s${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`;
  }
}

// A question handed from Explore to the Ask view ("Ask the audit instead"): Ask opens a new chat and sends it.
let queued: string | null = null;
export const queueQuestion = (q: string) => {
  queued = q.trim() || null;
};
export const hasQueued = () => queued !== null;
export function takeQueued(): string | null {
  const q = queued;
  queued = null;
  return q;
}

// --- Access code (hosted demo) ---------------------------------------------------------------------------------------
// The report is open; the AI endpoints may want a code. It is checked once, kept in this browser and sent as a header.
const CODE_KEY = "qa-access-code-v1";
const codeListeners = new Set<() => void>();

export function accessCode(): string {
  try {
    return localStorage.getItem(CODE_KEY) ?? "";
  } catch {
    return "";
  }
}

function storeCode(code: string) {
  try {
    if (code) localStorage.setItem(CODE_KEY, code);
    else localStorage.removeItem(CODE_KEY);
  } catch {
    /* private mode: the code lasts until the page is closed */
  }
  memoryCode = code;
  codeListeners.forEach((f) => f());
}
let memoryCode = "";
const currentCode = () => accessCode() || memoryCode;

/** POST JSON to an AI endpoint with the access code, if there is one. */
export function api(path: string, body: unknown): Promise<Response> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const code = currentCode();
  if (code) headers["X-Access-Code"] = code;
  return fetch(path, { method: "POST", headers, body: JSON.stringify(body) });
}

/** Check a code with the server and keep it when it is right. Returns null when accepted, else a message. */
export async function unlock(code: string): Promise<string | null> {
  const c = code.trim();
  if (!c) return "Enter the code from the email.";
  try {
    const r = await fetch("api/access", { headers: { "X-Access-Code": c }, cache: "no-store" });
    if (r.ok) {
      storeCode(c);
      return null;
    }
    return r.status === 429 ? "Too many wrong codes. Wait a few minutes and try again." : "That code is not right. Check the email.";
  } catch {
    return "The server did not answer. Try again in a moment.";
  }
}

/** Forget a code the server no longer accepts. */
export const forgetCode = () => storeCode("");

/** True while the server wants a code and this browser has none. */
export function useLocked(health: Health | null): boolean {
  const [, tick] = useState(0);
  useEffect(() => {
    const f = () => tick((n) => n + 1);
    codeListeners.add(f);
    return () => {
      codeListeners.delete(f);
    };
  }, []);
  return health?.access === "code" && !currentCode();
}
