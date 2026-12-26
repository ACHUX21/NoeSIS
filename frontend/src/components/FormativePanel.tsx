import { useEffect, useRef, useState } from "react";
import {
  bindFormativeRubric,
  fetchFormativeEvidence,
  fetchFormativeFeedback,
  fetchSavedFormativeReview,
  reviewFormativeEvidence,
} from "../lib/api";
import { errorMessage } from "../lib/format";
import { LearningRequestKeys } from "../lib/learning";
import { feedbackValue } from "../lib/formative";
import type { FormativeFeedback } from "../types";
import { Icon } from "./icons";
import { useToast } from "./ToastHost";

const outlineBtn =
  "inline-flex items-center justify-center gap-1.5 rounded-lg border border-line bg-app/60 px-2.5 py-1.5 text-xs font-medium text-muted transition-colors hover:border-line-strong hover:text-ink disabled:cursor-not-allowed disabled:opacity-40";
const primaryBtn =
  "inline-flex items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40";
const fieldClass =
  "w-full rounded-lg border border-line bg-app px-3 py-2 text-xs text-ink outline-none transition-colors placeholder:text-faint focus:border-accent";

interface Props {
  sessionId: string;
  attemptId: string;
  writable: boolean;
  refreshKey?: number;
  onBusyChange: (busy: boolean) => void;
  onRequestExaminer?: () => void;
}

function judgmentTone(judgment: string): string {
  if (judgment === "demonstrated") return "border-success/30 bg-success/10 text-success";
  if (judgment === "partial") return "border-warn/30 bg-warn/10 text-warn";
  if (judgment === "not_demonstrated") return "border-danger/30 bg-danger/10 text-danger";
  return "border-line bg-card text-faint";
}

export default function FormativePanel({
  sessionId,
  attemptId,
  writable,
  refreshKey,
  onBusyChange,
  onRequestExaminer,
}: Props) {
  const { toast } = useToast();
  const [data, setData] = useState<FormativeFeedback | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<{ label: string; content: string } | null>(null);
  const keys = useRef(new LearningRequestKeys());
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  useEffect(() => {
    onBusyChange(busy);
    return () => onBusyChange(false);
  }, [busy, onBusyChange]);

  useEffect(() => {
    let disposed = false;
    void fetchFormativeFeedback(sessionId, attemptId)
      .then((value) => {
        if (!disposed) {
          setData(value);
          setError(null);
        }
      })
      .catch((failure) => {
        if (!disposed) setError(errorMessage(failure));
      });
    return () => {
      disposed = true;
    };
  }, [sessionId, attemptId, refreshKey]);

  async function mutate(
    operation: string,
    payload: object,
    action: (key: string) => Promise<unknown>,
  ) {
    if (busy || !writable) return;
    setBusy(true);
    setError(null);
    try {
      await action(keys.current.for(operation, payload));
      const value = await fetchFormativeFeedback(sessionId, attemptId);
      if (alive.current) {
        setData(value);
        keys.current.complete(operation);
      }
    } catch (failure) {
      if (alive.current) setError(errorMessage(failure));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  const rubric = data?.rubric ?? data?.available_rubric;

  return (
    <section aria-label="Formative rubric feedback" className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h4 className="font-display text-sm font-semibold text-ink">Formative rubric</h4>
          <p className="font-mono text-[10px] text-faint">
            Self-reviewed theory &amp; methodology feedback
          </p>
        </div>
        <button
          type="button"
          className="rounded-lg border border-line bg-app p-1.5 text-muted transition-colors hover:border-line-strong hover:text-ink disabled:opacity-40"
          disabled={busy}
          aria-label="Refresh rubric feedback"
          onClick={() => {
            void fetchFormativeFeedback(sessionId, attemptId)
              .then((value) => {
                if (alive.current) {
                  setData(value);
                  setError(null);
                }
              })
              .catch((failure) => {
                if (alive.current) setError(errorMessage(failure));
              });
          }}
        >
          <Icon name="refresh" className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
        </button>
      </div>

      {error && (
        <p role="alert" className="rounded-lg border border-warn/30 bg-warn/10 px-3 py-2 text-xs text-warn">
          {error}
        </p>
      )}
      {!data && !error && (
        <div className="space-y-2.5" role="status" aria-label="Loading rubric state">
          <div className="ops-shimmer h-10 rounded-xl" />
          <div className="ops-shimmer h-28 rounded-xl" />
        </div>
      )}

      {data?.status === "not_attached" && (
        <div className="space-y-2.5 rounded-xl border border-line bg-app/50 p-3.5">
          {rubric ? (
            <>
              <p className="text-xs leading-5 text-muted">
                Attach the frozen <span className="font-mono text-ink">{rubric.version}</span>{" "}
                rubric so the Examiner can propose criterion-level feedback on your reasoning.
              </p>
              <button
                type="button"
                className={`${primaryBtn} w-full`}
                disabled={!writable || busy}
                onClick={() => {
                  const payload = { rubric_hash: rubric.revision_hash };
                  void mutate("bind", payload, async (request_id) => {
                    await bindFormativeRubric(sessionId, attemptId, { ...payload, request_id });
                    toast({ title: "Formative rubric attached", detail: rubric.version, tone: "success" });
                  });
                }}
              >
                <Icon name="clipboard" className="h-3.5 w-3.5" />
                Attach formative rubric
              </button>
            </>
          ) : (
            <p className="text-xs text-faint">
              No rubric is available for this attempt&apos;s competency version.
            </p>
          )}
        </div>
      )}

      {data?.status === "attached" && (
        <div className="space-y-3">
          {data.calculation?.blocked_reason && (
            <p className="rounded-lg border border-warn/30 bg-warn/10 px-3 py-2 text-xs text-warn">
              Values withheld ({data.calculation.blocked_reason.replaceAll("_", " ")}). Not a
              learner failure.
            </p>
          )}

          <div className="space-y-2.5" aria-label="Formative calculation">
            {data.calculation?.skills.map((skill) => {
              const activeDims = skill.dimensions.filter((d) => d.required_criteria > 0);
              const unassessedDims = skill.dimensions.filter((d) => d.required_criteria === 0);
              return (
                <div
                  key={skill.skill_id}
                  className="space-y-2.5 rounded-xl border border-line bg-app/50 p-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-ink">{skill.skill_id}</span>
                    <span className="rounded-md border border-line bg-card px-1.5 py-0.5 font-mono text-[10px] text-faint">
                      {skill.assessed_weight_percent}% policy weight
                    </span>
                  </div>

                  <div className="grid grid-cols-2 gap-2">
                    {activeDims.map((dim) => {
                      const pct = dim.value ?? 0;
                      const known = dim.value !== null;
                      return (
                        <div key={dim.id} className="rounded-lg border border-line bg-card p-2.5">
                          <div className="flex items-center justify-between text-[11px]">
                            <span className="capitalize text-muted">{dim.id}</span>
                            <span
                              className={`font-mono font-semibold ${
                                known ? "text-accent" : "text-faint"
                              }`}
                            >
                              {feedbackValue(dim.value)}
                            </span>
                          </div>
                          <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-hover">
                            <div
                              className={`h-full rounded-full ${known ? "bg-accent" : "bg-transparent"}`}
                              style={{ width: `${known ? pct : 0}%` }}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  {unassessedDims.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {unassessedDims.map((dim) => (
                        <span
                          key={dim.id}
                          className="rounded border border-line/70 bg-card/50 px-1.5 py-0.5 font-mono text-[9px] text-faint"
                        >
                          {dim.id}: unknown
                        </span>
                      ))}
                    </div>
                  )}

                  <details className="text-[11px] text-faint">
                    <summary className="cursor-pointer font-mono text-[10px]">
                      Criterion breakdown ({skill.criteria.length})
                    </summary>
                    <div className="mt-1.5 space-y-1">
                      {skill.criteria.map((criterion) => (
                        <div
                          key={criterion.criterion_id}
                          className="flex items-center justify-between gap-2 font-mono text-[10px]"
                        >
                          <span className="truncate text-muted">
                            {criterion.criterion_id.replaceAll("_", " ")}
                          </span>
                          <span className="shrink-0 text-ink">
                            {criterion.value ?? "unknown"}
                          </span>
                        </div>
                      ))}
                    </div>
                  </details>
                </div>
              );
            })}
          </div>

          {!data.proposals.length ? (
            <div className="space-y-2 rounded-xl border border-dashed border-line bg-app/30 p-3.5 text-center">
              <p className="text-xs text-muted">
                Rubric attached. Explain your hypothesis and observations in chat, then ask the
                Examiner to review them.
              </p>
              {onRequestExaminer && (
                <button
                  type="button"
                  disabled={!writable}
                  onClick={onRequestExaminer}
                  className={outlineBtn}
                >
                  Ask Examiner for rubric feedback
                </button>
              )}
            </div>
          ) : (
            <div className="space-y-2.5">
              {data.proposals.map((proposal) => {
                const latest = data.reviews
                  .filter((review) => review.submission.proposal_id === proposal.id)
                  .at(-1);
                return (
                  <ReviewCard
                    key={proposal.id}
                    proposal={proposal}
                    latest={latest}
                    disabled={!writable || busy}
                    onEvidence={(ref) => {
                      void fetchFormativeEvidence(sessionId, attemptId, ref)
                        .then((value) => {
                          if (alive.current) {
                            setPreview({ label: `Cited evidence · ${ref}`, content: value.content });
                          }
                        })
                        .catch((failure) => {
                          if (alive.current) setError(errorMessage(failure));
                        });
                    }}
                    onReview={(decision, rationale) => {
                      const payload = {
                        proposal_id: proposal.id,
                        decision,
                        rationale,
                        supersedes: latest?.id ?? null,
                        acknowledge_self_review: true as const,
                      };
                      void mutate(`review-${proposal.id}`, payload, (request_id) =>
                        reviewFormativeEvidence(sessionId, attemptId, { ...payload, request_id }),
                      );
                    }}
                  />
                );
              })}
            </div>
          )}
        </div>
      )}

      {preview && (
        <div className="space-y-2 rounded-xl border border-line-strong bg-app p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="truncate font-mono text-[10px] text-accent">{preview.label}</span>
            <button
              type="button"
              onClick={() => setPreview(null)}
              className="rounded p-1 text-faint hover:bg-hover hover:text-ink"
              aria-label="Close preview"
            >
              <Icon name="x" className="h-3.5 w-3.5" />
            </button>
          </div>
          <pre className="max-h-52 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px] leading-5 text-muted">
            {preview.content}
          </pre>
        </div>
      )}

      {rubric && (
        <details className="rounded-lg border border-line bg-app/40 p-2.5">
          <summary className="cursor-pointer font-mono text-[10px] font-medium text-muted">
            Rubric specification &amp; limits · {rubric.version}
          </summary>
          <div className="mt-2 space-y-2 text-[11px] text-muted">
            <p className="text-faint">{rubric.review.limitations}</p>
            {rubric.criteria.map((criterion) => (
              <div key={criterion.id} className="rounded-md bg-card p-2">
                <p className="font-mono text-[10px] font-semibold text-ink">
                  {criterion.id.replaceAll("_", " ")} · {criterion.dimension}
                </p>
                <p className="mt-0.5 text-[11px]">{criterion.description}</p>
              </div>
            ))}
            <p className="break-all font-mono text-[9px] text-faint">
              hash {rubric.revision_hash}
            </p>
          </div>
        </details>
      )}

      {Boolean(data?.reviews.length) && (
        <details className="rounded-lg border border-line bg-app/40 p-2.5 text-[11px] text-faint">
          <summary className="cursor-pointer font-mono text-[10px] font-medium text-muted">
            Review history ({data?.reviews.length})
          </summary>
          <div className="mt-2 space-y-2">
            {data?.reviews.map((review) => (
              <div key={review.id} className="space-y-1 rounded-md bg-card p-2">
                <p className="font-mono text-[10px] text-ink">
                  {review.submission.decision.replaceAll("_", " ")} ·{" "}
                  {new Date(review.created_at).toLocaleString()}
                </p>
                <p className="text-xs text-muted">{review.submission.rationale}</p>
                <button
                  type="button"
                  className="font-mono text-[10px] text-accent hover:underline"
                  onClick={() => {
                    void fetchSavedFormativeReview(sessionId, attemptId, review.id)
                      .then((value) => {
                        if (alive.current) {
                          setPreview({
                            label: `Saved review · ${review.id}`,
                            content: JSON.stringify(value, null, 2),
                          });
                        }
                      })
                      .catch((failure) => {
                        if (alive.current) setError(errorMessage(failure));
                      });
                  }}
                >
                  Inspect calculation JSON
                </button>
              </div>
            ))}
          </div>
        </details>
      )}
    </section>
  );
}

function ReviewCard({
  proposal,
  latest,
  disabled,
  onEvidence,
  onReview,
}: {
  proposal: FormativeFeedback["proposals"][number];
  latest?: FormativeFeedback["reviews"][number];
  disabled: boolean;
  onEvidence: (ref: string) => void;
  onReview: (decision: "accept_guided_feedback" | "reject", rationale: string) => void;
}) {
  const [rationale, setRationale] = useState("");
  const [ack, setAck] = useState(false);

  useEffect(() => {
    setAck(false);
    setRationale("");
  }, [latest?.id]);

  return (
    <article className="space-y-2.5 rounded-xl border border-line bg-app/50 p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h5 className="font-mono text-xs font-semibold text-ink">
            Examiner · {proposal.submission.skill_id}
          </h5>
          <p className="font-mono text-[10px] text-faint">
            {proposal.evaluator.model ?? "model"} ·{" "}
            {new Date(proposal.created_at).toLocaleTimeString()}
          </p>
        </div>
        {latest && (
          <span className="shrink-0 rounded-md border border-accent/30 bg-accent-soft px-1.5 py-0.5 font-mono text-[9px] text-accent">
            {latest.submission.decision === "accept_guided_feedback" ? "accepted" : "rejected"}
          </span>
        )}
      </div>

      <div className="space-y-2">
        {proposal.submission.ratings.map((rating) => (
          <div key={rating.criterion_id} className="space-y-1 rounded-lg bg-card p-2.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs font-medium text-ink">
                {rating.criterion_id.replaceAll("_", " ")}
              </span>
              <span
                className={`rounded border px-1.5 py-0.5 font-mono text-[9px] ${judgmentTone(rating.judgment)}`}
              >
                {rating.judgment.replaceAll("_", " ")}
              </span>
              <span className="ml-auto font-mono text-[9px] text-faint">
                unc: {rating.uncertainty}
              </span>
            </div>
            <p className="text-xs leading-5 text-muted">{rating.rationale}</p>
            <div className="flex flex-wrap gap-1.5 pt-0.5">
              {rating.evidence_refs.map((ref) => (
                <button
                  key={ref}
                  type="button"
                  className="font-mono text-[10px] text-accent hover:underline"
                  onClick={() => onEvidence(ref)}
                >
                  cite:{ref.slice(0, 14)}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>

      <textarea
        className={fieldClass}
        rows={2}
        maxLength={2000}
        placeholder="Brief self-review rationale…"
        value={rationale}
        onChange={(event) => {
          setRationale(event.target.value);
          setAck(false);
        }}
      />

      <label className="flex cursor-pointer items-start gap-2 text-[11px] leading-4 text-muted">
        <input
          type="checkbox"
          className="mt-0.5 accent-accent"
          checked={ack}
          onChange={(event) => setAck(event.target.checked)}
        />
        <span>I reviewed the citations (self-review, not independent mastery).</span>
      </label>

      <div className="flex gap-1.5">
        <button
          type="button"
          className={`${primaryBtn} flex-1`}
          disabled={disabled || !ack || !rationale.trim()}
          onClick={() => onReview("accept_guided_feedback", rationale)}
        >
          Accept feedback
        </button>
        <button
          type="button"
          className={outlineBtn}
          disabled={disabled || !ack || !rationale.trim()}
          onClick={() => onReview("reject", rationale)}
        >
          Reject
        </button>
      </div>
    </article>
  );
}
