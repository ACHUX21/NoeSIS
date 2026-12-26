import { useEffect, useRef, useState } from "react";
import { fetchLabLibrary, stopLiveCtf } from "../lib/api";
import { errorMessage, timeUntil } from "../lib/format";
import { safeLocalLabUrl, sourceRequirementBadge } from "../lib/live-ctfs";
import type { BuiltinDrill, LabLibrary } from "../types";
import { useToast } from "./ToastHost";
import { Icon } from "./icons";

const outlineBtn =
  "inline-flex items-center justify-center gap-1.5 rounded-lg border border-line bg-app/70 px-3 py-1.5 text-xs font-medium text-muted transition-colors hover:border-line-strong hover:text-ink disabled:cursor-not-allowed disabled:opacity-40";
const primaryBtn =
  "inline-flex items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40";

export default function LabWorkspace({
  onOpenSession,
  onDiscover,
  drills = [],
  onLaunchDrill,
  sidebarCollapsed,
  onToggleSidebar,
  onLabMutated,
}: {
  onOpenSession: (id: string) => Promise<void>;
  onDiscover: () => void;
  drills?: BuiltinDrill[];
  onLaunchDrill?: (drill: BuiltinDrill) => Promise<void>;
  sidebarCollapsed: boolean;
  onToggleSidebar: () => void;
  onLabMutated?: () => void;
}) {
  const { toast } = useToast();
  const [data, setData] = useState<LabLibrary | null>(null);
  const [status, setStatus] = useState<"all" | "active" | "history">("all");
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [moreLoading, setMoreLoading] = useState(false);
  const [stopping, setStopping] = useState<string | null>(null);
  const [confirmStopId, setConfirmStopId] = useState<string | null>(null);
  const [launchingDrillId, setLaunchingDrillId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const generation = useRef(0);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  useEffect(() => {
    const current = ++generation.current;
    const controller = new AbortController();
    setLoading(true);
    setData(null);
    setError(null);
    setMoreLoading(false);
    void fetchLabLibrary({ status, query }, controller.signal)
      .then((value) => {
        if (generation.current === current && !controller.signal.aborted) setData(value);
      })
      .catch((failure) => {
        if (!controller.signal.aborted && generation.current === current) {
          setError(errorMessage(failure));
        }
      })
      .finally(() => {
        if (!controller.signal.aborted && generation.current === current) setLoading(false);
      });
    return () => {
      controller.abort();
    };
  }, [status, query, refresh]);

  async function loadMore() {
    if (!data?.next_cursor || loading || moreLoading) return;
    const current = generation.current;
    setMoreLoading(true);
    setError(null);
    try {
      const next = await fetchLabLibrary({ status, query, before: data.next_cursor });
      if (alive.current && generation.current === current) {
        setData((previous) =>
          previous
            ? {
                ...next,
                ctfs: [
                  ...previous.ctfs,
                  ...next.ctfs.filter((item) => !previous.ctfs.some((old) => old.id === item.id)),
                ],
              }
            : next,
        );
      }
    } catch (failure) {
      if (alive.current && generation.current === current) setError(errorMessage(failure));
    } finally {
      if (alive.current && generation.current === current) setMoreLoading(false);
    }
  }

  async function stop(item: LabLibrary["ctfs"][number]) {
    if (stopping) return;
    setStopping(item.id);
    setConfirmStopId(null);
    setError(null);
    try {
      await stopLiveCtf(item.session_id, item.id);
      if (alive.current) {
        setRefresh((value) => value + 1);
        onLabMutated?.();
        toast({
          title: "Lab stopped & verified down",
          detail: item.challenge.title,
          tone: "info",
        });
      }
    } catch (failure) {
      if (alive.current) setError(errorMessage(failure));
    } finally {
      if (alive.current) setStopping(null);
    }
  }

  async function copyLabUrl(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      toast({ title: "Lab URL copied", detail: url, tone: "success", durationMs: 2200 });
    } catch {
      toast({ title: "Clipboard unavailable", tone: "warn" });
    }
  }

  async function quickLaunch(drill: BuiltinDrill) {
    if (!onLaunchDrill || launchingDrillId) return;
    setLaunchingDrillId(drill.id);
    try {
      await onLaunchDrill(drill);
    } finally {
      if (alive.current) setLaunchingDrillId(null);
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="ops-header flex h-13 shrink-0 items-center gap-2.5 border-b border-line px-4 lg:px-6">
        <button
          type="button"
          className={`rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink ${
            sidebarCollapsed ? "" : "lg:hidden"
          }`}
          onClick={onToggleSidebar}
          aria-label="Toggle sidebar"
        >
          <Icon name="panel-left" className="h-4 w-4" />
        </button>
        <h1 className="font-display text-base font-bold text-ink">Lab Ops</h1>
        {data && (
          <span
            className={`hidden items-center gap-1.5 rounded-md border px-2 py-0.5 font-mono text-[10px] sm:inline-flex ${
              data.runtime.socket_available
                ? "border-success/30 bg-success/10 text-success"
                : "border-warn/30 bg-warn/10 text-warn"
            }`}
            title="Docker runtime status (re-verified before each launch)"
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                data.runtime.socket_available ? "bg-success" : "bg-warn"
              }`}
            />
            Docker · {data.runtime.socket_available ? data.runtime.mode.replaceAll("_", " ") : "unavailable"}
          </span>
        )}
        <div className="ml-auto flex items-center gap-2">
          <button
            type="button"
            className={outlineBtn}
            disabled={loading}
            onClick={() => setRefresh((value) => value + 1)}
          >
            <Icon name="refresh" className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
          <button type="button" className={primaryBtn} onClick={onDiscover}>
            <Icon name="plus" className="h-3.5 w-3.5" />
            New challenge
          </button>
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-6xl space-y-5 p-4 md:p-6 lg:p-7">
          {data && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4" aria-label="Lab summary">
              {[
                { label: "Active", value: data.summary.active, tone: "text-accent", strip: "bg-accent" },
                { label: "Solved", value: data.summary.solved, tone: "text-success", strip: "bg-success" },
                { label: "Stopped", value: data.summary.stopped, tone: "text-muted", strip: "bg-line-strong" },
                { label: "Managed instances", value: data.summary.managed_labs, tone: "text-ink", strip: "bg-purple" },
              ].map((stat) => (
                <div key={stat.label} className="ops-card relative overflow-hidden rounded-xl border border-line bg-card p-4">
                  <span aria-hidden="true" className={`absolute inset-x-0 top-0 h-[2px] opacity-65 ${stat.strip}`} />
                  <p className="font-mono text-[10px] tracking-wider text-faint uppercase">
                    {stat.label}
                  </p>
                  <p className={`mt-1 font-display text-2xl font-bold tabular-nums ${stat.tone}`}>
                    {stat.value}
                  </p>
                </div>
              ))}
            </div>
          )}

          <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center">
            <div
              role="tablist"
              aria-label="Lab status filters"
              className="inline-flex items-center gap-1 rounded-xl border border-line bg-card p-1"
            >
              {(["all", "active", "history"] as const).map((value) => (
                <button
                  key={value}
                  type="button"
                  role="tab"
                  aria-selected={status === value}
                  onClick={() => setStatus(value)}
                  className={`rounded-lg px-3.5 py-1.5 font-mono text-[11px] capitalize transition-colors ${
                    status === value
                      ? "bg-accent-soft font-medium text-accent"
                      : "text-muted hover:text-ink"
                  }`}
                >
                  {value}
                </button>
              ))}
            </div>

            <form
              className="flex flex-1 gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                setQuery(input.trim());
              }}
            >
              <div className="relative flex-1">
                <Icon
                  name="search"
                  className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-faint"
                />
                <input
                  aria-label="Search labs"
                  maxLength={200}
                  placeholder="Search challenge, event, or session goal…"
                  value={input}
                  onChange={(event) => setInput(event.target.value)}
                  className="w-full rounded-xl border border-line bg-card py-2 pr-3 pl-9 text-xs text-ink outline-none placeholder:text-faint focus:border-accent"
                />
              </div>
              <button type="submit" className={outlineBtn}>
                Search
              </button>
            </form>
          </div>

          {error && (
            <p
              role="alert"
              className="rounded-xl border border-warn/30 bg-warn/10 px-4 py-3 text-xs text-warn"
            >
              {error}
            </p>
          )}

          {loading ? (
            <div className="space-y-4" role="status" aria-label="Loading isolated lab runs">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {[0, 1, 2, 3].map((i) => (
                  <div key={i} className="ops-shimmer h-20 rounded-xl" />
                ))}
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <div className="ops-shimmer h-48 rounded-2xl" />
                <div className="ops-shimmer h-48 rounded-2xl" />
              </div>
            </div>
          ) : data ? (
            <>
              <div className="flex items-center justify-between font-mono text-[10px] text-faint">
                <span>
                  {data.total} {data.total === 1 ? "run" : "runs"} · saved server-side
                </span>
                <span>Points &amp; solves are game mechanics, not proficiency</span>
              </div>

              {!data.ctfs.length ? (
                <div className="rounded-2xl border border-dashed border-line bg-card/40 px-6 py-12 text-center">
                  <span className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-xl border border-line bg-card text-faint">
                    <Icon name="terminal" className="h-5 w-5" />
                  </span>
                  <h3 className="font-display text-base font-semibold text-ink">
                    {query ? "No labs match that search" : "No local CTF labs yet"}
                  </h3>
                  <p className="mx-auto mt-1.5 max-w-md text-xs leading-5 text-muted">
                    {query
                      ? "Try another challenge title, event name, or goal keyword."
                      : "Start a session and ask the Archivist for fresh challenges to spin up isolated local containers."}
                  </p>
                  <button
                    type="button"
                    className={`${primaryBtn} mt-5`}
                    onClick={
                      query
                        ? () => {
                            setInput("");
                            setQuery("");
                          }
                        : onDiscover
                    }
                  >
                    {query ? "Clear search" : "Discover a challenge"}
                  </button>
                </div>
              ) : (
                <div className="grid gap-4 lg:grid-cols-2">
                  {data.ctfs.map((item) => {
                    const url = safeLocalLabUrl(item.lab_url);
                    const managed = ["starting", "running", "failed"].includes(item.lab_status);
                    const isLive = item.lab_status === "running";
                    const remaining = isLive ? timeUntil(item.expires_at) : null;
                    return (
                      <article
                        key={item.id}
                        className={`ops-card relative flex flex-col gap-3 overflow-hidden rounded-2xl border bg-card p-4 transition-colors ${
                          isLive ? "border-success/45" : "border-line hover:border-line-strong"
                        }`}
                      >
                        {isLive && (
                          <span aria-hidden="true" className="absolute inset-x-0 top-0 h-[2px] bg-success" />
                        )}
                        <div className="flex items-start gap-2.5">
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2">
                              {isLive && (
                                <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-success" />
                              )}
                              <h3 className="truncate font-display text-base font-bold text-ink">
                                {item.challenge.title}
                              </h3>
                            </div>
                            <p className="mt-0.5 truncate font-mono text-[10px] text-faint">
                              {item.challenge.path}
                            </p>
                          </div>
                          <span
                            className={`shrink-0 rounded-md border px-2 py-0.5 font-mono text-[10px] font-medium uppercase ${
                              item.status === "solved"
                                ? "border-success/30 bg-success/10 text-success"
                                : item.status === "active"
                                  ? "border-accent/30 bg-accent-soft text-accent"
                                  : "border-line bg-app text-faint"
                            }`}
                          >
                            {item.status}
                          </span>
                        </div>

                        <p className="line-clamp-2 text-xs leading-5 text-muted">
                          {item.session_goal}
                        </p>

                        <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-faint">
                          <span className="rounded border border-line bg-app px-1.5 py-0.5 text-ink">
                            {item.points} pts
                          </span>
                          <span className="rounded border border-line bg-app px-1.5 py-0.5">
                            {item.hints_used} hints
                          </span>
                          <span className="rounded border border-line bg-app px-1.5 py-0.5">
                            {item.lab_status.replaceAll("_", " ")}
                          </span>
                          {(() => {
                            const badge = sourceRequirementBadge(item.source_requirement);
                            return badge ? (
                              <span
                                title={badge.reason}
                                className={`rounded border px-1.5 py-0.5 ${badge.className}`}
                              >
                                {badge.shortLabel}
                              </span>
                            ) : null;
                          })()}
                          {remaining && (
                            <span className="rounded border border-success/30 bg-success/10 px-1.5 py-0.5 text-success">
                              {remaining} left
                            </span>
                          )}
                        </div>

                        {item.topology && (
                          <p className="rounded-lg border border-accent/25 bg-accent-soft px-2.5 py-1.5 font-mono text-[11px] text-accent">
                            {item.topology.name} · {item.topology.components.length} isolated
                            services
                          </p>
                        )}
                        {item.build?.error && (
                          <p className="rounded-lg border border-warn/25 bg-warn/10 px-2.5 py-1.5 text-xs text-warn">
                            {item.build.error}
                          </p>
                        )}
                        {item.lab_status === "starting" && item.build && (
                          <p role="status" className="font-mono text-[11px] text-accent">
                            {item.build.message}
                          </p>
                        )}

                        <div className="mt-auto flex flex-wrap items-center gap-2 border-t border-line pt-3">
                          <button
                            type="button"
                            className={primaryBtn}
                            onClick={() => {
                              void onOpenSession(item.session_id).catch((failure) =>
                                setError(errorMessage(failure)),
                              );
                            }}
                          >
                            {item.status === "active" ? "Open workbench" : "Review session"}
                          </button>
                          {url && (
                            <>
                              <a
                                className={outlineBtn}
                                href={url}
                                target="_blank"
                                rel="noopener noreferrer"
                              >
                                Open lab
                                <Icon name="external" className="h-3 w-3" />
                              </a>
                              <button
                                type="button"
                                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-line bg-app/70 text-muted transition-colors hover:border-line-strong hover:text-ink"
                                title={`Copy ${url}`}
                                aria-label="Copy lab URL"
                                onClick={() => void copyLabUrl(url)}
                              >
                                <Icon name="copy" className="h-3.5 w-3.5" />
                              </button>
                            </>
                          )}
                          {(item.status === "active" || managed) && (
                            confirmStopId === item.id ? (
                              <div className="ml-auto flex items-center gap-1.5">
                                <button
                                  type="button"
                                  disabled={Boolean(stopping)}
                                  onClick={() => void stop(item)}
                                  className="rounded-lg border border-danger/50 bg-danger/15 px-2.5 py-1.5 text-xs font-semibold text-danger transition-colors hover:bg-danger/25 disabled:opacity-40"
                                >
                                  {stopping === item.id ? "Stopping…" : "Confirm stop"}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setConfirmStopId(null)}
                                  className={outlineBtn}
                                >
                                  Cancel
                                </button>
                              </div>
                            ) : (
                              <button
                                type="button"
                                className={`${outlineBtn} ml-auto hover:border-danger/50 hover:text-danger`}
                                disabled={Boolean(stopping)}
                                onClick={() => setConfirmStopId(item.id)}
                              >
                                Stop
                              </button>
                            )
                          )}
                        </div>
                      </article>
                    );
                  })}
                </div>
              )}

              {data.next_cursor && (
                <button
                  type="button"
                  className={`${outlineBtn} w-full`}
                  disabled={moreLoading}
                  onClick={() => {
                    void loadMore();
                  }}
                >
                  {moreLoading ? "Loading…" : "Load more runs"}
                </button>
              )}
            </>
          ) : null}

          {drills.length > 0 && onLaunchDrill && (
            <section className="space-y-3 border-t border-line pt-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="inline-flex items-center gap-1.5 font-mono text-[11px] font-semibold tracking-[0.14em] text-faint uppercase">
                  <span className="h-1.5 w-1.5 rounded-full bg-success" />
                  Quick-launch instant drills · no Docker
                </h2>
                <span className="font-mono text-[10px] text-faint">
                  {drills.length} self-contained loopback labs
                </span>
              </div>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {drills.map((drill) => {
                  const badge = sourceRequirementBadge(drill.source_requirement);
                  const isStarting = launchingDrillId === drill.id;
                  return (
                    <article
                      key={drill.id}
                      className="ops-card-interactive flex flex-col gap-2 rounded-xl border border-line bg-card p-3.5 hover:border-success/45"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="rounded border border-success/30 bg-success/10 px-1.5 py-0.5 font-mono text-[9px] text-success uppercase">
                          {drill.difficulty}
                        </span>
                        <span className="font-mono text-[9.5px] text-faint tabular-nums">
                          ~{drill.estimated_minutes}m
                        </span>
                      </div>
                      <h3 className="font-display text-sm font-semibold text-ink">{drill.title}</h3>
                      <p className="line-clamp-2 text-[11.5px] leading-4.5 text-muted">
                        {drill.summary}
                      </p>
                      <div className="mt-auto flex items-center justify-between gap-2 pt-2">
                        <button
                          type="button"
                          disabled={Boolean(launchingDrillId)}
                          onClick={() => void quickLaunch(drill)}
                          className={primaryBtn}
                        >
                          <Icon name="play" className="h-3 w-3" />
                          {isStarting ? "Launching…" : "Launch"}
                        </button>
                        {badge && (
                          <span className="font-mono text-[9.5px] text-faint" title={badge.reason}>
                            {badge.shortLabel}
                          </span>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
