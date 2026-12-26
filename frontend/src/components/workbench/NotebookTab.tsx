import { useEffect, useState } from "react";
import type { ChallengeAttempt, LearningRecords, SkillCatalog } from "../../types";
import { Icon } from "../icons";

const fieldClass =
  "w-full rounded-lg border border-line bg-app px-3 py-2 text-xs text-ink outline-none transition-colors placeholder:text-faint focus:border-accent";
const outlineBtn =
  "inline-flex items-center justify-center gap-1.5 rounded-lg border border-line bg-app/60 px-2.5 py-1.5 text-xs font-medium text-muted transition-colors hover:border-line-strong hover:text-ink disabled:cursor-not-allowed disabled:opacity-40";
const primaryBtn =
  "inline-flex items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40";

export interface ArtifactDraft {
  key: number;
  title: string;
  kind: string;
  content: string;
}

interface NotebookTabProps {
  catalog: SkillCatalog | null;
  records: LearningRecords | null;
  attempt: ChallengeAttempt | null;
  selectedId: string | null;
  onSelectAttempt: (id: string) => void;
  writable: boolean;
  runtimeStatus?: string;
  error: string | null;
  preview: { label: string; content: string } | null;
  onClearPreview: () => void;
  onOpenArtifact: (artifactId: string, title: string) => void;
  onOpenAssistance: (attemptId: string, hintId: string, label: string) => void;
  onSubmitArtifact: (data: {
    title: string;
    kind: string;
    content: string;
    share_with_agents: boolean;
  }) => Promise<boolean>;
  onSubmitExposure: (data: { kind: string; notes: string }) => Promise<boolean>;
  onCloseAttempt: (reflection: string) => Promise<boolean>;
  onStartAttempt: (data: {
    title: string;
    challenge_key: string;
    challenge_version: string | null;
    family_key: string | null;
    objective: string;
    skill_ids: string[];
    prior_exposure: "unknown" | "no_known_exposure" | "known_exposure";
  }) => Promise<boolean>;
  onDraftPrompt?: (prompt: string) => void;
  onOpenRubric: () => void;
  artifactDraft?: ArtifactDraft | null;
}

export default function NotebookTab({
  catalog,
  records,
  attempt,
  selectedId,
  onSelectAttempt,
  writable,
  runtimeStatus,
  error,
  preview,
  onClearPreview,
  onOpenArtifact,
  onOpenAssistance,
  onSubmitArtifact,
  onSubmitExposure,
  onCloseAttempt,
  onStartAttempt,
  onDraftPrompt,
  onOpenRubric,
  artifactDraft,
}: NotebookTabProps) {
  const [title, setTitle] = useState("");
  const [challengeKey, setChallengeKey] = useState("");
  const [version, setVersion] = useState("");
  const [family, setFamily] = useState("");
  const [objective, setObjective] = useState("");
  const [skills, setSkills] = useState<string[]>([]);
  const [prior, setPrior] = useState<"unknown" | "no_known_exposure" | "known_exposure">("unknown");
  const [authorized, setAuthorized] = useState(false);

  const [artifactTitle, setArtifactTitle] = useState("");
  const [artifactKind, setArtifactKind] = useState("note");
  const [content, setContent] = useState("");
  const [reviewed, setReviewed] = useState(false);
  const [shared, setShared] = useState(true);

  const [exposure, setExposure] = useState("external_assistance");
  const [exposureNotes, setExposureNotes] = useState("");
  const [reflection, setReflection] = useState("");

  useEffect(() => {
    if (!artifactDraft) return;
    setArtifactTitle(artifactDraft.title);
    setArtifactKind(artifactDraft.kind);
    setContent(artifactDraft.content);
    setReviewed(false);
    setShared(true);
  }, [artifactDraft]);

  return (
    <div className="space-y-3.5">
      {error && (
        <p
          role="alert"
          className="rounded-lg border border-warn/30 bg-warn/10 px-3 py-2 text-xs text-warn"
        >
          {error}
        </p>
      )}

      {runtimeStatus !== "waiting" && (
        <p className="rounded-lg border border-line bg-card px-3 py-2 text-[11px] text-faint">
          Resume this session and wait for active tasks to edit notes or attempts.
        </p>
      )}

      {records && records.attempts.length > 1 && (
        <label className="block font-mono text-[10px] text-faint">
          Attempt
          <select
            className={`${fieldClass} mt-1`}
            value={selectedId ?? ""}
            onChange={(event) => onSelectAttempt(event.target.value)}
          >
            {records.attempts.map((item) => (
              <option key={item.id} value={item.id}>
                {item.title} ({item.status})
              </option>
            ))}
          </select>
        </label>
      )}

      {attempt ? (
        <div className="space-y-3">
          <div className="ops-card space-y-1.5 rounded-xl border border-line bg-card p-3">
            <div className="flex items-start justify-between gap-2">
              <h4 className="font-display text-sm font-semibold text-ink">{attempt.title}</h4>
              <span
                className={`shrink-0 rounded-md border px-1.5 py-0.5 font-mono text-[10px] uppercase ${
                  attempt.status === "active"
                    ? "border-accent/30 bg-accent-soft text-accent"
                    : "border-line bg-app text-faint"
                }`}
              >
                {attempt.status}
              </span>
            </div>
            <p className="text-xs leading-5 text-muted">{attempt.objective}</p>
            <div className="flex flex-wrap gap-1 pt-0.5">
              {attempt.skill_ids.map((id) => (
                <span
                  key={id}
                  className="rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[10px] text-faint"
                >
                  {id}
                </span>
              ))}
              <span className="rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[10px] text-faint">
                {attempt.assistance.length} assists
              </span>
              <span className="rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[10px] text-faint">
                {attempt.artifacts.length} notes
              </span>
            </div>
          </div>

          <form
            className="ops-card space-y-2.5 rounded-xl border border-line bg-card p-3"
            onSubmit={(event) => {
              event.preventDefault();
              void onSubmitArtifact({
                title: artifactTitle,
                kind: artifactKind,
                content,
                share_with_agents: shared,
              }).then((ok) => {
                if (ok) {
                  setArtifactTitle("");
                  setContent("");
                  setReviewed(false);
                }
              });
            }}
          >
            <h5 className="font-mono text-[10px] font-semibold tracking-[0.14em] text-faint uppercase">
              Quick capture / evidence note
            </h5>
            <div className="grid grid-cols-[1fr_auto] gap-2">
              <input
                aria-label="Note title"
                placeholder="Note title"
                className={fieldClass}
                value={artifactTitle}
                onChange={(event) => setArtifactTitle(event.target.value)}
                required
                maxLength={120}
              />
              <select
                aria-label="Note kind"
                className="rounded-lg border border-line bg-app px-2 py-2 font-mono text-[10px] text-ink focus:border-accent focus:outline-none"
                value={artifactKind}
                onChange={(event) => setArtifactKind(event.target.value)}
              >
                <option value="note">note</option>
                <option value="http_exchange">http</option>
                <option value="code_snippet">code</option>
                <option value="command_output">output</option>
                <option value="reflection">debrief</option>
              </select>
            </div>
            <textarea
              aria-label="Note content"
              placeholder="Paste redacted HTTP exchanges, payloads, root-cause notes…"
              className={`${fieldClass} min-h-24 resize-y font-mono text-[11px]`}
              value={content}
              onChange={(event) => setContent(event.target.value)}
              required
              maxLength={65536}
            />
            <label className="flex cursor-pointer items-start gap-2 text-[11px] text-muted">
              <input
                type="checkbox"
                className="mt-0.5 accent-accent"
                checked={reviewed}
                onChange={(event) => setReviewed(event.target.checked)}
              />
              <span>Reviewed: no credentials, real tokens, or secrets included.</span>
            </label>
            <label className="flex cursor-pointer items-start gap-2 text-[11px] text-muted">
              <input
                type="checkbox"
                className="mt-0.5 accent-accent"
                checked={shared}
                onChange={(event) => setShared(event.target.checked)}
              />
              <span>Allow Mentor &amp; Examiner to inspect this note</span>
            </label>
            <button
              type="submit"
              className={`${primaryBtn} w-full`}
              disabled={!writable || !reviewed || !artifactTitle.trim() || !content.trim()}
            >
              Save artifact
            </button>
          </form>

          {attempt.artifacts.length > 0 && (
            <div className="space-y-1.5">
              <h5 className="font-mono text-[10px] font-semibold tracking-[0.14em] text-faint uppercase">
                Saved artifacts ({attempt.artifacts.length})
              </h5>
              {attempt.artifacts.map((artifact) => (
                <div
                  key={artifact.id}
                  className="rounded-lg border border-line bg-card/70 p-2.5 text-xs transition-colors hover:border-line-strong"
                >
                  <button
                    type="button"
                    onClick={() => onOpenArtifact(artifact.id, artifact.title)}
                    className="flex w-full items-center gap-2 text-left"
                  >
                    <Icon name="book" className="h-3.5 w-3.5 shrink-0 text-accent" />
                    <span className="min-w-0 flex-1 truncate font-medium text-ink">
                      {artifact.title}
                    </span>
                    <span className="rounded bg-app px-1.5 py-0.5 font-mono text-[9px] text-faint">
                      {artifact.share_with_agents ? "shared" : "private"}
                    </span>
                  </button>
                  {onDraftPrompt && (
                    <div className="mt-2 flex gap-1.5 border-t border-line/60 pt-2">
                      <button
                        type="button"
                        disabled={!artifact.share_with_agents}
                        title={
                          artifact.share_with_agents
                            ? "Draft a Mentor review prompt referencing this artifact"
                            : "Enable sharing on new artifacts to send them to agents"
                        }
                        onClick={() =>
                          onDraftPrompt(
                            `Review my shared artifact "${artifact.title}" (${artifact.kind}, ref ${artifact.id}) for attempt "${attempt.title}". Point out blind spots in my hypothesis and what to test next—without giving the flag.`,
                          )
                        }
                        className="flex-1 rounded border border-line bg-app px-2 py-1 font-mono text-[10px] text-muted transition-colors hover:border-accent/40 hover:text-accent disabled:opacity-35"
                      >
                        Ask Mentor
                      </button>
                      <button
                        type="button"
                        disabled={!artifact.share_with_agents}
                        title={
                          artifact.share_with_agents
                            ? "Draft an Examiner evaluation request citing this artifact"
                            : "Enable sharing on new artifacts to send them to agents"
                        }
                        onClick={() => {
                          onDraftPrompt(
                            `Evaluate my reasoning in shared artifact "${artifact.title}" (ref ${artifact.id}) against the rubric criteria for ${attempt.skill_ids.join(", ")}.`,
                          );
                          onOpenRubric();
                        }}
                        className="flex-1 rounded border border-line bg-app px-2 py-1 font-mono text-[10px] text-muted transition-colors hover:border-warn/40 hover:text-warn disabled:opacity-35"
                      >
                        Send to Examiner
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {preview && (
            <div className="rounded-xl border border-line bg-app p-3">
              <div className="mb-1.5 flex items-center justify-between gap-2">
                <span className="truncate font-mono text-[10px] font-semibold text-ink">
                  {preview.label}
                </span>
                <button
                  type="button"
                  onClick={onClearPreview}
                  className="text-faint hover:text-ink"
                  aria-label="Close preview"
                >
                  <Icon name="x" className="h-3.5 w-3.5" />
                </button>
              </div>
              <pre className="max-h-48 overflow-auto font-mono text-[11px] leading-5 whitespace-pre-wrap text-muted">
                {preview.content}
              </pre>
            </div>
          )}

          {(attempt.assistance.length > 0 || attempt.exposures.length > 0) && (
            <details className="rounded-xl border border-line bg-card p-3 text-xs">
              <summary className="cursor-pointer font-mono text-[10px] font-semibold tracking-[0.12em] text-faint uppercase">
                Exposure &amp; assistance log ({attempt.assistance.length + attempt.exposures.length})
              </summary>
              <div className="mt-2.5 space-y-1.5">
                {attempt.exposures.map((item) => (
                  <div
                    key={item.id}
                    className="flex items-center justify-between gap-2 rounded bg-app px-2 py-1 font-mono text-[10px] text-muted"
                  >
                    <span className="truncate">{item.kind.replaceAll("_", " ")}</span>
                    <span className="shrink-0 text-faint">{item.provenance}</span>
                  </div>
                ))}
                {attempt.assistance.map((hint) => (
                  <button
                    key={hint.id}
                    type="button"
                    onClick={() => onOpenAssistance(attempt.id, hint.id, `${hint.channel} output`)}
                    className="flex w-full items-center justify-between gap-2 rounded bg-app px-2 py-1 text-left font-mono text-[10px] text-accent hover:bg-hover"
                  >
                    <span className="truncate">{hint.channel}</span>
                    <span className="shrink-0 text-faint">{hint.content_status}</span>
                  </button>
                ))}
              </div>
            </details>
          )}

          {attempt.status === "active" && (
            <details className="rounded-xl border border-line bg-card p-3 text-xs">
              <summary className="cursor-pointer font-mono text-[10px] font-semibold tracking-[0.12em] text-faint uppercase">
                Log exposure / close attempt
              </summary>
              <div className="mt-3 space-y-3">
                <form
                  className="space-y-2"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void onSubmitExposure({ kind: exposure, notes: exposureNotes }).then((ok) => {
                      if (ok) setExposureNotes("");
                    });
                  }}
                >
                  <select
                    aria-label="Exposure type"
                    className={fieldClass}
                    value={exposure}
                    onChange={(event) => setExposure(event.target.value)}
                  >
                    <option value="external_assistance">External assistance</option>
                    <option value="potential_solution_exposure">Possible solution exposure</option>
                    <option value="prior_exposure_reported">Prior exposure</option>
                  </select>
                  <input
                    aria-label="Exposure notes"
                    className={fieldClass}
                    value={exposureNotes}
                    onChange={(event) => setExposureNotes(event.target.value)}
                    placeholder="Source / context note"
                    maxLength={1000}
                  />
                  <button type="submit" className={outlineBtn} disabled={!writable}>
                    Log exposure
                  </button>
                </form>

                <form
                  className="space-y-2 border-t border-line pt-3"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void onCloseAttempt(reflection).then((ok) => {
                      if (ok) setReflection("");
                    });
                  }}
                >
                  <textarea
                    aria-label="Closing reflection"
                    className={`${fieldClass} min-h-16`}
                    value={reflection}
                    onChange={(event) => setReflection(event.target.value)}
                    placeholder="Closing reflection (optional)"
                    maxLength={4000}
                  />
                  <button type="submit" className={outlineBtn} disabled={!writable}>
                    Close attempt
                  </button>
                </form>
              </div>
            </details>
          )}
        </div>
      ) : (
        <form
          className="space-y-2.5 rounded-xl border border-line bg-card p-3.5"
          onSubmit={(event) => {
            event.preventDefault();
            void onStartAttempt({
              title,
              challenge_key: challengeKey,
              challenge_version: version.trim() || null,
              family_key: family.trim() || null,
              objective,
              skill_ids: skills,
              prior_exposure: prior,
            }).then((ok) => {
              if (ok) {
                setTitle("");
                setChallengeKey("");
                setVersion("");
                setFamily("");
                setObjective("");
                setSkills([]);
                setAuthorized(false);
              }
            });
          }}
        >
          <div>
            <h4 className="font-display text-sm font-semibold text-ink">
              Track an external challenge
            </h4>
            <p className="mt-0.5 text-[11px] text-faint">
              Or launch an instant lab / archive challenge from the Lab tab.
            </p>
          </div>
          <input
            aria-label="Challenge title"
            placeholder="Challenge title"
            className={fieldClass}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            required
            maxLength={200}
          />
          <input
            aria-label="Stable challenge key"
            placeholder="Stable key (e.g. portswigger:sqli-1)"
            className={`${fieldClass} font-mono`}
            value={challengeKey}
            onChange={(event) => setChallengeKey(event.target.value)}
            required
            pattern={"[a-zA-Z0-9][a-zA-Z0-9._:\\/\\-]*"}
          />
          <div className="grid grid-cols-2 gap-2">
            <input
              aria-label="Version"
              placeholder="Version (opt)"
              className={fieldClass}
              value={version}
              onChange={(event) => setVersion(event.target.value)}
            />
            <input
              aria-label="Family"
              placeholder="Family (opt)"
              className={`${fieldClass} font-mono`}
              value={family}
              onChange={(event) => setFamily(event.target.value)}
              pattern={"[a-zA-Z0-9][a-zA-Z0-9._:\\/\\-]*"}
            />
          </div>
          <textarea
            aria-label="Learning objective"
            placeholder="What specific mechanism or skill are you practicing?"
            className={`${fieldClass} min-h-16`}
            value={objective}
            onChange={(event) => setObjective(event.target.value)}
            required
            maxLength={1000}
          />
          <fieldset className="space-y-1.5">
            <legend className="font-mono text-[10px] font-semibold tracking-wider text-faint uppercase">
              Target skills ({skills.length}/5)
            </legend>
            <div className="max-h-36 space-y-1 overflow-y-auto rounded-lg border border-line bg-app p-2">
              {catalog?.skills
                .filter((skill) => skill.criteria.length > 0)
                .map((skill) => (
                  <label
                    key={skill.id}
                    className="flex cursor-pointer items-center gap-2 text-[11px] text-muted hover:text-ink"
                  >
                    <input
                      type="checkbox"
                      className="accent-accent"
                      checked={skills.includes(skill.id)}
                      onChange={(event) =>
                        setSkills((current) =>
                          event.target.checked
                            ? current.length < 5
                              ? [...current, skill.id]
                              : current
                            : current.filter((item) => item !== skill.id),
                        )
                      }
                    />
                    <span className="truncate">{skill.name}</span>
                  </label>
                ))}
            </div>
          </fieldset>
          <select
            aria-label="Prior exposure"
            className={fieldClass}
            value={prior}
            onChange={(event) => setPrior(event.target.value as typeof prior)}
          >
            <option value="unknown">Prior exposure: Unknown</option>
            <option value="no_known_exposure">Prior exposure: None known</option>
            <option value="known_exposure">Prior exposure: Previously seen</option>
          </select>
          <label className="flex cursor-pointer items-start gap-2 text-[11px] text-muted">
            <input
              type="checkbox"
              className="mt-0.5 accent-accent"
              checked={authorized}
              onChange={(event) => setAuthorized(event.target.checked)}
            />
            <span>I am authorized to practice on this target.</span>
          </label>
          <button
            type="submit"
            className={`${primaryBtn} w-full`}
            disabled={!writable || !authorized || !skills.length}
          >
            Start tracked attempt
          </button>
        </form>
      )}
    </div>
  );
}
