import { useEffect, useMemo, useState } from "react";
import { fetchSessionEvents } from "../../lib/api";
import { errorMessage } from "../../lib/format";
import type { SessionAuditEvent } from "../../types";
import { Icon } from "../icons";

type EventFilter = "all" | "labs" | "evidence" | "tasks";

function classifyEvent(kind: string): Exclude<EventFilter, "all"> {
  if (/CTF|LAB|FLAG|SOURCE/.test(kind)) return "labs";
  if (/ATTEMPT|ARTIFACT|EXPOSURE|RUBRIC|FORMATIVE|EVALUATION/.test(kind)) return "evidence";
  return "tasks";
}

function eventDotTone(kind: string): string {
  if (/VERIFIED|SOLVED|COMPLETED/.test(kind)) return "bg-success";
  if (/FAILED|INTERRUPTED|CANCELLED|REJECTED/.test(kind)) return "bg-danger";
  if (/HINT|ASSISTANCE|EXPOSURE|SOURCE/.test(kind)) return "bg-warn";
  return "bg-accent";
}

function humanizeKind(kind: string): string {
  const words = kind.toLowerCase().split("_").filter(Boolean);
  if (!words.length) return kind;
  words[0] = words[0][0].toUpperCase() + words[0].slice(1);
  return words.join(" ");
}

export default function SessionTimelineModal({
  open,
  sessionId,
  onClose,
}: {
  open: boolean;
  sessionId: string;
  onClose: () => void;
}) {
  const [events, setEvents] = useState<SessionAuditEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<EventFilter>("all");
  const [refreshTick, setRefreshTick] = useState(0);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    void fetchSessionEvents(sessionId, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) setEvents([...res.events].reverse());
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(errorMessage(failure));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [open, sessionId, refreshTick]);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  const filtered = useMemo(
    () => (filter === "all" ? events : events.filter((e) => classifyEvent(e.event_type) === filter)),
    [events, filter],
  );

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[70] flex items-center justify-center bg-black/55 px-4 backdrop-blur-[3px]"
      role="dialog"
      aria-modal="true"
      aria-label="Session audit timeline"
      onClick={onClose}
    >
      <div
        className="ops-card animate-scale-in flex max-h-[82vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-line-strong bg-sidebar/95 shadow-card backdrop-blur-xl"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="flex shrink-0 items-center gap-2.5 border-b border-line px-5 py-3.5">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg border border-accent/35 bg-accent-soft text-accent">
            <Icon name="clock" className="h-3.5 w-3.5" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="font-display text-sm font-semibold text-ink">Session audit timeline</h2>
            <p className="font-mono text-[10px] text-faint">
              Append-only server event log · {events.length} event{events.length === 1 ? "" : "s"}
            </p>
          </div>
          <button
            type="button"
            onClick={() => setRefreshTick((v) => v + 1)}
            disabled={loading}
            className="rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink disabled:opacity-40"
            aria-label="Refresh timeline"
          >
            <Icon name="refresh" className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink"
            aria-label="Close session timeline"
          >
            <Icon name="x" className="h-4 w-4" />
          </button>
        </header>

        <div className="flex shrink-0 items-center gap-1 border-b border-line bg-app/40 px-4 py-2" role="tablist" aria-label="Event category filter">
          {(["all", "labs", "evidence", "tasks"] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              role="tab"
              aria-selected={filter === tab}
              onClick={() => setFilter(tab)}
              className={`rounded-lg px-2.5 py-1 font-mono text-[10.5px] capitalize transition-colors ${
                filter === tab
                  ? "bg-accent-soft font-medium text-accent"
                  : "text-muted hover:text-ink"
              }`}
            >
              {tab}
            </button>
          ))}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          {error && (
            <p role="alert" className="rounded-lg border border-warn/30 bg-warn/10 px-3 py-2 text-xs text-warn">
              {error}
            </p>
          )}
          {loading ? (
            <div className="space-y-2.5" role="status" aria-label="Loading events">
              {[0, 1, 2, 3].map((i) => (
                <div key={i} className="ops-shimmer h-14 rounded-xl" />
              ))}
            </div>
          ) : filtered.length === 0 ? (
            <p className="py-10 text-center text-xs text-faint">
              No events recorded for this category yet.
            </p>
          ) : (
            <ol className="relative space-y-2.5 border-l border-line pl-4">
              {filtered.map((event) => {
                const hasPayload = Object.keys(event.payload ?? {}).length > 0;
                return (
                  <li key={event.event_id} className="relative rounded-xl border border-line bg-card/75 px-3 py-2.5">
                    <span
                      aria-hidden="true"
                      className={`absolute top-3.5 -left-[21px] h-2.5 w-2.5 rounded-full ring-2 ring-sidebar ${eventDotTone(event.event_type)}`}
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-semibold text-ink">
                        {humanizeKind(event.event_type)}
                      </span>
                      <span className="rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[9px] text-muted">
                        {event.actor}
                      </span>
                      <span className="ml-auto font-mono text-[9.5px] text-faint tabular-nums">
                        #{event.sequence} · {new Date(event.created_at).toLocaleTimeString()}
                      </span>
                    </div>
                    {hasPayload && (
                      <details className="mt-1.5">
                        <summary className="cursor-pointer font-mono text-[9.5px] text-faint hover:text-ink">
                          Payload details
                        </summary>
                        <pre className="mt-1 max-h-28 overflow-auto rounded-lg border border-line bg-app p-2 font-mono text-[10px] whitespace-pre-wrap break-all text-muted">
                          {JSON.stringify(event.payload, null, 2)}
                        </pre>
                      </details>
                    )}
                  </li>
                );
              })}
            </ol>
          )}
        </div>

        <footer className="flex shrink-0 items-center justify-between border-t border-line bg-app/50 px-5 py-2 font-mono text-[10px] text-faint">
          <span>Read-only integrity log</span>
          <span>Esc to close</span>
        </footer>
      </div>
    </div>
  );
}
