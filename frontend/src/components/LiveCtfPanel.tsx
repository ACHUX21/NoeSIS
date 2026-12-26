import { useEffect, useRef, useState } from "react";
import {
  fetchDrills,
  fetchLiveCtfs,
  launchBuiltinDrill,
  launchLiveCtf,
  searchCtfArchive,
  selectArchiveCtf,
  stopLiveCtf,
  submitLiveFlag,
} from "../lib/api";
import { errorMessage, timeUntil } from "../lib/format";
import { LearningRequestKeys } from "../lib/learning";
import { safeLocalLabUrl, sourceRequirementBadge } from "../lib/live-ctfs";
import type { ArchiveCandidate, BuiltinDrill, LiveCtf, LiveCtfState, SourceRequirement } from "../types";
import { Icon } from "./icons";
import { useToast } from "./ToastHost";
import CodecInspector from "./workbench/CodecInspector";
import HttpRepeater from "./workbench/HttpRepeater";
import InstantDrillsTab from "./workbench/InstantDrillsTab";
import SourceExplorer from "./workbench/SourceExplorer";

const outlineBtn =
  "inline-flex items-center justify-center gap-1.5 rounded-lg border border-line bg-app/60 px-2.5 py-1.5 text-xs font-medium text-muted transition-colors hover:border-line-strong hover:text-ink disabled:cursor-not-allowed disabled:opacity-40";
const primaryBtn =
  "inline-flex items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40";
const fieldClass =
  "w-full rounded-lg border border-line bg-app px-3 py-2 text-xs text-ink outline-none transition-colors placeholder:text-faint focus:border-accent";
const chipClass =
  "inline-flex items-center gap-1 rounded-md border border-line bg-app px-1.5 py-0.5 font-mono text-[10px] text-faint";

type SubView = "live" | "drills" | "discover" | "history";

const BUILD_STEPS = [
  { id: "queued", label: "Queue" },
  { id: "downloading", label: "Fetch" },
  { id: "analyzing", label: "Plan" },
  { id: "building", label: "Build" },
  { id: "launching", label: "Start" },
  { id: "ready", label: "Ready" },
] as const;

function stepIndex(stage?: string): number {
  if (!stage) return 0;
  if (stage === "starting") return 4;
  const idx = BUILD_STEPS.findIndex((step) => step.id === stage);
  return idx >= 0 ? idx : 0;
}

function verdictStyle(ctf: ArchiveCandidate): { label: string; className: string } {
  const verdict = ctf.assessment?.verdict;
  if (verdict === "strong") {
    return {
      label: "Worth playing",
      className: "border-success/30 bg-success/10 text-success",
    };
  }
  if (verdict === "worth_a_look") {
    return {
      label: "Promising",
      className: "border-accent/30 bg-accent-soft text-accent",
    };
  }
  return {
    label: "Unproven",
    className: "border-line bg-app text-faint",
  };
}

export default function LiveCtfPanel({
  sessionId,
  goal,
  refreshKey,
  writable,
  configured,
  onHint,
  onActiveChange,
  onLabMutated,
  onOpenDebrief,
  onCaptureToNotebook,
  onRecommendationsChange,
  preferredSubView,
  preferredToolTab,
}: {
  sessionId: string;
  goal: string;
  refreshKey?: number;
  writable: boolean;
  configured: boolean;
  onHint: () => void;
  onActiveChange: (active: LiveCtf | null) => void;
  onLabMutated?: () => void;
  onOpenDebrief?: (title: string) => void;
  onCaptureToNotebook?: (draft: { title: string; kind: string; content: string }) => void;
  onRecommendationsChange?: (count: number) => void;
  preferredSubView?: { key: number; view: SubView } | null;
  preferredToolTab?: { key: number; tab: "overview" | "repeater" | "source" } | null;
}) {
  const { toast } = useToast();
  const [data, setData] = useState<LiveCtfState | null>(null);
  const [drills, setDrills] = useState<BuiltinDrill[]>([]);
  const [view, setView] = useState<SubView>("drills");
  const [initialized, setInitialized] = useState(false);
  const prevRecCount = useRef(0);
  const appliedSubViewKey = useRef<number | null>(null);
  const [query, setQuery] = useState(
    /xss|ssrf|ssti|sql|chain|csrf|idor/i.test(goal) ? goal : "new xss CTFs",
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [solvedBanner, setSolvedBanner] = useState<{ title: string; message: string } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [authorized, setAuthorized] = useState(false);
  const [sourceFilter, setSourceFilter] = useState<"all" | SourceRequirement["mode"]>("all");
  const [flag, setFlag] = useState("");
  const [wrongFlagTick, setWrongFlagTick] = useState(0);
  const [, setTick] = useState(0);
  const keys = useRef(new LearningRequestKeys());
  const alive = useRef(true);

  const active = data?.ctfs.find((ctf) => ctf.status === "active") ?? null;
  const history = data?.ctfs.filter((ctf) => ctf.status !== "active") ?? [];
  const recommendations = data?.recommendations ?? [];
  const filteredRecommendations =
    sourceFilter === "all"
      ? recommendations
      : recommendations.filter((item) => (item.source_requirement?.mode ?? "unknown") === sourceFilter);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  useEffect(() => {
    setInitialized(false);
    prevRecCount.current = 0;
    setSolvedBanner(null);
    setNotice(null);
    setError(null);
    setAuthorized(false);
    setSourceFilter("all");
  }, [sessionId]);

  useEffect(() => {
    if (!preferredSubView || appliedSubViewKey.current === preferredSubView.key) return;
    appliedSubViewKey.current = preferredSubView.key;
    setView(preferredSubView.view);
    setInitialized(true);
  }, [preferredSubView]);

  useEffect(() => {
    let disposed = false;
    void fetchDrills()
      .then((value) => {
        if (!disposed) setDrills(value.drills);
      })
      .catch(() => {});
    return () => {
      disposed = true;
    };
  }, []);

  useEffect(() => {
    let disposed = false;
    void fetchLiveCtfs(sessionId)
      .then((value) => {
        if (disposed) return;
        setData(value);
        onRecommendationsChange?.(value.recommendations.length);
        const hasActive = value.ctfs.some((ctf) => ctf.status === "active");
        if (!initialized) {
          setView(hasActive ? "live" : value.recommendations.length > 0 ? "discover" : "drills");
          setInitialized(true);
        } else if (!hasActive && value.recommendations.length > prevRecCount.current) {
          setView("discover");
        }
        prevRecCount.current = value.recommendations.length;
      })
      .catch((failure) => {
        if (!disposed) setError(errorMessage(failure));
      });
    return () => {
      disposed = true;
    };
  }, [sessionId, refreshKey, initialized]);

  useEffect(() => {
    onActiveChange(active);
  }, [active, onActiveChange]);

  useEffect(() => {
    setFlag("");
  }, [active?.id]);

  useEffect(() => {
    if (active?.lab_status !== "starting") return;
    const timer = window.setInterval(() => {
      void fetchLiveCtfs(sessionId)
        .then((value) => {
          if (alive.current) {
            setData(value);
            const updated = value.ctfs.find((ctf) => ctf.status === "active");
            if (updated?.lab_status !== "starting") onLabMutated?.();
          }
        })
        .catch(() => {});
    }, 1800);
    return () => window.clearInterval(timer);
  }, [active?.lab_status, sessionId, onLabMutated]);

  useEffect(() => {
    if (active?.lab_status !== "running") return;
    const timer = window.setInterval(() => setTick((value) => value + 1), 30_000);
    return () => window.clearInterval(timer);
  }, [active?.lab_status]);

  async function mutate(
    name: string,
    payload: object,
    action: (id: string) => Promise<unknown>,
    safetyStop = false,
  ) {
    if (busy || (!writable && !safetyStop)) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action(keys.current.for(name, payload));
      const state = await fetchLiveCtfs(sessionId);
      if (alive.current) {
        setData(state);
        keys.current.complete(name);
        onLabMutated?.();
      }
    } catch (failure) {
      if (alive.current) setError(errorMessage(failure));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  function discover(text = query) {
    setQuery(text);
    void mutate("search", { query: text }, () => searchCtfArchive(sessionId, text));
  }

  function prepare(candidate: ArchiveCandidate) {
    const payload = {
      candidate_id: candidate.id,
      authorized: true as const,
      prepare_lab: true,
      acknowledge_untrusted_build: true,
      acknowledge_rootful: true,
    };
    void mutate("select", payload, async (request_id) => {
      await selectArchiveCtf(sessionId, { ...payload, request_id });
      if (alive.current) setView("live");
    });
  }

  function launchDrill(drill: BuiltinDrill) {
    const payload = { drill_id: drill.id, authorized: true as const };
    void mutate("drill", payload, async (request_id) => {
      await launchBuiltinDrill(sessionId, { ...payload, request_id });
      if (alive.current) setView("live");
    });
  }

  const subTabClass = (selected: boolean) =>
    `flex-1 whitespace-nowrap border-b-2 px-1 py-2 text-center font-mono text-[10.5px] font-medium transition-colors ${
      selected
        ? "border-accent text-ink"
        : "border-transparent text-faint hover:text-ink"
    }`;

  return (
    <section className="space-y-3" aria-label="CTFs">
      <div className="flex items-center gap-2 border-b border-line">
        <div
          className="flex flex-1 items-center gap-1"
          role="tablist"
          aria-label="CTF views"
        >
          <button
            type="button"
            role="tab"
            aria-selected={view === "live"}
            className={subTabClass(view === "live")}
            onClick={() => setView("live")}
          >
            Live{active ? " · 1" : ""}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={view === "drills"}
            className={subTabClass(view === "drills")}
            onClick={() => setView("drills")}
          >
            Drills
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={view === "discover"}
            className={subTabClass(view === "discover")}
            onClick={() => setView("discover")}
          >
            Archive
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={view === "history"}
            className={subTabClass(view === "history")}
            onClick={() => setView("history")}
          >
            History{history.length ? ` · ${history.length}` : ""}
          </button>
        </div>
        <button
          type="button"
          className="rounded-lg border border-line bg-app p-1.5 text-muted transition-colors hover:border-line-strong hover:text-ink disabled:opacity-40"
          disabled={busy}
          aria-label="Refresh CTFs"
          title="Refresh lab status"
          onClick={() => {
            void fetchLiveCtfs(sessionId)
              .then(setData)
              .catch((failure) => setError(errorMessage(failure)));
          }}
        >
          <Icon name="refresh" className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
        </button>
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-warn/30 bg-warn/10 px-3 py-2 text-xs text-warn"
        >
          <Icon name="alert" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span className="min-w-0 flex-1">{error}</span>
        </div>
      )}

      {solvedBanner && (
        <div
          role="status"
          className="ops-card animate-solve-pop space-y-2 rounded-xl border border-success/45 bg-success/12 p-3 text-xs"
        >
          <div className="flex items-center gap-2 font-semibold text-success">
            <Icon name="flag" className="h-3.5 w-3.5" />
            <span>{solvedBanner.message}</span>
          </div>
          {onOpenDebrief && (
            <button
              type="button"
              onClick={() => {
                onOpenDebrief(solvedBanner.title);
                setSolvedBanner(null);
              }}
              className="inline-flex items-center gap-1.5 rounded-md bg-success px-2.5 py-1 text-[11px] font-semibold text-on-accent transition-opacity hover:opacity-90"
            >
              Log root-cause debrief in Notebook
              <Icon name="chevron-right" className="h-3 w-3" />
            </button>
          )}
        </div>
      )}

      {notice && !solvedBanner && (
        <p
          role="status"
          className="rounded-lg border border-accent/30 bg-accent-soft px-3 py-2 text-xs text-accent"
        >
          {notice}
        </p>
      )}

      {view === "live" && (
        <div className="space-y-3">
          {!active ? (
            <div className="rounded-xl border border-dashed border-line bg-app/40 px-4 py-8 text-center">
              <span className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-xl border border-line bg-card text-faint">
                <Icon name="terminal" className="h-5 w-5" />
              </span>
              <p className="font-display text-sm font-semibold text-ink">No active challenge</p>
              <p className="mt-1 text-xs text-faint">
                Search the archive or ask NoeSIS in chat to recommend a fresh web CTF.
              </p>
              <div className="mt-4 flex justify-center gap-2">
                <button
                  type="button"
                  className={primaryBtn}
                  onClick={() => setView("drills")}
                >
                  Launch instant drill
                </button>
                <button
                  type="button"
                  className={outlineBtn}
                  onClick={() => setView("discover")}
                >
                  Search archive
                </button>
              </div>
            </div>
          ) : (
            <ActiveCard
              sessionId={sessionId}
              ctf={active}
              busy={busy}
              writable={writable}
              configured={configured}
              flag={flag}
              setFlag={setFlag}
              wrongFlagTick={wrongFlagTick}
              preferredToolTab={preferredToolTab}
              onHint={onHint}
              onCaptureToNotebook={onCaptureToNotebook}
              onStop={() => {
                void mutate(
                  "stop",
                  { id: active.id },
                  async () => {
                    await stopLiveCtf(sessionId, active.id);
                    toast({
                      title: "Lab stopped & cleaned up",
                      detail: active.challenge.title,
                      tone: "info",
                    });
                  },
                  true,
                );
              }}
              onLaunch={() => {
                void mutate("launch", { id: active.id }, (request_id) =>
                  launchLiveCtf(sessionId, active.id, {
                    request_id,
                    acknowledge_local_execution: true,
                    acknowledge_untrusted_build: true,
                    acknowledge_rootful: true,
                  }),
                );
              }}
              onFlag={() => {
                void mutate("flag", { id: active.id, flag }, async (request_id) => {
                  const title = active.challenge.title;
                  const result = await submitLiveFlag(sessionId, active.id, { request_id, flag });
                  if (!alive.current) return;
                  if (result.correct) {
                    const msg = result.cleanup_pending
                      ? `Solved ${title}! Docker/app teardown pending — retry Stop in Lab Ops.`
                      : `Solved ${title}! Docker & local app verified down.`;
                    setSolvedBanner({ title, message: msg });
                    toast({ title: `Solved: ${title}`, detail: "Flag verified privately.", tone: "success", durationMs: 5000 });
                    setView("history");
                  } else {
                    setWrongFlagTick((v) => v + 1);
                    setNotice("Incorrect flag — no points deducted.");
                    toast({ title: "Incorrect flag", detail: "No points deducted.", tone: "warn", durationMs: 2600 });
                  }
                  setFlag("");
                });
              }}
            />
          )}
        </div>
      )}

      {view === "drills" && (
        <InstantDrillsTab
          drills={drills}
          busy={busy}
          writable={writable}
          hasActiveLab={Boolean(active)}
          onLaunch={launchDrill}
        />
      )}

      {view === "discover" && (
        <div className="space-y-3">
          <form
            className="flex gap-1.5"
            onSubmit={(event) => {
              event.preventDefault();
              discover();
            }}
          >
            <input
              aria-label="Search CTF archive"
              className={fieldClass}
              maxLength={200}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="e.g. new XSS CTFs, SSRF, SQLi…"
            />
            <button
              type="submit"
              className={`${primaryBtn} shrink-0`}
              disabled={busy || !writable || !query.trim()}
            >
              {busy ? "…" : "Search"}
            </button>
          </form>

          <div className="flex flex-wrap gap-1.5">
            {["new xss CTFs", "web chain attacks", "recent ssrf", "recent sqli"].map((topic) => (
              <button
                key={topic}
                type="button"
                className="rounded-md border border-line bg-app px-2 py-1 font-mono text-[10px] text-muted transition-colors hover:border-accent/50 hover:text-accent disabled:opacity-40"
                disabled={busy || !writable}
                onClick={() => discover(topic)}
              >
                {topic}
              </button>
            ))}
          </div>

          {busy && (
            <p role="status" className="flex items-center gap-2 font-mono text-[11px] text-accent">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
              Indexing pinned archive &amp; public writeup signals…
            </p>
          )}

          {Boolean(recommendations.length) && (
            <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Filter by source requirement">
              {(
                [
                  { id: "all" as const, label: `All (${recommendations.length})` },
                  {
                    id: "required" as const,
                    label: `Source needed (${recommendations.filter((c) => c.source_requirement?.mode === "required").length})`,
                  },
                  {
                    id: "not_required" as const,
                    label: `No source (${recommendations.filter((c) => c.source_requirement?.mode === "not_required").length})`,
                  },
                  {
                    id: "unknown" as const,
                    label: `Unclear (${recommendations.filter((c) => (c.source_requirement?.mode ?? "unknown") === "unknown").length})`,
                  },
                ]
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  aria-pressed={sourceFilter === opt.id}
                  onClick={() => setSourceFilter(opt.id)}
                  className={`rounded-md border px-2 py-0.5 font-mono text-[10px] transition-colors ${
                    sourceFilter === opt.id
                      ? "border-accent/40 bg-accent-soft text-accent"
                      : "border-line bg-app text-faint hover:text-ink"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}

          {Boolean(recommendations.length) && (
            <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-line bg-app/70 p-2.5 text-[11px] leading-4.5 text-muted">
              <input
                type="checkbox"
                className="mt-0.5 accent-accent"
                checked={authorized}
                onChange={(event) => setAuthorized(event.target.checked)}
              />
              <span>
                Authorize local Docker build/run for this challenge (AI manages Dockerfile/Compose
                directly; acknowledges rootful Docker if rootless is unavailable).
              </span>
            </label>
          )}

          {active && (
            <p className="rounded-lg border border-warn/30 bg-warn/10 px-3 py-2 text-[11px] text-warn">
              Stop your active challenge in the Live tab before launching another.
            </p>
          )}

          <div className="space-y-2.5">
            {filteredRecommendations.map((candidate) => (
              <CandidateCard
                key={candidate.id}
                candidate={candidate}
                disabled={busy || !writable || !authorized || Boolean(active)}
                onPrepare={() => prepare(candidate)}
              />
            ))}
          </div>

          {!busy && recommendations.length > 0 && filteredRecommendations.length === 0 && (
            <p className="rounded-xl border border-dashed border-line bg-app/30 px-4 py-5 text-center text-xs text-faint">
              No loaded candidates match this source-requirement filter.
            </p>
          )}

          {!busy && !recommendations.length && (
            <div className="rounded-xl border border-dashed border-line bg-app/30 px-4 py-6 text-center">
              <p className="text-xs text-muted">No recommendations loaded yet.</p>
              <p className="mt-1 text-[11px] text-faint">
                Search above or ask in chat: “Find me new XSS challenges.”
              </p>
            </div>
          )}
        </div>
      )}

      {view === "history" && (
        <div className="space-y-2.5">
          {!history.length ? (
            <p className="rounded-xl border border-dashed border-line px-4 py-8 text-center text-xs text-faint">
              Completed and stopped runs in this session will appear here.
            </p>
          ) : (
            history.map((ctf) => (
              <article
                key={ctf.id}
                className="space-y-2 rounded-xl border border-line bg-app/50 p-3"
              >
                <div className="flex items-start gap-2">
                  <div className="min-w-0 flex-1">
                    <h4 className="truncate font-display text-sm font-semibold text-ink">
                      {ctf.challenge.title}
                    </h4>
                    <p className="truncate font-mono text-[10px] text-faint">{ctf.challenge.path}</p>
                  </div>
                  <span
                    className={`shrink-0 rounded-md border px-2 py-0.5 font-mono text-[10px] uppercase ${
                      ctf.status === "solved"
                        ? "border-success/30 bg-success/10 text-success"
                        : "border-line bg-card text-faint"
                    }`}
                  >
                    {ctf.status}
                  </span>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <span className={chipClass}>{ctf.points} pts</span>
                  <span className={chipClass}>{ctf.hints_used} hints</span>
                  {ctf.challenge.year && <span className={chipClass}>{ctf.challenge.year}</span>}
                  <span className={chipClass}>{ctf.challenge.topic || "web"}</span>
                  {(() => {
                    const badge = sourceRequirementBadge(ctf.source_requirement);
                    return badge ? (
                      <span
                        title={badge.reason}
                        className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono text-[10px] ${badge.className}`}
                      >
                        {badge.shortLabel}
                      </span>
                    ) : null;
                  })()}
                </div>
                <p className="font-mono text-[10px] text-faint">
                  {new Date(ctf.completed_at || ctf.created_at).toLocaleString()}
                </p>
              </article>
            ))
          )}
        </div>
      )}
    </section>
  );
}

function CandidateCard({
  candidate,
  disabled,
  onPrepare,
}: {
  candidate: ArchiveCandidate;
  disabled: boolean;
  onPrepare: () => void;
}) {
  const verdict = verdictStyle(candidate);
  const sourceBadge = sourceRequirementBadge(candidate.source_requirement);
  return (
    <article className="space-y-2.5 rounded-xl border border-line bg-app/50 p-3.5 transition-colors hover:border-line-strong">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <h4 className="font-display text-sm font-semibold text-ink">{candidate.title}</h4>
          <p className="truncate font-mono text-[10px] text-faint">{candidate.path}</p>
        </div>
        <span
          className={`shrink-0 rounded-md border px-1.5 py-0.5 font-mono text-[10px] font-medium ${verdict.className}`}
        >
          {verdict.label}
        </span>
      </div>

      <div className="flex flex-wrap gap-1">
        {sourceBadge && (
          <span
            title={sourceBadge.reason}
            className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono text-[10px] ${sourceBadge.className}`}
          >
            {sourceBadge.shortLabel}
          </span>
        )}
        {candidate.year && <span className={chipClass}>{candidate.year}</span>}
        <span className={chipClass}>{candidate.topic || "web"}</span>
        {candidate.assessment?.writeup_reviewed && (
          <span className={chipClass}>writeup signals</span>
        )}
        {candidate.hosting_adapter && (
          <span className="inline-flex items-center gap-1 rounded-md border border-accent/30 bg-accent-soft px-1.5 py-0.5 font-mono text-[10px] text-accent">
            {candidate.hosting_adapter.components.length}-service adapter
          </span>
        )}
      </div>

      <p className="line-clamp-3 text-xs leading-5 text-muted">
        {(candidate.description ?? "").replace(/\s+/g, " ").trim()}
      </p>

      {candidate.hosting_adapter && <Topology topology={candidate.hosting_adapter} ready={false} />}

      {candidate.assessment && candidate.assessment.reasons.length > 0 && (
        <ul className="space-y-1 rounded-lg bg-card/80 px-2.5 py-2 text-[11px] leading-4.5 text-muted">
          {candidate.assessment.reasons.slice(0, 3).map((reason) => (
            <li key={reason} className="flex items-start gap-1.5">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-accent" />
              <span>{reason}</span>
            </li>
          ))}
        </ul>
      )}

      <button type="button" className={`${primaryBtn} w-full`} disabled={disabled} onClick={onPrepare}>
        <Icon name="play" className="h-3 w-3" />
        Prepare &amp; launch local lab
      </button>
    </article>
  );
}

function ActiveCard({
  sessionId,
  ctf,
  busy,
  writable,
  configured,
  flag,
  setFlag,
  wrongFlagTick,
  preferredToolTab,
  onHint,
  onStop,
  onLaunch,
  onFlag,
  onCaptureToNotebook,
}: {
  sessionId: string;
  ctf: LiveCtf;
  busy: boolean;
  writable: boolean;
  configured: boolean;
  flag: string;
  setFlag: (value: string) => void;
  wrongFlagTick?: number;
  preferredToolTab?: { key: number; tab: "overview" | "repeater" | "source" } | null;
  onHint: () => void;
  onStop: () => void;
  onLaunch: () => void;
  onFlag: () => void;
  onCaptureToNotebook?: (draft: { title: string; kind: string; content: string }) => void;
}) {
  const { toast } = useToast();
  const localUrl = safeLocalLabUrl(ctf.lab_url);
  const [launchConsent, setLaunchConsent] = useState(false);
  const [confirmStop, setConfirmStop] = useState(false);
  const [copiedUrl, setCopiedUrl] = useState(false);
  const [toolTab, setToolTab] = useState<"overview" | "repeater" | "source" | "codec">("overview");
  const [injectedHeader, setInjectedHeader] = useState<{ key: number; headerLine: string } | null>(null);
  const injectSeq = useRef(0);
  const appliedToolTabKey = useRef<number | null>(null);
  useEffect(() => {
    setLaunchConsent(false);
    setConfirmStop(false);
    setToolTab("overview");
  }, [ctf.id, ctf.lab_status]);

  useEffect(() => {
    if (!preferredToolTab || appliedToolTabKey.current === preferredToolTab.key) return;
    appliedToolTabKey.current = preferredToolTab.key;
    setToolTab(preferredToolTab.tab);
  }, [preferredToolTab]);

  async function copyUrl() {
    if (!localUrl) return;
    try {
      await navigator.clipboard.writeText(localUrl);
      setCopiedUrl(true);
      toast({ title: "Lab URL copied", detail: localUrl, tone: "success", durationMs: 2200 });
      window.setTimeout(() => setCopiedUrl(false), 1600);
    } catch {
      toast({ title: "Clipboard unavailable", tone: "warn" });
    }
  }

  const remaining = timeUntil(ctf.expires_at);
  const currentStep = stepIndex(ctf.build?.stage);
  const isRunning = ctf.lab_status === "running";
  const isStarting = ctf.lab_status === "starting";
  const defaultProbePath =
    (ctf.challenge as unknown as { default_probe_path?: string }).default_probe_path ?? "/";
  const sourceBadge = sourceRequirementBadge(ctf.source_requirement);

  return (
    <article
      className={`ops-card space-y-3.5 rounded-xl border bg-app/50 p-3.5 ${
        isRunning ? "border-success/40" : "border-line-strong"
      }`}
      aria-label="Active CTF challenge"
    >
      <div className="flex items-start gap-2.5">
        <div className="min-w-0 flex-1">
          <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
            <span
              className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                isRunning
                  ? "border-success/30 bg-success/10 text-success"
                  : isStarting
                    ? "border-accent/30 bg-accent-soft text-accent"
                    : "border-warn/30 bg-warn/10 text-warn"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  isRunning
                    ? "bg-success"
                    : isStarting
                      ? "animate-pulse bg-accent"
                      : "bg-warn"
                }`}
              />
              {isRunning ? "Live" : ctf.lab_status.replaceAll("_", " ")}
            </span>
            {sourceBadge && (
              <span
                title={sourceBadge.reason}
                className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono text-[10px] ${sourceBadge.className}`}
              >
                {sourceBadge.shortLabel}
              </span>
            )}
            {ctf.challenge.year && <span className={chipClass}>{ctf.challenge.year}</span>}
            <span className={chipClass}>{ctf.challenge.topic || "web"}</span>
            <span className={chipClass}>{ctf.runtime_mode.replaceAll("_", " ")}</span>
          </div>
          <h4 className="font-display text-base font-bold text-ink">{ctf.challenge.title}</h4>
          <p className="truncate font-mono text-[10px] text-faint">{ctf.challenge.path}</p>
        </div>

        <div className="shrink-0 rounded-lg border border-line bg-card px-2.5 py-1.5 text-center">
          <p className="font-mono text-lg leading-none font-bold text-accent">{ctf.points}</p>
          <p className="mt-0.5 font-mono text-[9px] text-faint uppercase">pts</p>
        </div>
      </div>

      {isRunning && localUrl && (
        <div className="space-y-1.5">
          <div className="flex gap-1.5">
            <a
              href={localUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="ops-card flex min-w-0 flex-1 items-center justify-center gap-2 rounded-lg bg-accent px-3 py-2.5 text-xs font-semibold text-on-accent shadow-xs transition-colors hover:bg-accent-hover"
            >
              <Icon name="external" className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate">Open local challenge</span>
              <span className="hidden font-mono text-[10px] opacity-80 sm:inline">
                ({localUrl.replace(/^https?:\/\//, "").replace(/\/$/, "")})
              </span>
            </a>
            <button
              type="button"
              onClick={() => void copyUrl()}
              title={`Copy ${localUrl}`}
              aria-label="Copy local challenge URL"
              className="inline-flex w-10 shrink-0 items-center justify-center rounded-lg border border-line bg-card text-muted transition-colors hover:border-line-strong hover:text-ink"
            >
              <Icon name={copiedUrl ? "check" : "copy"} className={`h-3.5 w-3.5 ${copiedUrl ? "text-success" : ""}`} />
            </button>
          </div>
          <div className="flex items-center justify-between font-mono text-[10px] text-faint">
            <span>
              {ctf.build?.profile === "ai_docker"
                ? "AI Docker · localhost"
                : "Loopback isolated · no internet"}
            </span>
            {remaining && <span>Expires in {remaining}</span>}
          </div>
          {ctf.build?.profile === "ai_docker" && ctf.build.message && (
            <p className="rounded-lg border border-line bg-card/70 px-2.5 py-2 text-[11px] leading-4.5 text-muted">
              {ctf.build.message}
            </p>
          )}
        </div>
      )}

      {!isRunning && (
        <div className="space-y-2.5 rounded-lg border border-line bg-card p-3">
          {isStarting && (
            <div className="space-y-2">
              <div className="grid grid-cols-6 gap-1">
                {BUILD_STEPS.map((step, index) => {
                  const done = index < currentStep;
                  const activeStep = index === currentStep;
                  return (
                    <div key={step.id} className="space-y-1">
                      <div
                        className={`h-1.5 rounded-full transition-colors ${
                          done
                            ? "bg-success"
                            : activeStep
                              ? "animate-pulse bg-accent"
                              : "bg-hover"
                        }`}
                      />
                      <p
                        className={`text-center font-mono text-[9px] ${
                          activeStep ? "font-semibold text-accent" : done ? "text-success" : "text-faint"
                        }`}
                      >
                        {step.label}
                      </p>
                    </div>
                  );
                })}
              </div>
              {ctf.build?.message && (
                <p role="status" className="text-xs text-muted">
                  {ctf.build.message}
                </p>
              )}
            </div>
          )}

          {!isStarting && (
            <>
              <p className="text-xs font-semibold text-ink">
                {ctf.lab_status === "failed" ? "Preparation failed" : "Lab not running"}
              </p>
              {(ctf.build?.error || ctf.setup_required) && (
                <p role="alert" className="text-xs text-warn">
                  {ctf.build?.error ?? ctf.setup_required}
                </p>
              )}
              <label className="flex cursor-pointer items-start gap-2 text-[11px] leading-4 text-muted">
                <input
                  type="checkbox"
                  className="mt-0.5 accent-accent"
                  checked={launchConsent}
                  onChange={(event) => setLaunchConsent(event.target.checked)}
                />
                <span>
                  Approve local Docker build/run (AI manages Dockerfile/Compose directly;
                  acknowledges rootful Docker if rootless is unavailable).
                </span>
              </label>
              <button
                type="button"
                className={`${primaryBtn} w-full`}
                disabled={busy || !writable || !launchConsent}
                onClick={onLaunch}
              >
                <Icon name="play" className="h-3 w-3" />
                {ctf.lab_status === "failed" ? "Retry preparation" : "Prepare & start local lab"}
              </button>
            </>
          )}
        </div>
      )}

      {isRunning && (
        <div className="grid grid-cols-4 gap-1 rounded-xl border border-line bg-card/85 p-1">
          {(
            [
              { id: "overview" as const, label: "Controls", icon: "flag" as const },
              { id: "repeater" as const, label: "Repeater", icon: "terminal" as const },
              { id: "source" as const, label: `Src (${ctf.source_files.length})`, icon: "code" as const },
              { id: "codec" as const, label: "Codec", icon: "key" as const },
            ]
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setToolTab(item.id)}
              className={`inline-flex items-center justify-center gap-1 rounded-lg px-1.5 py-1 font-mono text-[10px] font-medium transition-all ${
                toolTab === item.id
                  ? "bg-accent-soft text-accent"
                  : "text-faint hover:text-ink"
              }`}
            >
              <Icon name={item.icon} className="h-3 w-3 shrink-0" />
              <span className="truncate">{item.label}</span>
            </button>
          ))}
        </div>
      )}

      {isRunning && toolTab === "repeater" && (
        <HttpRepeater
          sessionId={sessionId}
          liveId={ctf.id}
          labUrl={localUrl}
          defaultPath={defaultProbePath}
          injectedHeader={injectedHeader}
          onCaptureToNotebook={onCaptureToNotebook}
        />
      )}

      {isRunning && toolTab === "codec" && (
        <CodecInspector
          onSendHeader={(headerLine) => {
            injectSeq.current += 1;
            setInjectedHeader({ key: injectSeq.current, headerLine });
            setToolTab("repeater");
          }}
          onCaptureToNotebook={onCaptureToNotebook}
        />
      )}

      {isRunning && toolTab === "source" && (
        <SourceExplorer
          sessionId={sessionId}
          liveId={ctf.id}
          files={ctf.source_files}
          sourceRequirement={ctf.source_requirement}
          writable={writable}
          onCaptureToNotebook={onCaptureToNotebook}
        />
      )}

      {(!isRunning || toolTab === "overview") && (
        <>
          <details className="rounded-lg border border-line bg-card/60 px-3 py-2">
            <summary className="cursor-pointer font-mono text-[11px] font-medium text-muted">
              Challenge brief
            </summary>
            <p className="mt-2 whitespace-pre-wrap text-xs leading-5 text-muted">
              {(ctf.challenge as unknown as { summary?: string }).summary || ctf.challenge.description}
            </p>
          </details>

          {ctf.topology && <Topology topology={ctf.topology} ready={isRunning} />}

          <form
            key={`flag-form-${wrongFlagTick ?? 0}`}
            className={`ops-card space-y-2 rounded-xl border border-line bg-card p-3 ${
              (wrongFlagTick ?? 0) > 0 ? "animate-shake border-warn/45" : ""
            }`}
            onSubmit={(event) => {
              event.preventDefault();
              onFlag();
            }}
          >
            <div className="flex items-center justify-between">
              <label htmlFor="live-flag-input" className="font-mono text-[10px] font-semibold tracking-wider text-muted uppercase">
                Submit private flag
              </label>
              <span className="font-mono text-[10px] text-faint">Never sent to AI</span>
            </div>
            <div className="flex gap-1.5">
              <input
                id="live-flag-input"
                className={`${fieldClass} font-mono`}
                maxLength={512}
                autoComplete="off"
                value={flag}
                onChange={(event) => setFlag(event.target.value)}
                placeholder="noesis{…}"
              />
              <button
                type="submit"
                className={`${primaryBtn} shrink-0`}
                disabled={busy || !writable || !flag.trim() || !ctf.flag_check_ready}
              >
                <Icon name="flag" className="h-3.5 w-3.5" />
                Verify
              </button>
            </div>
            {!ctf.flag_check_ready && (
              <p className="text-[11px] text-faint">Flag verification activates once the lab is running.</p>
            )}
          </form>

          <div className="flex items-center gap-2">
            {confirmStop ? (
              <>
                <span className="min-w-0 flex-1 font-mono text-[10.5px] text-danger">
                  Stop &amp; remove lab?
                </span>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setConfirmStop(false);
                    onStop();
                  }}
                  className="inline-flex items-center gap-1 rounded-lg border border-danger/50 bg-danger/15 px-3 py-1.5 text-xs font-semibold text-danger transition-colors hover:bg-danger/25 disabled:opacity-40"
                >
                  Confirm stop
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmStop(false)}
                  className={outlineBtn}
                >
                  Cancel
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className={`${outlineBtn} flex-1 border-warn/30 text-warn hover:border-warn/60 hover:text-warn`}
                  disabled={busy || !writable || !configured}
                  onClick={onHint}
                >
                  Short hint (−{ctf.hint_cost} pts)
                </button>
                <button
                  type="button"
                  className={`${outlineBtn} hover:border-danger/50 hover:text-danger`}
                  disabled={busy}
                  onClick={() => setConfirmStop(true)}
                >
                  <Icon name="stop" className="h-3 w-3" />
                  Stop
                </button>
              </>
            )}
          </div>
          <p className="font-mono text-[10px] text-faint">
            {ctf.hints_used} hint{ctf.hints_used === 1 ? "" : "s"} used · game points only
          </p>
        </>
      )}

      {!isRunning && ctf.source_files.length > 0 && (
        <details className="rounded-lg border border-line bg-card/50 p-3">
          <summary className="cursor-pointer font-mono text-[11px] font-medium text-muted">
            Source &amp; spoiler options ({ctf.source_files.length} files)
          </summary>
          <div className="mt-2.5">
            <SourceExplorer
              sessionId={sessionId}
              liveId={ctf.id}
              files={ctf.source_files}
              sourceRequirement={ctf.source_requirement}
              writable={writable}
              onCaptureToNotebook={onCaptureToNotebook}
            />
          </div>
        </details>
      )}
    </article>
  );
}

function Topology({
  topology,
  ready,
}: {
  topology: NonNullable<LiveCtf["topology"]>;
  ready: boolean;
}) {
  return (
    <section className="space-y-2 rounded-lg border border-line bg-card p-2.5" aria-label="Lab topology">
      <div className="flex items-center justify-between gap-2">
        <h5 className="font-mono text-[11px] font-semibold text-ink">{topology.name}</h5>
        <span className={chipClass}>{ready ? "Checks passed" : "Pinned adapter"}</span>
      </div>
      <div className="grid grid-cols-3 gap-1.5">
        {topology.components.map((component) => (
          <div key={component.name} className="rounded-md bg-app p-2">
            <p className="truncate text-[11px] font-medium text-ink">{component.name}</p>
            <p className="mt-0.5 truncate font-mono text-[9px] text-faint">
              {component.public ? "loopback" : "internal"}
            </p>
          </div>
        ))}
      </div>
      <details>
        <summary className="cursor-pointer font-mono text-[10px] text-faint">
          Isolation &amp; compatibility details
        </summary>
        <ul className="mt-1.5 ml-4 list-disc space-y-1 text-[11px] text-faint">
          {topology.adaptations.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </details>
    </section>
  );
}
