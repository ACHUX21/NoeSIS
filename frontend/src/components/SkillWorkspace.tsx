import { useEffect, useMemo, useRef, useState } from "react";
import { fetchArtifactIntegrity, fetchSkillOverview } from "../lib/api";
import { errorMessage } from "../lib/format";
import {
  evidenceCountLabel,
  filterSkillEvidence,
  type SkillFilter,
} from "../lib/skill-workspace";
import type { ArtifactIntegrityReport, SkillEvidence, SkillOverview } from "../types";
import SkillGraph from "./SkillGraph";
import { Icon } from "./icons";

const outlineBtn =
  "inline-flex items-center justify-center gap-1.5 rounded-lg border border-line bg-card px-3 py-1.5 text-xs font-medium text-muted transition-colors hover:border-line-strong hover:text-ink disabled:cursor-not-allowed disabled:opacity-40";
const primaryBtn =
  "inline-flex items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40";

const FOUNDATION_IDS = new Set([
  "web.http",
  "web.authentication",
  "web.authorization",
]);

function evidenceTone(evidenceClass: string): string {
  if (evidenceClass === "learner_reviewed_guided_feedback") {
    return "border-success/35 bg-success/10 text-success";
  }
  if (evidenceClass === "formative_rubric_bound" || evidenceClass === "assisted_challenge_completion") {
    return "border-accent/35 bg-accent-soft text-accent";
  }
  if (evidenceClass === "guided_practice_recorded") {
    return "border-warn/35 bg-warn/10 text-warn";
  }
  return "border-line bg-app text-faint";
}

function shortEvidenceLabel(evidenceClass: string): string {
  switch (evidenceClass) {
    case "learner_reviewed_guided_feedback":
      return "Reviewed";
    case "formative_rubric_bound":
      return "Rubric";
    case "assisted_challenge_completion":
      return "Solved";
    case "guided_practice_recorded":
      return "Practiced";
    default:
      return "No record";
  }
}

export default function SkillWorkspace({
  onOpenSession,
  onPracticeSkill,
  sidebarCollapsed,
  onToggleSidebar,
}: {
  onOpenSession: (id: string) => Promise<void>;
  onPracticeSkill: (prompt: string) => void;
  sidebarCollapsed: boolean;
  onToggleSidebar: () => void;
}) {
  const [data, setData] = useState<SkillOverview | null>(null);
  const [filter, setFilter] = useState<SkillFilter>("all");
  const [viewMode, setViewMode] = useState<"graph" | "radar" | "cards">("graph");
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [policyOpen, setPolicyOpen] = useState(false);
  const [integrity, setIntegrity] = useState<ArtifactIntegrityReport | null>(null);
  const [nextPathOpen, setNextPathOpen] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);

  useEffect(() => {
    if (!policyOpen || integrity) return;
    const controller = new AbortController();
    void fetchArtifactIntegrity(controller.signal)
      .then((res) => {
        if (alive.current && !controller.signal.aborted) setIntegrity(res);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [policyOpen, integrity]);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  useEffect(() => {
    if (!policyOpen || integrity) return;
    const controller = new AbortController();
    void fetchArtifactIntegrity(controller.signal)
      .then((res) => {
        if (alive.current && !controller.signal.aborted) setIntegrity(res);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [policyOpen, integrity]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    void fetchSkillOverview(controller.signal)
      .then((value) => {
        if (alive.current && !controller.signal.aborted) {
          setData(value);
          setSelectedId((prev) =>
            prev && value.skills.some((s) => s.id === prev)
              ? prev
              : value.recommended_next[0]?.skill_id ?? value.skills[0]?.id ?? null,
          );
        }
      })
      .catch((failure) => {
        if (alive.current && !controller.signal.aborted) setError(errorMessage(failure));
      })
      .finally(() => {
        if (alive.current && !controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [refresh]);

  async function openSession(id: string | null) {
    if (!id) return;
    setError(null);
    try {
      await onOpenSession(id);
    } catch (failure) {
      if (alive.current) setError(errorMessage(failure));
    }
  }

  const visible = useMemo(
    () => (data ? filterSkillEvidence(data.skills, filter, query) : []),
    [data, filter, query],
  );
  const visibleIds = useMemo(() => new Set(visible.map((skill) => skill.id)), [visible]);

  const groups = useMemo(() => {
    const foundations = visible.filter((s) => FOUNDATION_IDS.has(s.id));
    const applied = visible.filter((s) => !FOUNDATION_IDS.has(s.id));
    return [
      { label: "Core Foundations", hint: "HTTP, sessions & access control", items: foundations },
      { label: "Attack Surfaces & Code Review", hint: "Injection, client, server & API", items: applied },
    ].filter((group) => group.items.length > 0);
  }, [visible]);

  const selected =
    visible.find((skill) => skill.id === selectedId) ??
    data?.skills.find((skill) => skill.id === selectedId) ??
    visible[0] ??
    null;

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
        <h1 className="font-display text-base font-bold text-ink">Skill Map</h1>
        {data && (
          <span className="hidden rounded-md border border-line bg-card px-2 py-0.5 font-mono text-[10px] text-faint sm:inline-block">
            {data.ontology.version} · unassessed
          </span>
        )}
        <div className="ml-auto flex items-center gap-2">
          <button
            type="button"
            onClick={() => setPolicyOpen((value) => !value)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 font-mono text-[11px] transition-colors ${
              policyOpen
                ? "border-accent/40 bg-accent-soft text-accent"
                : "border-line bg-card text-muted hover:text-ink"
            }`}
          >
            <Icon name="info" className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Evidence policy</span>
          </button>
          <button
            type="button"
            className={outlineBtn}
            disabled={loading}
            onClick={() => setRefresh((value) => value + 1)}
          >
            <Icon name="refresh" className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-7xl space-y-5 p-4 md:p-6 lg:p-7">
          {policyOpen && data && (
            <section className="animate-fade-up space-y-3 rounded-2xl border border-accent/30 bg-card p-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="font-display text-sm font-semibold text-ink">
                    Evidence ledger policy · Unknown ≠ zero
                  </h2>
                  <p className="mt-0.5 text-xs text-muted">
                    Counts reflect recorded practice and self-reviewed feedback, never skill grades
                    or weakness ratings.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setPolicyOpen(false)}
                  className="rounded-md p-1 text-faint hover:bg-hover hover:text-ink"
                  aria-label="Close policy details"
                >
                  <Icon name="x" className="h-4 w-4" />
                </button>
              </div>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {data.system_gaps.map((gap) => (
                  <div key={gap.code} className="rounded-xl border border-line bg-app/70 p-3">
                    <p className="text-xs font-semibold text-ink">{gap.label}</p>
                    <p className="mt-1 text-[11px] leading-4.5 text-faint">{gap.detail}</p>
                  </div>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line pt-2.5 font-mono text-[10px] text-faint">
                <span>Ontology {data.ontology.version}</span>
                <span>Status: {data.ontology.status}</span>
                <span>Rubric criteria: {data.rubric_criteria.map((c) => c.dimension).join(", ")}</span>
                {integrity && (
                  <span
                    className={`ml-auto inline-flex items-center gap-1 rounded border px-1.5 py-0.5 ${
                      integrity.invalid_artifact_refs.length === 0
                        ? "border-success/30 bg-success/10 text-success"
                        : "border-danger/30 bg-danger/10 text-danger"
                    }`}
                  >
                    SHA-256 ledger: {integrity.checked} verified · {integrity.invalid_artifact_refs.length} invalid
                  </span>
                )}
              </div>
            </section>
          )}

          {data && (
            <>
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-label="Evidence summary">
                <StatCard
                  label="Competencies"
                  value={String(data.summary.observable_skills)}
                  sub={`${data.summary.skills_without_recorded_evidence} unexplored`}
                />
                <StatCard
                  label="Practiced"
                  value={String(data.summary.skills_with_guided_activity)}
                  sub={evidenceCountLabel(data.summary.distinct_guided_attempts, "guided attempt")}
                  tone="accent"
                />
                <StatCard
                  label="Rubric reviewed"
                  value={String(data.summary.skills_with_feedback_reviews)}
                  sub={evidenceCountLabel(data.summary.assisted_ctf_solves, "assisted solve")}
                  tone="success"
                />
                <StatCard
                  label="Independent exams"
                  value="Unavailable"
                  sub="Proficiency remains unassessed"
                  tone="muted"
                />
              </div>

              {data.recommended_next.length > 0 && (
                <section className="space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <button
                      type="button"
                      aria-expanded={nextPathOpen}
                      onClick={() => setNextPathOpen((v) => !v)}
                      className="inline-flex items-center gap-1.5 font-mono text-[11px] font-semibold tracking-[0.14em] text-faint uppercase transition-colors hover:text-ink"
                    >
                      <Icon
                        name="chevron-right"
                        className={`h-3 w-3 transition-transform ${nextPathOpen ? "rotate-90" : ""}`}
                      />
                      Suggested next path ({data.recommended_next.length})
                    </button>
                    <span className="font-mono text-[10px] text-faint">
                      Coverage sequence · not difficulty
                    </span>
                  </div>
                  {nextPathOpen && (
                    <div className="animate-fade-up grid gap-3 md:grid-cols-3">
                      {data.recommended_next.map((item) => (
                        <article
                          key={item.skill_id}
                          className="ops-card-interactive flex flex-col justify-between gap-3 rounded-xl border border-line bg-card p-3.5 hover:border-line-strong"
                        >
                          <div>
                            <p className="font-mono text-[10px] text-accent">{item.skill_id}</p>
                            <h3 className="mt-0.5 font-display text-sm font-semibold text-ink">
                              {item.name}
                            </h3>
                            <p className="mt-1 text-xs leading-5 text-muted">{item.reason}</p>
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            <button
                              type="button"
                              className={primaryBtn}
                              onClick={() => onPracticeSkill(item.query)}
                            >
                              Practice →
                            </button>
                            {item.session_id && (
                              <button
                                type="button"
                                className={outlineBtn}
                                onClick={() => {
                                  void openSession(item.session_id);
                                }}
                              >
                                Open chat
                              </button>
                            )}
                          </div>
                        </article>
                      ))}
                    </div>
                  )}
                </section>
              )}
            </>
          )}

          <div className="flex flex-col gap-2.5 lg:flex-row lg:items-center">
            <div className="flex flex-wrap items-center gap-2">
              <div
                role="tablist"
                aria-label="Skill view mode"
                className="inline-flex items-center gap-1 rounded-xl border border-line bg-card p-1"
              >
                {(
                  [
                    { id: "graph" as const, label: "Skill Graph" },
                    { id: "radar" as const, label: "Scaled Radar" },
                    { id: "cards" as const, label: "Cards" },
                  ]
                ).map((mode) => (
                  <button
                    key={mode.id}
                    type="button"
                    role="tab"
                    aria-selected={viewMode === mode.id}
                    onClick={() => setViewMode(mode.id)}
                    className={`rounded-lg px-2.5 py-1.5 font-mono text-[11px] transition-colors ${
                      viewMode === mode.id
                        ? "bg-accent font-semibold text-on-accent"
                        : "text-muted hover:text-ink"
                    }`}
                  >
                    {mode.label}
                  </button>
                ))}
              </div>

              <div
                role="tablist"
                aria-label="Skill evidence filters"
                className="inline-flex items-center gap-1 rounded-xl border border-line bg-card p-1"
              >
                {(["all", "needs_evidence", "practiced", "reviewed"] as const).map((value) => (
                  <button
                    key={value}
                    type="button"
                    role="tab"
                    aria-selected={filter === value}
                    onClick={() => setFilter(value)}
                    className={`rounded-lg px-2.5 py-1.5 font-mono text-[11px] transition-colors ${
                      filter === value
                        ? "bg-accent-soft font-medium text-accent"
                        : "text-muted hover:text-ink"
                    }`}
                  >
                    {value === "needs_evidence"
                      ? "No record"
                      : value[0].toUpperCase() + value.slice(1)}
                  </button>
                ))}
              </div>
            </div>

            <div className="relative flex-1">
              <Icon
                name="search"
                className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-faint"
              />
              <input
                aria-label="Search skills"
                maxLength={200}
                placeholder="Filter competencies, criteria, or gaps…"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                className="w-full rounded-xl border border-line bg-card py-2 pr-8 pl-9 text-xs text-ink outline-none placeholder:text-faint focus:border-accent"
              />
              {query && (
                <button
                  type="button"
                  onClick={() => setQuery("")}
                  className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-1 text-faint hover:text-ink"
                  aria-label="Clear search"
                >
                  <Icon name="x" className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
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
            <div className="space-y-5" role="status" aria-label="Loading competency map">
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                {[0, 1, 2, 3].map((i) => (
                  <div key={i} className="ops-shimmer h-24 rounded-xl" />
                ))}
              </div>
              <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_360px]">
                <div className="ops-shimmer h-[420px] rounded-2xl" />
                <div className="ops-shimmer h-[420px] rounded-2xl" />
              </div>
            </div>
          ) : data ? (
            visible.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-line bg-card/50 py-12 text-center">
                <Icon name="compass" className="mx-auto mb-3 h-7 w-7 text-faint" />
                <h3 className="font-display text-base font-semibold text-ink">
                  No competencies match this filter
                </h3>
                <p className="mt-1 text-xs text-muted">
                  Clear your search or switch tabs. Unrecorded evidence is not a deficiency.
                </p>
                <button
                  type="button"
                  className={`${primaryBtn} mt-4`}
                  onClick={() => {
                    setQuery("");
                    setFilter("all");
                  }}
                >
                  Reset filters
                </button>
              </div>
            ) : (
              <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_360px] xl:grid-cols-[minmax(0,1fr)_400px]">
                {viewMode === "cards" ? (
                  <div className="space-y-5">
                    {groups.map((group) => (
                      <section key={group.label} className="space-y-2.5">
                        <div className="flex items-baseline justify-between gap-2">
                          <h3 className="font-mono text-[11px] font-semibold tracking-[0.14em] text-ink uppercase">
                            {group.label}
                          </h3>
                          <span className="text-[11px] text-faint">{group.hint}</span>
                        </div>
                        <div
                          className={`grid gap-3 ${
                            group.items.length === 3 ? "sm:grid-cols-3" : "sm:grid-cols-2"
                          }`}
                        >
                          {group.items.map((skill) => {
                            const isSelected = selected?.id === skill.id;
                            return (
                              <SkillNodeCard
                                key={skill.id}
                                skill={skill}
                                selected={isSelected}
                                onSelect={() => setSelectedId(skill.id)}
                              />
                            );
                          })}
                        </div>
                      </section>
                    ))}
                  </div>
                ) : (
                  <SkillGraph
                    skills={data.skills}
                    visibleIds={visibleIds}
                    selectedId={selected?.id ?? null}
                    mode={viewMode === "radar" ? "radar" : "dag"}
                    onSelect={(id) => setSelectedId(id)}
                  />
                )}

                {selected && (
                  <div className="lg:sticky lg:top-6">
                    <SkillDossier
                      skill={selected}
                      onPractice={onPracticeSkill}
                      onOpenSession={openSession}
                      onSelectSkill={setSelectedId}
                    />
                  </div>
                )}
              </div>
            )
          ) : null}
        </div>
      </div>
    </div>
  );
}

function StatCard({
  label,
  value,
  sub,
  tone = "ink",
}: {
  label: string;
  value: string;
  sub: string;
  tone?: "ink" | "accent" | "success" | "muted";
}) {
  const toneColor =
    tone === "accent"
      ? "text-accent"
      : tone === "success"
        ? "text-success"
        : tone === "muted"
          ? "text-muted"
          : "text-ink";
  const stripTone =
    tone === "accent"
      ? "bg-accent"
      : tone === "success"
        ? "bg-success"
        : tone === "muted"
          ? "bg-line-strong"
          : "bg-purple";
  return (
    <div className="ops-card relative overflow-hidden rounded-xl border border-line bg-card p-4">
      <span aria-hidden="true" className={`absolute inset-x-0 top-0 h-[2px] opacity-65 ${stripTone}`} />
      <p className="font-mono text-[10px] tracking-wider text-faint uppercase">{label}</p>
      <p className={`mt-1 font-display text-2xl font-bold tabular-nums ${toneColor}`}>{value}</p>
      <p className="mt-1 truncate text-[11px] text-faint">{sub}</p>
    </div>
  );
}

function SkillNodeCard({
  skill,
  selected,
  onSelect,
}: {
  skill: SkillEvidence;
  selected: boolean;
  onSelect: () => void;
}) {
  const a = skill.activity;
  const stages = [
    { label: "Attempt", done: a.guided_attempts > 0 },
    { label: "Artifact", done: a.artifacts > 0 },
    { label: "Rubric", done: a.formative_rubrics > 0 },
    { label: "Reviewed", done: a.formative_reviews > 0 },
  ];

  return (
    <button
      type="button"
      onClick={onSelect}
      className={`flex w-full flex-col gap-3 rounded-xl border p-4 text-left transition-all ${
        selected
          ? "border-accent bg-card shadow-card ring-1 ring-accent/30"
          : "border-line bg-card/80 hover:border-line-strong hover:bg-card"
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate font-mono text-[10px] text-faint">{skill.id}</p>
          <h4 className="mt-0.5 font-display text-sm font-bold text-ink">{skill.name}</h4>
        </div>
        <span
          className={`shrink-0 rounded-md border px-1.5 py-0.5 font-mono text-[10px] font-medium ${evidenceTone(skill.evidence_class)}`}
        >
          {shortEvidenceLabel(skill.evidence_class)}
        </span>
      </div>

      <div className="space-y-1">
        <div className="grid grid-cols-4 gap-1">
          {stages.map((stage) => (
            <div
              key={stage.label}
              title={`${stage.label}: ${stage.done ? "recorded" : "not yet"}`}
              className={`h-1.5 rounded-full ${stage.done ? "bg-accent" : "bg-hover"}`}
            />
          ))}
        </div>
        <div className="flex items-center justify-between font-mono text-[9px] text-faint">
          <span>
            {a.guided_attempts} att · {a.artifacts} art · {a.formative_reviews} rev
          </span>
          <span>unassessed</span>
        </div>
      </div>

      {skill.prerequisite_evidence.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {skill.prerequisite_evidence.map((pre) => (
            <span
              key={pre.id}
              className="inline-flex items-center gap-1 rounded border border-line/80 bg-app px-1.5 py-0.5 font-mono text-[9px] text-faint"
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  pre.has_guided_attempt ? "bg-success" : "bg-line-strong"
                }`}
              />
              {pre.name}
            </span>
          ))}
        </div>
      )}
    </button>
  );
}

function SkillDossier({
  skill,
  onPractice,
  onOpenSession,
  onSelectSkill,
}: {
  skill: SkillEvidence;
  onPractice: (prompt: string) => void;
  onOpenSession: (id: string | null) => Promise<void>;
  onSelectSkill: (id: string) => void;
}) {
  const a = skill.activity;
  return (
    <aside
      className="ops-card space-y-3 rounded-2xl border border-line-strong bg-card p-4 shadow-card"
      aria-label={`Details for ${skill.name}`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-mono text-[10px] text-accent">{skill.id}</p>
          <h3 className="mt-0.5 font-display text-lg font-bold text-ink">{skill.name}</h3>
        </div>
        <span
          className={`shrink-0 rounded-md border px-2 py-0.5 font-mono text-[10px] font-medium ${evidenceTone(skill.evidence_class)}`}
        >
          {skill.evidence_label}
        </span>
      </div>

      <div className="grid grid-cols-3 gap-2">
        {[
          ["Attempts", a.guided_attempts],
          ["CTFs", a.assisted_ctf_runs],
          ["Solves", a.assisted_solves],
          ["Artifacts", a.artifacts],
          ["Rubrics", a.formative_rubrics],
          ["Reviews", a.formative_reviews],
        ].map(([label, value]) => (
          <div key={String(label)} className="rounded-lg border border-line bg-app/70 p-2 text-center">
            <p className="font-mono text-base font-bold text-ink">{value}</p>
            <p className="font-mono text-[9px] text-faint uppercase">{label}</p>
          </div>
        ))}
      </div>

      {skill.prerequisite_evidence.length > 0 && (
        <div>
          <h4 className="font-mono text-[10px] font-semibold tracking-wider text-faint uppercase">
            Prerequisites
          </h4>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {skill.prerequisite_evidence.map((pre) => (
              <button
                key={pre.id}
                type="button"
                onClick={() => onSelectSkill(pre.id)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-app px-2 py-1 font-mono text-[10px] text-muted transition-colors hover:border-accent/45 hover:text-accent"
                title={`Jump to ${pre.name}`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    pre.has_guided_attempt ? "bg-success" : "bg-line-strong"
                  }`}
                />
                {pre.name}
              </button>
            ))}
          </div>
        </div>
      )}

      <div>
        <h4 className="font-mono text-[10px] font-semibold tracking-wider text-faint uppercase">
          Observable criteria
        </h4>
        <ul className="mt-2 space-y-1.5 text-xs leading-5 text-muted">
          {skill.criteria.map((criterion) => (
            <li key={criterion} className="flex items-start gap-2">
              <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-accent" />
              <span>{criterion}</span>
            </li>
          ))}
        </ul>
      </div>

      <div className="rounded-xl border border-line bg-app/60 p-3">
        <div className="flex items-center justify-between gap-2">
          <h4 className="font-mono text-[10px] font-semibold tracking-wider text-ink uppercase">
            Next step · {skill.next_step.label}
          </h4>
        </div>
        <p className="mt-1 text-xs leading-5 text-muted">{skill.next_step.detail}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          {skill.next_step.action === "open_session" && skill.next_step.session_id && (
            <button
              type="button"
              className={primaryBtn}
              onClick={() => {
                void onOpenSession(skill.next_step.session_id);
              }}
            >
              Open evidence chat
            </button>
          )}
          <button
            type="button"
            className={
              skill.next_step.action === "open_session" && skill.next_step.session_id
                ? outlineBtn
                : primaryBtn
            }
            onClick={() => onPractice(skill.next_step.query)}
          >
            {skill.next_step.action === "open_session" ? "Find another lab" : "Practice this →"}
          </button>
        </div>
      </div>

      <details className="rounded-xl border border-line bg-app/40 p-3">
        <summary className="cursor-pointer font-mono text-[10px] font-semibold text-muted">
          Evidence gaps ({skill.evidence_gaps.length}) · unknown ≠ weak
        </summary>
        <ul className="mt-2 space-y-2 text-[11px] leading-4.5 text-faint">
          {skill.evidence_gaps.map((gap) => (
            <li key={gap.code}>
              <span className="font-medium text-muted">{gap.label}:</span> {gap.detail}
            </li>
          ))}
        </ul>
      </details>
    </aside>
  );
}
