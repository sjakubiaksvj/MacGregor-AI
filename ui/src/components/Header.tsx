import type { View } from "@/components/CommandMenu";
import { useEffect, useState } from "react";
import { IconAnchor, IconSearch, IconSpark } from "@/components/icons";
import { Button } from "@/components/ui/button";
import { type InstallState, installOrOpen, installState } from "@/lib/desktop";

/** "Install as app" inside Claude, when the Claude desktop app offers it; nothing in a plain browser. */
function InstallApp() {
  const [state, setState] = useState<InstallState>("unavailable");
  useEffect(() => {
    let live = true;
    installState().then((s) => live && setState(s));
    return () => {
      live = false;
    };
  }, []);
  if (state === "unavailable") return null;
  return (
    <Button
      variant="outline"
      size="sm"
      data-testid="install-app"
      onClick={() =>
        installOrOpen(state)
          .then(() => installState().then(setState))
          .catch(() => undefined)
      }
    >
      <IconAnchor width={14} height={14} />
      {state === "installed" ? "Open the app" : "Add to desktop"}
    </Button>
  );
}

const SECTIONS: Array<{ id: string; label: string }> = [
  { id: "outcomes", label: "Outcomes" },
  { id: "charts", label: "Charts" },
  { id: "beliefs", label: "Beliefs" },
  { id: "try", label: "Try it" },
  { id: "trust", label: "Trust" },
];

const VIEW_NAME: Partial<Record<View, string>> = { explore: "Explore", playbook: "What to do", data: "How we checked the data", ask: "Ask the audit" };

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);

/** The logo: a white anchor on the Quote Audit gradient tile. */
export function LogoTile({ size = 30 }: { size?: number }) {
  return (
    <span className="flex shrink-0 items-center justify-center rounded-[9px] bg-white" style={{ width: size, height: size }} aria-hidden="true">
      <IconAnchor width={size * 0.62} height={size * 0.62} className="text-[#0c2338]" strokeWidth={2.2} />
    </span>
  );
}

export function Header({
  view,
  onView,
  onSection,
  onSearch,
}: {
  view: View;
  onView: (v: View) => void;
  onSection: (id: string) => void;
  onSearch: () => void;
}) {
  const sub = VIEW_NAME[view];
  return (
    <header className="sticky top-0 z-30 border-b border-line/70 bg-canvas/85 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-[1240px] items-center gap-4 px-5 sm:px-8">
        <button type="button" onClick={() => onView("findings")} className="flex shrink-0 cursor-pointer items-center gap-2.5" data-testid="home">
          <LogoTile />
          <span className="text-[17px] leading-none font-bold tracking-tight text-navy">Quote Audit</span>
        </button>
        {sub && (
          <span className="hidden items-center gap-2 text-[14px] text-ink-3 sm:flex">
            <span aria-hidden="true">/</span>
            <span className="font-medium text-ink-2">{sub}</span>
          </span>
        )}
        <nav className="ml-4 hidden items-center gap-1 lg:flex" aria-label="Sections">
          {SECTIONS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => onSection(t.id)}
              data-testid={`nav-${t.id}`}
              className="cursor-pointer rounded-full px-3.5 py-1.5 text-[14px] font-medium text-ink-2 transition-colors hover:bg-card-2 hover:text-ink"
            >
              {t.label}
            </button>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <InstallApp />
          <Button variant="outline" size="sm" onClick={onSearch} aria-label="Search (Ctrl+K)" data-testid="open-search">
            <IconSearch />
            <kbd className="hidden font-mono text-[11px] text-ink-3 sm:inline">{isMac ? "⌘K" : "Ctrl K"}</kbd>
          </Button>
          <button
            type="button"
            onClick={() => onView("ask")}
            data-testid="tab-ask"
            aria-current={view === "ask" ? "page" : undefined}
            className="grad-ring hidden shrink-0 cursor-pointer rounded-full p-[1.5px] sm:inline-flex"
          >
            <span className="flex h-[29px] items-center gap-1.5 rounded-full bg-canvas px-3.5 text-[13px] font-semibold text-ink transition-colors hover:bg-card-2">
              <IconSpark className="text-sand" />
              Ask the audit
            </span>
          </button>
          <Button
            size="sm"
            onClick={() => onView("explore")}
            data-testid="tab-explore"
            aria-current={view === "explore" ? "page" : undefined}
            className="hidden px-4 font-semibold sm:inline-flex"
          >
            Explore quotes
          </Button>
        </div>
      </div>

      <div className="relative lg:hidden">
        <nav className="flex items-center gap-1 overflow-x-auto px-4 pb-2 pr-10" aria-label="Sections (compact)">
          {SECTIONS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => onSection(t.id)}
              className="shrink-0 cursor-pointer rounded-full border border-line px-3 py-1 text-[13px] text-ink-2"
            >
              {t.label}
            </button>
          ))}
          <button
            type="button"
            onClick={() => onView("explore")}
            className="shrink-0 cursor-pointer rounded-full bg-navy px-3 py-1 text-[13px] font-semibold text-canvas sm:hidden"
          >
            Explore
          </button>
          <button
            type="button"
            onClick={() => onView("ask")}
            className="grad-ring shrink-0 cursor-pointer rounded-full p-[1.5px] sm:hidden"
          >
            <span className="flex items-center gap-1 rounded-full bg-canvas px-3 py-[3px] text-[13px] font-semibold text-ink">
              <IconSpark width={12} height={12} className="text-sand" />
              Ask
            </span>
          </button>
        </nav>
        <span className="pointer-events-none absolute inset-y-0 right-0 w-10 bg-gradient-to-l from-canvas to-transparent" aria-hidden="true" />
      </div>
    </header>
  );
}
