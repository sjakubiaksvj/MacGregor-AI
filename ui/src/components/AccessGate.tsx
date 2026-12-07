import { useState } from "react";
import { Button } from "@/components/ui/button";
import { unlock } from "@/lib/server";

/**
 * Access-code form for the hosted demo. The code is checked once and kept in this browser, so unlocking it here turns on
 * the AI in Ask the audit and in Explore at the same time. `compact` is the one-line version under Explore's search box.
 */
export function AccessGate({ compact = false }: { compact?: boolean }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  return (
    <form
      className={compact ? "mt-3 rounded-2xl border border-line bg-card px-4 py-3 text-left" : "rounded-3xl border border-line bg-card p-5 text-left"}
      data-testid="access-gate"
      onSubmit={async (e) => {
        e.preventDefault();
        setChecking(true);
        setError(await unlock(code));
        setChecking(false);
      }}
    >
      <p className={compact ? "text-[13px] leading-relaxed text-ink-2" : "text-[14.5px] leading-relaxed text-ink-2"}>
        {compact
          ? "AI search is behind the access code from the email. Enter it once to turn it on here and in Ask the audit."
          : "The AI in this demo is behind an access code: it is in the email with the link. The report itself is open."}
      </p>
      <div className={compact ? "mt-2 flex gap-2" : "mt-3 flex gap-2"}>
        <input
          value={code}
          onChange={(e) => setCode(e.target.value.slice(0, 64))}
          placeholder="Access code"
          aria-label="Access code"
          data-testid="access-code"
          autoComplete="off"
          spellCheck={false}
          className={`${compact ? "h-9 text-[14px]" : "h-11 text-[15px]"} min-w-0 flex-1 rounded-full border border-line bg-canvas px-5 font-mono text-ink outline-none placeholder:text-ink-3 focus:border-steel`}
        />
        <Button type="submit" disabled={checking || !code.trim()} data-testid="access-unlock" className={compact ? "h-9 px-4" : "h-11 px-5"}>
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
