import { useState } from "react";
import { safeLocalLabUrl, sourceRequirementBadge } from "../lib/live-ctfs";
import type { ArchiveCandidate, LiveCtf, SourceRequirement } from "../types";
import { useToast } from "./ToastHost";
import { Icon } from "./icons";

interface ChatChallengeCardsProps {
  challenges: ArchiveCandidate[];
  sessionId?: string;
  activeLab?: LiveCtf | null;
  writable: boolean;
  onLaunchChallenge?: (candidate: ArchiveCandidate) => Promise<void>;
  onOpenArchive?: () => void;
}

function parseEventLabel(path: string, year: number | null): string {
  const parts = path.split("/");
  // Typical path: ctfs/<Event>/<Year>/web/<Name>
  const event = parts[1]?.replaceAll("_", " ") ?? "";
  if (event && year) return `${event} · ${year}`;
  if (event) return event;
  return year ? String(year) : "CTF Archive";
}

function verdictPill(ctf: ArchiveCandidate): { label: string; className: string } {
  const verdict = ctf.assessment?.verdict;
  if (verdict === "strong") {
    return { label: "Worth playing", className: "border-success/30 bg-success/10 text-success" };
  }
  if (verdict === "worth_a_look") {
    return { label: "Promising", className: "border-accent/30 bg-accent-soft text-accent" };
  }
  return { label: "New / unproven", className: "border-line bg-app/80 text-faint" };
}

function cleanPremise(raw?: string): string {
  if (!raw) return "No challenge description provided in archive README.";
  const collapsed = raw
    .replace(/^#+\s+.*$/gm, "")
    .replace(/\[flag-shaped text redacted\]/gi, "")
    .replace(/\[external challenge link omitted\]/gi, "")
    .replace(/\s+/g, " ")
    .trim();
  if (!collapsed) return "Premise available in challenge files after launching.";
  return collapsed.length > 180 ? `${collapsed.slice(0, 177).trimEnd()}…` : collapsed;
}

export default function ChatChallengeCards({
  challenges,
  sessionId,
  activeLab,
  writable,
  onLaunchChallenge,
  onOpenArchive,
}: ChatChallengeCardsProps) {
  const { toast } = useToast();
  const [filter, setFilter] = useState<"all" | SourceRequirement["mode"]>("all");
  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const [authorized, setAuthorized] = useState(false);
  const [launchingId, setLaunchingId] = useState<string | null>(null);
  const [launchError, setLaunchError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  if (!challenges.length) return null;

  const visible =
    filter === "all"
      ? challenges
      : challenges.filter((c) => (c.source_requirement?.mode ?? "unknown") === filter);

  const countByMode = {
    required: challenges.filter((c) => c.source_requirement?.mode === "required").length,
    not_required: challenges.filter((c) => c.source_requirement?.mode === "not_required").length,
    unknown: challenges.filter((c) => (c.source_requirement?.mode ?? "unknown") === "unknown").length,
  };

  async function confirmLaunch(candidate: ArchiveCandidate) {
    if (!onLaunchChallenge || !authorized || launchingId) return;
    setLaunchingId(candidate.id);
    setLaunchError(null);
    try {
      await onLaunchChallenge(candidate);
      setConfirmingId(null);
      setAuthorized(false);
      toast({
        title: `Preparing lab: ${candidate.title}`,
        detail: "Track live build progress in the Workbench.",
        tone: "info",
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Could not launch this challenge.";
      setLaunchError(msg);
      toast({ title: "Could not launch lab", detail: msg, tone: "danger" });
    } finally {
      setLaunchingId(null);
    }
  }

  const activeUrl = activeLab ? safeLocalLabUrl(activeLab.lab_url) : null;

  return (
    <div className="mt-3 space-y-2.5" aria-label="Recommended CTF challenges">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-mono text-[10px] font-semibold tracking-wider text-faint uppercase">
            {challenges.length} challenge card{challenges.length === 1 ? "" : "s"}
          </span>
          {challenges.length >= 2 && (
            <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Filter cards by source requirement">
              {(
                [
                  { id: "all" as const, label: "All", count: challenges.length },
                  { id: "required" as const, label: "Source needed", count: countByMode.required },
                  { id: "not_required" as const, label: "No source", count: countByMode.not_required },
                  { id: "unknown" as const, label: "Unclear", count: countByMode.unknown },
                ]
              )
                .filter((opt) => opt.id === "all" || opt.count > 0)
                .map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    aria-pressed={filter === opt.id}
                    onClick={() => setFilter(opt.id)}
                    className={`rounded-full border px-2 py-0.5 font-mono text-[10px] transition-colors ${
                      filter === opt.id
                        ? "border-accent/40 bg-accent-soft text-accent"
                        : "border-line bg-card/60 text-faint hover:text-ink"
                    }`}
                  >
                    {opt.label}
                    {opt.id !== "all" ? ` · ${opt.count}` : ""}
                  </button>
                ))}
            </div>
          )}
        </div>
        {onOpenArchive && (
          <button
            type="button"
            onClick={onOpenArchive}
            className="inline-flex items-center gap-1 font-mono text-[10px] text-muted transition-colors hover:text-accent"
          >
            Open in Workbench
            <Icon name="chevron-right" className="h-3 w-3" />
          </button>
        )}
      </div>

      {launchError && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-warn/30 bg-warn/10 px-3 py-2 text-xs text-warn"
        >
          <Icon name="alert" className="h-3.5 w-3.5 shrink-0" />
          <span className="min-w-0 flex-1">{launchError}</span>
        </div>
      )}

      <div className="grid gap-2.5 sm:grid-cols-2">
        {visible.map((candidate) => {
          const verdict = verdictPill(candidate);
          const sourceBadge = sourceRequirementBadge(candidate.source_requirement);
          const isThisActive =
            activeLab &&
            activeLab.status === "active" &&
            activeLab.challenge.path === candidate.path;
          const isOtherActive = Boolean(activeLab && activeLab.status === "active" && !isThisActive);
          const isConfirming = confirmingId === candidate.id;
          const isLaunching = launchingId === candidate.id;
          const isExpanded = expandedId === candidate.id;
          const nonReadmeCount = (candidate.source_files ?? []).filter(
            (f) => f.toLowerCase() !== "readme.md",
          ).length;

          return (
            <article
              key={candidate.id}
              className={`ops-card-interactive group/card flex flex-col rounded-2xl border bg-card/85 p-3.5 ${
                isThisActive
                  ? "border-success/50 shadow-sm"
                  : "border-line hover:border-line-strong hover:bg-card"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="font-mono text-[10px] font-medium tracking-wide text-faint uppercase">
                    {parseEventLabel(candidate.path, candidate.year)}
                  </p>
                  <h4 className="mt-0.5 truncate font-display text-[14px] font-semibold text-ink">
                    {candidate.title}
                  </h4>
                </div>
                <span
                  className={`shrink-0 rounded-full border px-2 py-0.5 font-mono text-[9.5px] font-medium ${verdict.className}`}
                >
                  {verdict.label}
                </span>
              </div>

              <div className="mt-2 flex flex-wrap items-center gap-1">
                <span className="rounded-md border border-line bg-app/80 px-1.5 py-0.5 font-mono text-[10px] text-muted uppercase">
                  {candidate.topic || "web"}
                </span>
                {sourceBadge && (
                  <span
                    title={sourceBadge.reason}
                    className={`rounded-md border px-1.5 py-0.5 font-mono text-[10px] ${sourceBadge.className}`}
                  >
                    {sourceBadge.shortLabel}
                  </span>
                )}
                {candidate.hosting_adapter && (
                  <span className="rounded-md border border-accent/30 bg-accent-soft px-1.5 py-0.5 font-mono text-[10px] text-accent">
                    {candidate.hosting_adapter.components.length}-service
                  </span>
                )}
                {nonReadmeCount > 0 && (
                  <span className="rounded-md border border-line bg-app/60 px-1.5 py-0.5 font-mono text-[10px] text-faint">
                    {nonReadmeCount} file{nonReadmeCount === 1 ? "" : "s"}
                  </span>
                )}
              </div>

              <p className="mt-2.5 line-clamp-2 text-xs leading-5 text-muted">
                {cleanPremise(candidate.description)}
              </p>

              {isExpanded && (
                <div className="animate-fade-up mt-2.5 space-y-1.5 rounded-xl border border-line/80 bg-app/60 px-2.5 py-2 text-[11px] text-muted">
                  <p className="truncate font-mono text-[10px] text-faint">{candidate.path}</p>
                  {sourceBadge && <p className="leading-4.5">{sourceBadge.reason}</p>}
                  {candidate.assessment?.reasons && candidate.assessment.reasons.length > 0 && (
                    <ul className="space-y-0.5 text-[10.5px] text-faint">
                      {candidate.assessment.reasons.slice(0, 2).map((reason) => (
                        <li key={reason}>· {reason}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              {isConfirming && (
                <div className="animate-fade-up mt-3 space-y-2 rounded-xl border border-accent/30 bg-accent-soft/40 p-2.5">
                  <label className="flex cursor-pointer items-start gap-2 text-[11px] leading-4 text-ink">
                    <input
                      type="checkbox"
                      className="mt-0.5 accent-accent"
                      checked={authorized}
                      onChange={(event) => setAuthorized(event.target.checked)}
                    />
                    <span>
                      Authorize isolated local Docker build &amp; run for{" "}
                      <strong className="font-medium">{candidate.title}</strong>.
                    </span>
                  </label>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={!authorized || isLaunching || !writable}
                      onClick={() => void confirmLaunch(candidate)}
                      className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-accent px-2.5 py-1.5 text-[11px] font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      <Icon name="play" className="h-3 w-3" />
                      {isLaunching ? "Launching…" : "Confirm & launch"}
                    </button>
                    <button
                      type="button"
                      disabled={isLaunching}
                      onClick={() => {
                        setConfirmingId(null);
                        setAuthorized(false);
                      }}
                      className="rounded-lg border border-line bg-card px-2.5 py-1.5 text-[11px] text-muted hover:text-ink"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}

              <div className="mt-auto flex items-center gap-1.5 pt-3">
                {isThisActive ? (
                  activeUrl ? (
                    <a
                      href={activeUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-success px-3 py-1.5 text-[11px] font-semibold text-on-accent transition-opacity hover:opacity-90"
                    >
                      <Icon name="external" className="h-3 w-3" />
                      Open live lab
                    </a>
                  ) : (
                    <span className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-accent/35 bg-accent-soft px-3 py-1.5 font-mono text-[10.5px] font-medium text-accent">
                      <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
                      {activeLab?.lab_status === "starting" ? "Preparing lab…" : "Active in Workbench"}
                    </span>
                  )
                ) : (
                  !isConfirming && (
                    <button
                      type="button"
                      disabled={!sessionId || !onLaunchChallenge || !writable || isOtherActive || Boolean(launchingId)}
                      title={
                        isOtherActive
                          ? "Stop your active lab before launching another"
                          : "Prepare and launch this challenge in a local container"
                      }
                      onClick={() => {
                        setLaunchError(null);
                        setAuthorized(false);
                        setConfirmingId(candidate.id);
                      }}
                      className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl border border-line bg-app/80 px-3 py-1.5 text-[11px] font-semibold text-ink transition-colors hover:border-accent/50 hover:bg-accent hover:text-on-accent disabled:cursor-not-allowed disabled:opacity-45"
                    >
                      <Icon name="play" className="h-3 w-3" />
                      {isOtherActive ? "Stop active lab first" : "Launch local lab"}
                    </button>
                  )
                )}

                <button
                  type="button"
                  onClick={() => setExpandedId(isExpanded ? null : candidate.id)}
                  className="rounded-xl border border-line bg-app/60 px-2.5 py-1.5 font-mono text-[10px] text-faint transition-colors hover:border-line-strong hover:text-ink"
                  aria-expanded={isExpanded}
                >
                  {isExpanded ? "Less" : "Info"}
                </button>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
