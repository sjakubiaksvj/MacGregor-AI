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
