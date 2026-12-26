import { lazy, Suspense, useEffect, useRef, useState } from "react";
import {
  addArtifact,
  addExposure,
  closeAttempt,
  fetchArtifact,
  fetchAssistance,
  fetchLearningRecords,
  fetchLiveCtfs,
  fetchSkillCatalog,
  startAttempt,
} from "../lib/api";
import { buildSessionWriteupMarkdown } from "../lib/export-writeup";
import { errorMessage } from "../lib/format";
import { LearningRequestKeys } from "../lib/learning";
import type { LearningRecords, LiveCtf, SkillCatalog } from "../types";
import { Icon } from "./icons";
import { useToast } from "./ToastHost";
import CodecInspector from "./workbench/CodecInspector";
import NotebookTab, { type ArtifactDraft } from "./workbench/NotebookTab";
import SessionTimelineModal from "./workbench/SessionTimelineModal";

const LiveCtfPanel = lazy(() => import("./LiveCtfPanel"));
const FormativePanel = lazy(() => import("./FormativePanel"));

export type DockTab = "lab" | "notebook" | "rubric";

const fieldClass =
  "w-full rounded-lg border border-line bg-app px-3 py-2 text-xs text-ink outline-none transition-colors placeholder:text-faint focus:border-accent";
const primaryBtn =
  "inline-flex items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40";

interface WorkbenchDockProps {
  sessionId?: string;
  goal: string;
  runtimeStatus?: string;
  refreshKey?: number;
  busy: boolean;
  configured: boolean;
  tab: DockTab;
  expanded?: boolean;
  onToggleExpand?: () => void;
  onTabChange: (tab: DockTab) => void;
  onClose: () => void;
  onOpenSkills: () => void;
  onCreateSession: (goal: string) => Promise<void>;
  onHint: () => void;
  onRequestExaminer: () => void;
  onDraftPrompt?: (prompt: string) => void;
  onActiveLabChange: (active: LiveCtf | null) => void;
  onLabMutated: () => void;
  activeLab: LiveCtf | null;
  onRecommendationsChange?: (count: number) => void;
  preferredLabView?: { key: number; view: "live" | "drills" | "discover" | "history" } | null;
  preferredToolTab?: { key: number; tab: "overview" | "repeater" | "source" } | null;
  externalArtifactDraft?: ArtifactDraft | null;
}

export default function WorkbenchDock({
  sessionId,
  goal,
  runtimeStatus,
  refreshKey,
  busy,
  configured,
  tab,
  expanded = false,
  onToggleExpand,
  onTabChange,
  onClose,
  onOpenSkills,
  onCreateSession,
  onHint,
  onRequestExaminer,
  onDraftPrompt,
  onActiveLabChange,
  onLabMutated,
  activeLab,
  onRecommendationsChange,
  preferredLabView,
  preferredToolTab,
  externalArtifactDraft,
}: WorkbenchDockProps) {
  const { toast } = useToast();
  const [policyOpen, setPolicyOpen] = useState(false);
  const [codecOpen, setCodecOpen] = useState(false);
  const [timelineOpen, setTimelineOpen] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [catalog, setCatalog] = useState<SkillCatalog | null>(null);
  const [records, setRecords] = useState<LearningRecords | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [formativeBusy, setFormativeBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<{ label: string; content: string } | null>(null);
  const [offlineGoal, setOfflineGoal] = useState("");
  const [artifactDraft, setArtifactDraft] = useState<ArtifactDraft | null>(null);
  const draftSeq = useRef(0);
  const appliedExternalKey = useRef<number | null>(null);
  const keys = useRef(new LearningRequestKeys());
  const scope = useRef(sessionId);
  scope.current = sessionId;

  async function refreshRecords(id: string) {
    const result = await fetchLearningRecords(id);
    if (scope.current !== id) return;
    setRecords(result);
    setSelectedId((selected) =>
      result.attempts.some((a) => a.id === selected)
        ? selected
        : result.active_attempt_id ?? result.attempts[0]?.id ?? null,
    );
  }

  useEffect(() => {
    let disposed = false;
    void fetchSkillCatalog()
      .then((result) => {
        if (!disposed) setCatalog(result);
      })
      .catch(() => {});
    return () => {
      disposed = true;
    };
  }, []);

  useEffect(() => {
    setRecords(null);
    setSelectedId(null);
    setPreview(null);
    setError(null);
    setArtifactDraft(null);
    keys.current = new LearningRequestKeys();
  }, [sessionId]);

  useEffect(() => {
    if (!externalArtifactDraft || appliedExternalKey.current === externalArtifactDraft.key) return;
    appliedExternalKey.current = externalArtifactDraft.key;
    setArtifactDraft(externalArtifactDraft);
    toast({ title: "Loaded into Notebook draft", detail: externalArtifactDraft.title, tone: "info" });
  }, [externalArtifactDraft, toast]);

  useEffect(() => {
    if (sessionId) {
      void refreshRecords(sessionId).catch((failure) => setError(errorMessage(failure)));
    }
  }, [sessionId, refreshKey, activeLab?.id, activeLab?.status]);

  const attempt = records?.attempts.find((item) => item.id === selectedId) ?? null;
  const writable =
    records !== null && !busy && !pending && !formativeBusy && runtimeStatus === "waiting";
  const labWritable = !busy && runtimeStatus === "waiting";
  const artifactCount = attempt?.artifacts.length ?? 0;

  async function mutate(
    operation: string,
    payload: object,
    action: (requestId: string) => Promise<unknown>,
  ) {
    if (!sessionId || !writable) return false;
    const id = sessionId;
    setPending(true);
    setError(null);
    try {
      await action(keys.current.for(operation, payload));
      await refreshRecords(id);
      if (scope.current === id) keys.current.complete(operation);
      return scope.current === id;
    } catch (failure) {
      if (scope.current === id) setError(errorMessage(failure));
      return false;
    } finally {
      setPending(false);
    }
  }

  function captureArtifact(draft: { title: string; kind: string; content: string }) {
    draftSeq.current += 1;
    setArtifactDraft({ key: draftSeq.current, ...draft });
    onTabChange("notebook");
  }

  function openDebriefFor(challengeTitle: string) {
    captureArtifact({
      title: `Debrief: ${challengeTitle}`,
      kind: "reflection",
      content: "Root cause:\n\nExploit / hypothesis that worked:\n\nHow to remediate:\n",
    });
  }

  async function exportWriteup() {
    if (!sessionId || exporting) return;
    setExporting(true);
    try {
      const [liveState, latestRecords] = await Promise.all([
        fetchLiveCtfs(sessionId).catch(() => null),
        fetchLearningRecords(sessionId).catch(() => records),
      ]);
      const artifactContents: Record<string, string> = {};
      const artifacts = (latestRecords?.attempts ?? []).flatMap((a) => a.artifacts);
      await Promise.all(
        artifacts.slice(0, 25).map(async (art) => {
          try {
            const loaded = await fetchArtifact(sessionId, art.id);
            artifactContents[art.id] = loaded.content;
          } catch {
            // Leave digest summary when content is unavailable
          }
        }),
      );
      const md = buildSessionWriteupMarkdown({
        title: goal || "NoeSIS Session",
        goal,
        sessionId,
        ctfs: liveState?.ctfs ?? [],
        records: latestRecords,
        artifactContents,
      });
      const slug = (goal || "noesis-writeup")
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "")
        .slice(0, 48) || "noesis-writeup";
      const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `${slug}.md`;
      anchor.click();
      URL.revokeObjectURL(url);
      toast({ title: "Writeup exported", detail: `${slug}.md`, tone: "success" });
    } catch (failure) {
      toast({ title: "Export failed", detail: errorMessage(failure), tone: "danger" });
    } finally {
      setExporting(false);
    }
  }

  return (
    <aside className="flex h-full flex-col bg-sidebar/95" aria-label="Session workbench">
      <header className="ops-header flex h-13 shrink-0 items-center gap-2 border-b border-line px-3.5">
        <span className="font-mono text-[11px] font-semibold tracking-[0.14em] text-ink uppercase">
          Workbench
        </span>
        <button
          type="button"
          onClick={() => setPolicyOpen((value) => !value)}
          className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
            policyOpen
              ? "border-accent/40 bg-accent-soft text-accent"
              : "border-line bg-card text-faint hover:text-ink"
          }`}
          title="Evidence & assessment policy"
        >
          <Icon name="info" className="h-3 w-3" />
          Guided
        </button>
        <div className="ml-auto flex items-center gap-1">
          {sessionId && (
            <>
              <button
                type="button"
                onClick={() => setCodecOpen((v) => !v)}
                className={`rounded-md p-1.5 transition-colors ${
                  codecOpen
                    ? "bg-accent-soft text-accent"
                    : "text-muted hover:bg-hover hover:text-ink"
                }`}
                aria-label="Toggle Codec & JWT Inspector"
                title="Codec & JWT Inspector"
              >
                <Icon name="key" className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setTimelineOpen(true)}
                className="rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink"
                aria-label="Open session audit timeline"
                title="Session audit timeline"
              >
                <Icon name="clock" className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                disabled={exporting}
                onClick={() => void exportWriteup()}
                className="rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink disabled:opacity-40"
                aria-label="Export session writeup as Markdown"
                title="Export Markdown writeup"
              >
                <Icon name="file-text" className="h-3.5 w-3.5" />
              </button>
            </>
          )}
          {onToggleExpand && (
            <button
              type="button"
              onClick={onToggleExpand}
              className="hidden rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink xl:inline-flex"
              aria-label={expanded ? "Restore workbench width" : "Expand workbench width"}
              title={expanded ? "Restore width" : "Expand width"}
            >
              <Icon name={expanded ? "minimize" : "maximize"} className="h-3.5 w-3.5" />
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink"
            aria-label="Close workbench dock"
            title="Hide workbench (Ctrl/⌘+\)"
          >
            <Icon name="x" className="h-4 w-4" />
          </button>
        </div>
      </header>

      {codecOpen && (
        <div className="shrink-0 max-h-[55%] overflow-y-auto border-b border-line bg-card/70 p-3.5">
          <div className="mb-2 flex items-center justify-between">
            <span className="font-mono text-[10px] font-semibold tracking-[0.14em] text-accent uppercase">
              Codec &amp; JWT Inspector
            </span>
            <button
              type="button"
              onClick={() => setCodecOpen(false)}
              className="rounded p-0.5 text-faint hover:text-ink"
              aria-label="Close Codec Inspector"
            >
              <Icon name="x" className="h-3.5 w-3.5" />
            </button>
          </div>
          <CodecInspector onCaptureToNotebook={sessionId ? captureArtifact : undefined} />
        </div>
      )}

      {policyOpen && (
        <div className="shrink-0 space-y-1.5 border-b border-line bg-card px-3.5 py-2.5 text-[11px] leading-5 text-muted">
          <p className="font-semibold text-ink">Evidence policy</p>
          <p>
            NoeSIS tracks guided practice, artifacts, and self-reviewed rubric feedback—never
            unverified proficiency scores. Missing evidence stays{" "}
            <strong className="text-ink">unknown</strong>, never zero.
          </p>
          <button
            type="button"
            onClick={onOpenSkills}
            className="font-mono text-[10px] text-accent hover:underline"
          >
            Open full Skill Map →
          </button>
        </div>
      )}

      {!sessionId ? (
        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          <div className="space-y-3 rounded-xl border border-line bg-card p-4">
            <div className="flex items-center gap-2">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent-soft text-accent">
                <Icon name="book" className="h-4 w-4" />
              </span>
              <div>
                <h3 className="font-display text-sm font-semibold text-ink">
                  Start an offline session
                </h3>
                <p className="text-[11px] text-faint">No AI call required</p>
              </div>
            </div>
            <p className="text-xs leading-5 text-muted">
              Create a server-owned guided session immediately to launch instant web drills, use
              the HTTP Repeater, or track an external challenge.
            </p>
            {error && (
              <p role="alert" className="text-xs text-warn">
                {error}
              </p>
            )}
            <form
              className="space-y-2.5"
              onSubmit={(event) => {
                event.preventDefault();
                if (!offlineGoal.trim()) return;
                setPending(true);
                setError(null);
                void onCreateSession(offlineGoal.trim())
                  .then(() => setOfflineGoal(""))
                  .catch((failure) => setError(errorMessage(failure)))
                  .finally(() => setPending(false));
              }}
            >
              <label className="block text-[11px] font-medium text-muted">
                Learning goal
                <input
                  className={`${fieldClass} mt-1`}
                  required
                  maxLength={2000}
                  placeholder="e.g. Practice DOM XSS & CSP bypasses"
                  value={offlineGoal}
                  onChange={(event) => setOfflineGoal(event.target.value)}
                />
              </label>
              <button
                type="submit"
                className={`${primaryBtn} w-full`}
                disabled={pending || !offlineGoal.trim()}
              >
                {pending ? "Creating…" : "Create guided session"}
              </button>
            </form>
          </div>
        </div>
      ) : (
        <>
          <div className="shrink-0 border-b border-line px-3 py-2">
            <div
              className="grid grid-cols-3 gap-1 rounded-xl border border-line bg-app/80 p-1"
              role="tablist"
              aria-label="Workbench sections"
            >
              {(
                [
                  {
                    id: "lab" as const,
                    label: "Lab",
                    icon: "terminal" as const,
                    badge: activeLab
                      ? activeLab.lab_status === "running"
                        ? "live"
                        : "1"
                      : null,
                  },
                  {
                    id: "notebook" as const,
                    label: "Notebook",
                    icon: "book" as const,
                    badge: artifactCount > 0 ? String(artifactCount) : null,
                  },
                  {
                    id: "rubric" as const,
                    label: "Rubric",
                    icon: "clipboard" as const,
                    badge: null,
                  },
                ]
              ).map((item) => {
                const selected = tab === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    onClick={() => onTabChange(item.id)}
                    className={`flex items-center justify-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-medium transition-all ${
                      selected
                        ? "ops-card bg-card text-ink shadow-xs"
                        : "text-muted hover:text-ink"
                    }`}
                  >
                    <Icon
                      name={item.icon}
                      className={`h-3.5 w-3.5 ${selected ? "text-accent" : ""}`}
                    />
                    <span>{item.label}</span>
                    {item.badge === "live" ? (
                      <span className="h-1.5 w-1.5 rounded-full bg-success ring-2 ring-success/25" />
                    ) : item.badge ? (
                      <span className="rounded bg-app px-1 font-mono text-[9px] text-faint">
                        {item.badge}
                      </span>
                    ) : null}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-3.5">
            {tab === "lab" && (
              <Suspense
                fallback={
                  <div className="space-y-3" role="status" aria-label="Loading lab cockpit">
                    <div className="ops-shimmer h-8 rounded-lg" />
                    <div className="ops-shimmer h-36 rounded-xl" />
                    <div className="ops-shimmer h-28 rounded-xl" />
                  </div>
                }
              >
                <LiveCtfPanel
                  key={sessionId}
                  sessionId={sessionId}
                  goal={goal}
                  refreshKey={refreshKey}
                  writable={labWritable}
                  configured={configured}
                  onHint={onHint}
                  onActiveChange={onActiveLabChange}
                  onLabMutated={onLabMutated}
                  onOpenDebrief={openDebriefFor}
                  onCaptureToNotebook={captureArtifact}
                  onRecommendationsChange={onRecommendationsChange}
                  preferredSubView={preferredLabView}
                  preferredToolTab={preferredToolTab}
                />
              </Suspense>
            )}

            {tab === "notebook" && (
              <NotebookTab
                catalog={catalog}
                records={records}
                attempt={attempt}
                selectedId={selectedId}
                onSelectAttempt={(id) => {
                  setSelectedId(id);
                  setPreview(null);
                }}
                writable={writable}
                runtimeStatus={runtimeStatus}
                error={error}
                preview={preview}
                onClearPreview={() => setPreview(null)}
                artifactDraft={artifactDraft}
                onDraftPrompt={onDraftPrompt}
                onOpenRubric={() => onTabChange("rubric")}
                onOpenArtifact={(artifactId, label) => {
                  void fetchArtifact(sessionId, artifactId)
                    .then((item) => setPreview({ label, content: item.content }))
                    .catch((failure) => setError(errorMessage(failure)));
                }}
                onOpenAssistance={(attemptId, hintId, label) => {
                  void fetchAssistance(sessionId, attemptId, hintId)
                    .then((item) =>
                      setPreview({
                        label,
                        content:
                          item.content ??
                          `${item.initial_excerpt}\n\n(${item.content_status})`,
                      }),
                    )
                    .catch((failure) => setError(errorMessage(failure)));
                }}
                onSubmitArtifact={async (data) => {
                  if (!attempt) return false;
                  const payload = { ...data, reviewed_for_secrets: true as const };
                  const ok = await mutate("artifact", payload, (request_id) =>
                    addArtifact(sessionId, attempt.id, { ...payload, request_id }),
                  );
                  if (ok) {
                    toast({ title: "Saved to Notebook", detail: data.title, tone: "success" });
                  }
                  return ok;
                }}
                onSubmitExposure={(data) => {
                  if (!attempt) return Promise.resolve(false);
                  return mutate("exposure", data, (request_id) =>
                    addExposure(sessionId, attempt.id, { ...data, request_id }),
                  );
                }}
                onCloseAttempt={(reflection) => {
                  if (!attempt) return Promise.resolve(false);
                  const payload = { outcome: "stopped", reflection };
                  return mutate("close", payload, (request_id) =>
                    closeAttempt(sessionId, attempt.id, { ...payload, request_id }),
                  );
                }}
                onStartAttempt={(data) => {
                  const payload = { ...data, authorized: true as const };
                  return mutate("attempt", payload, (request_id) =>
                    startAttempt(sessionId, { ...payload, request_id }),
                  );
                }}
              />
            )}

            {tab === "rubric" && (
              <div className="space-y-3">
                {attempt ? (
                  <Suspense
                    fallback={
                      <div className="space-y-2.5" role="status" aria-label="Loading rubric">
                        <div className="ops-shimmer h-10 rounded-xl" />
                        <div className="ops-shimmer h-28 rounded-xl" />
                      </div>
                    }
                  >
                    <FormativePanel
                      sessionId={sessionId}
                      attemptId={attempt.id}
                      writable={writable}
                      refreshKey={refreshKey}
                      onBusyChange={setFormativeBusy}
                      onRequestExaminer={onRequestExaminer}
                    />
                  </Suspense>
                ) : (
                  <div className="rounded-xl border border-dashed border-line bg-card/40 px-4 py-8 text-center">
                    <span className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-xl border border-line bg-card text-faint">
                      <Icon name="clipboard" className="h-5 w-5" />
                    </span>
                    <p className="font-display text-sm font-semibold text-ink">No active attempt</p>
                    <p className="mt-1 text-xs text-faint">
                      Launch an instant drill, start a live lab, or track a manual challenge to
                      attach a formative rubric.
                    </p>
                    <button
                      type="button"
                      onClick={() => onTabChange("lab")}
                      className={`${primaryBtn} mt-4`}
                    >
                      Go to Lab tab
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        </>
      )}

      {sessionId && (
        <SessionTimelineModal
          open={timelineOpen}
          sessionId={sessionId}
          onClose={() => setTimelineOpen(false)}
        />
      )}
    </aside>
  );
}
