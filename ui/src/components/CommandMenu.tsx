import * as Dialog from "@radix-ui/react-dialog";
import { Command } from "cmdk";
import { IconSearch, ToneIcon } from "@/components/icons";
import { F, GROUPS, PILLAR_TITLE } from "@/data";

export type View = "findings" | "explore" | "playbook" | "data" | "ask";

interface Props {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onBelief: (id: string) => void;
  onView: (v: View) => void;
  onGroup: (groupId: string) => void;
}

const itemCls =
  "flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2 text-[14px] text-ink outline-none aria-disabled:opacity-50";

/** Ctrl+K / Cmd+K palette. Business titles first; refs (H1…H16) and verdicts are searchable keywords. */
export function CommandMenu({ open, onOpenChange, onBelief, onView, onGroup }: Props) {
  const run = (fn: () => void) => {
    onOpenChange(false);
    fn();
  };
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content
          className="fixed top-[12vh] left-1/2 z-50 w-[min(660px,92vw)] -translate-x-1/2 rounded-xl border border-line bg-card outline-none"
          data-testid="command-menu"
        >
          <Dialog.Title className="sr-only">Search the audit</Dialog.Title>
          <Dialog.Description className="sr-only">
            Type a business title, a reference such as H5, a verdict, or a view name.
          </Dialog.Description>
          <Command label="Search the audit" loop>
            <div className="flex items-center gap-2 border-b border-line px-3.5">
              <IconSearch className="text-ink-3" />
              <Command.Input
                autoFocus
                placeholder="Search beliefs, refs (H5), verdicts, views…"
                className="h-12 w-full bg-transparent text-[15px] text-ink outline-none placeholder:text-ink-3"
              />
              <kbd className="rounded-xl border border-line px-1.5 py-0.5 font-mono text-[10.5px] text-ink-3">Esc</kbd>
            </div>
            <Command.List className="max-h-[60vh] overflow-y-auto p-1.5">
              <Command.Empty className="px-3 py-6 text-center text-sm text-ink-3">No match. Try “price”, “H8” or “wrong cause”.</Command.Empty>
              <Command.Group heading="Beliefs">
                {F.hypotheses.map((h) => (
                  <Command.Item
                    key={h.id}
                    value={`${h.card.short} ${h.business_title} ${h.id}`}
                    keywords={[h.ref, h.id, h.verdict, h.card.question, h.belief, PILLAR_TITLE[h.pillar]]}
                    onSelect={() => run(() => onBelief(h.id))}
                    className={itemCls}
                  >
                    <ToneIcon tone={h.tone} className={h.tone === "driver" ? "text-forest" : h.tone === "myth" ? "text-cargo" : "text-fog"} />
                    <span className="min-w-0 flex-1 truncate">{h.card.question}</span>
                    <span className="shrink-0 text-xs text-ink-3">{h.verdict}</span>
                    <span className="w-[56px] shrink-0 text-right font-mono text-[11px] text-ink-3">{h.ref}</span>
                  </Command.Item>
                ))}
              </Command.Group>
              <Command.Group heading="Views">
                <Command.Item value="Overview" keywords={["findings", "beliefs"]} onSelect={() => run(() => onView("findings"))} className={itemCls}>
                  Overview
                </Command.Item>
                <Command.Item value="Ask the audit" keywords={["chat", "assistant", "question", "ai", "zapytaj"]} onSelect={() => run(() => onView("ask"))} className={itemCls}>
                  Ask the audit
                </Command.Item>
                <Command.Item value="Explore your quotes" keywords={["dashboard", "filter", "office", "slicer", "my office", "accounts"]} onSelect={() => run(() => onView("explore"))} className={itemCls}>
                  Explore your quotes
                </Command.Item>
                <Command.Item value="What to do" keywords={["actions", "levers", "playbook"]} onSelect={() => run(() => onView("playbook"))} className={itemCls}>
                  What to do
                </Command.Item>
                <Command.Item value="How we checked the data" keywords={["data quality", "traps", "model", "method", "hygiene"]} onSelect={() => run(() => onView("data"))} className={itemCls}>
                  How we checked the data
                </Command.Item>
              </Command.Group>
              <Command.Group heading="Answers">
                {GROUPS.map((g) => (
                  <Command.Item key={g.id} value={g.title} keywords={[g.blurb, g.short]} onSelect={() => run(() => onGroup(g.id))} className={itemCls}>
                    {g.title}
                  </Command.Item>
                ))}
              </Command.Group>
            </Command.List>
          </Command>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
