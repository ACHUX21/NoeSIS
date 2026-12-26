import { useEffect } from "react";
import { Icon } from "./icons";

interface ShortcutGroup {
  title: string;
  items: { keys: string[]; label: string }[];
}

const SHORTCUT_GROUPS: ShortcutGroup[] = [
  {
    title: "Navigation",
    items: [
      { keys: ["Ctrl/⌘", "K"], label: "Open Command Palette" },
      { keys: ["Ctrl/⌘", "B"], label: "Toggle sidebar rail" },
      { keys: ["Ctrl/⌘", "Shift", "F"], label: "Toggle Zen Focus Mode" },
      { keys: ["Ctrl/⌘", "\\"], label: "Toggle Workbench dock" },
      { keys: ["Alt", "N"], label: "New guided session" },
      { keys: ["?"], label: "Open keyboard shortcuts" },
    ],
  },
  {
    title: "Chat & Composer",
    items: [
      { keys: ["Enter"], label: "Send message" },
      { keys: ["Shift", "Enter"], label: "Insert newline" },
      { keys: ["/"], label: "Open slash commands menu" },
      { keys: ["Esc"], label: "Close popover, drawer, or modal" },
    ],
  },
  {
    title: "Lab, Repeater & Skill Map",
    items: [
      { keys: ["Ctrl/⌘", "Enter"], label: "Send HTTP Repeater probe" },
      { keys: ["Ctrl/⌘", "Scroll"], label: "Zoom Skill Graph or Radar" },
      { keys: ["Double-click"], label: "Reset Workbench dock width" },
    ],
  },
];

export default function ShortcutsModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  useEffect(() => {
    if (!open) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[70] flex items-center justify-center bg-black/55 px-4 backdrop-blur-[3px]"
      role="dialog"
      aria-modal="true"
      aria-label="Keyboard shortcuts"
      onClick={onClose}
    >
      <div
        className="ops-card animate-scale-in w-full max-w-lg overflow-hidden rounded-2xl border border-line-strong bg-sidebar/95 shadow-card backdrop-blur-xl"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="flex items-center gap-2.5 border-b border-line px-5 py-3.5">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg border border-accent/35 bg-accent-soft text-accent">
            <Icon name="keyboard" className="h-3.5 w-3.5" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="font-display text-sm font-semibold text-ink">Keyboard shortcuts</h2>
            <p className="font-mono text-[10px] text-faint">Navigate NoeSIS without leaving the keyboard</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close keyboard shortcuts"
            className="rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink"
          >
            <Icon name="x" className="h-4 w-4" />
          </button>
        </header>

        <div className="max-h-[70vh] space-y-5 overflow-y-auto p-5">
          {SHORTCUT_GROUPS.map((group) => (
            <section key={group.title} className="space-y-2">
              <h3 className="font-mono text-[10px] font-semibold tracking-[0.14em] text-faint uppercase">
                {group.title}
              </h3>
              <div className="divide-y divide-line/60 overflow-hidden rounded-xl border border-line bg-card/70">
                {group.items.map((item) => (
                  <div
                    key={item.label}
                    className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-xs"
                  >
                    <span className="text-muted">{item.label}</span>
                    <div className="flex shrink-0 items-center gap-1">
                      {item.keys.map((key, idx) => (
                        <span key={`${key}-${idx}`} className="flex items-center gap-1">
                          {idx > 0 && <span className="text-[10px] text-faint">+</span>}
                          <kbd className="rounded-md border border-line-strong bg-app px-1.5 py-0.5 font-mono text-[10px] font-medium text-ink shadow-xs">
                            {key}
                          </kbd>
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          ))}
        </div>

        <footer className="flex items-center justify-between border-t border-line bg-app/50 px-5 py-2.5 font-mono text-[10px] text-faint">
          <span>Press ? anytime outside text inputs</span>
          <span>Esc to close</span>
        </footer>
      </div>
    </div>
  );
}
