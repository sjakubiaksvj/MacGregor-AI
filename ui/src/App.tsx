import { useCallback, useEffect, useRef, useState } from "react";
import { BeliefDrawer } from "@/components/BeliefDrawer";
import { CommandMenu, type View } from "@/components/CommandMenu";
import { Header } from "@/components/Header";
import { Splash } from "@/components/Splash";
import { HYP } from "@/data";
import { setAppIcon } from "@/lib/desktop";
import { isFilterCode } from "@/lib/explore";
import { DataTrust } from "@/views/DataTrust";
import { Explore } from "@/views/Explore";
import { Findings, scrollToSection } from "@/views/Findings";
import { Playbook } from "@/views/Playbook";
import { Ask } from "@/views/Ask";
import { queueQuestion } from "@/lib/server";

// Routing is useState + location.hash only: no History API, which Safari blocks on file://.
// Hashes are plain names (#playbook, #findings-H5) so they also survive inside a Claude artifact.
// Explore adds its filters as one more letters-and-digits segment (#explore-a7b3, #explore-a7b3-H5).
const VIEWS: View[] = ["findings", "explore", "playbook", "data", "ask"];

function parseHash(): { view: View; open: string | null; code: string } {
  const parts = window.location.hash.replace(/^#\/?/, "").split(/[-/]/).filter(Boolean);
  if (parts.length === 1 && HYP[parts[0]]) return { view: "findings", open: parts[0], code: "" };
  const view = (VIEWS as string[]).includes(parts[0] ?? "") ? (parts[0] as View) : "findings";
  const rest = parts.slice(1);
  const code = view === "explore" && rest[0] && !HYP[rest[0]] && isFilterCode(rest[0]) ? (rest.shift() ?? "") : "";
  const open = rest[0] && HYP[rest[0]] ? rest[0] : null;
  return { view, open, code };
}

function setHash(view: View, open: string | null, code = "") {
  const next = `#${view}${code ? `-${code}` : ""}${open ? `-${open}` : ""}`;
  if (window.location.hash !== next) window.location.hash = next;
}

export default function App() {
  const [route, setRoute] = useState(parseHash);
  const [searchOpen, setSearchOpen] = useState(false);
  // The last Explore filters, so leaving the tab and coming back keeps them.
  const exploreCode = useRef(route.code);
  if (route.view === "explore") exploreCode.current = route.code;

  useEffect(() => {
    setAppIcon();
  }, []);

  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const goView = useCallback((v: View) => {
    setHash(v, null, v === "explore" ? exploreCode.current : "");
    window.scrollTo({ top: 0 });
  }, []);
  const openBelief = useCallback((id: string) => setHash(route.view, id, route.code), [route.view, route.code]);
  const closeBelief = useCallback(() => setHash(route.view, null, route.code), [route.view, route.code]);
  const setExploreCode = useCallback((code: string) => setHash("explore", route.open, code), [route.open]);

  const goSection = useCallback((id: string) => {
    setHash("findings", null);
    window.setTimeout(() => scrollToSection(id), 60);
  }, []);
  const goGroup = useCallback(() => goSection("beliefs"), [goSection]);

  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:bg-card focus:px-3 focus:py-2">
        Skip to content
      </a>
      <Header view={route.view} onView={goView} onSection={goSection} onSearch={() => setSearchOpen(true)} />
      <main id="main" className="mx-auto max-w-[1240px] px-5 sm:px-8">
        <div key={route.view} className="view-enter">
          {route.view === "findings" && <Findings onOpen={openBelief} onPlaybook={() => goView("playbook")} onExplore={() => goView("explore")} onData={() => goView("data")} />}
          {route.view === "explore" && <Explore onOpen={openBelief} code={route.code} onCode={setExploreCode} onAskChat={(q) => { queueQuestion(q); goView("ask"); }} />}
          {route.view === "playbook" && <Playbook onOpen={openBelief} />}
          {route.view === "data" && <DataTrust />}
          {route.view === "ask" && <Ask onOpen={openBelief} onExplore={(code) => setHash("explore", null, code)} />}
        </div>
      </main>
      <div className="h-24" aria-hidden="true" />

      <Splash />
      <BeliefDrawer id={route.open} onClose={closeBelief} onOpen={openBelief} />
      <CommandMenu
        open={searchOpen}
        onOpenChange={setSearchOpen}
        onBelief={openBelief}
        onView={goView}
        onGroup={goGroup}
      />
    </div>
  );
}
