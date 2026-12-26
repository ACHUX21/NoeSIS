import { useState } from "react";
import { sourceRequirementBadge } from "../../lib/live-ctfs";
import type { BuiltinDrill } from "../../types";
import { Icon } from "../icons";

const difficultyTone: Record<string, string> = {
  beginner: "border-success/30 bg-success/10 text-success",
  intermediate: "border-accent/30 bg-accent-soft text-accent",
  advanced: "border-warn/30 bg-warn/10 text-warn",
};

interface InstantDrillsTabProps {
  drills: BuiltinDrill[];
  busy: boolean;
  writable: boolean;
  hasActiveLab: boolean;
  onLaunch: (drill: BuiltinDrill) => void;
}

export default function InstantDrillsTab({
  drills,
  busy,
  writable,
  hasActiveLab,
  onLaunch,
}: InstantDrillsTabProps) {
  const [authorized, setAuthorized] = useState(true);

  return (
    <div className="space-y-3">
      <div className="rounded-xl border border-line bg-card/70 p-3 text-[11px] leading-5 text-muted">
        <div className="flex items-center gap-2 font-semibold text-ink">
          <Icon name="activity" className="h-3.5 w-3.5 text-success" />
          <span>Instant loopback labs</span>
          <span className="ml-auto rounded border border-success/30 bg-success/10 px-1.5 py-0.5 font-mono text-[9px] text-success uppercase">
            No Docker
          </span>
        </div>
        <p className="mt-1 text-faint">
          {drills.length} self-contained web security drills that boot in milliseconds on 127.0.0.1 with
          fresh per-instance flags, HTTP Repeater support, and redacted source code.
        </p>
      </div>

      <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-line bg-app/70 p-2.5 text-[11px] leading-4.5 text-muted">
        <input
          type="checkbox"
          className="mt-0.5 accent-accent"
          checked={authorized}
          onChange={(event) => setAuthorized(event.target.checked)}
        />
        <span>I am launching an isolated local practice drill authorized for educational study.</span>
      </label>

      {hasActiveLab && (
        <p className="rounded-lg border border-warn/30 bg-warn/10 px-3 py-2 text-[11px] text-warn">
          Stop your active challenge in the Live tab before launching another drill.
        </p>
      )}

      <div className="space-y-2.5">
        {drills.map((drill) => {
          const sourceBadge = sourceRequirementBadge(drill.source_requirement);
          return (
            <article
              key={drill.id}
              className="ops-card-interactive space-y-2.5 rounded-xl border border-line bg-app/50 p-3.5 hover:border-line-strong hover:bg-card/80"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h4 className="font-display text-sm font-semibold text-ink">{drill.title}</h4>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5">
                    <span
                      className={`rounded-md border px-1.5 py-0.5 font-mono text-[10px] uppercase ${
                        difficultyTone[drill.difficulty] ?? "border-line bg-card text-faint"
                      }`}
                    >
                      {drill.difficulty}
                    </span>
                    {sourceBadge && (
                      <span
                        title={sourceBadge.reason}
                        className={`rounded-md border px-1.5 py-0.5 font-mono text-[10px] ${sourceBadge.className}`}
                      >
                        {sourceBadge.shortLabel}
                      </span>
                    )}
                    <span className="rounded-md border border-line bg-card px-1.5 py-0.5 font-mono text-[10px] text-faint">
                      {drill.skill_id}
                    </span>
                    <span className="rounded-md border border-line bg-card px-1.5 py-0.5 font-mono text-[10px] text-faint">
                      ~{drill.estimated_minutes}m
                    </span>
                  </div>
                </div>
              </div>

              <p className="text-xs leading-5 text-muted">{drill.summary}</p>

              <ul className="space-y-1 text-[11px] text-faint">
                {drill.learning_objectives.map((obj) => (
                  <li key={obj} className="flex items-start gap-1.5">
                    <Icon name="check" className="mt-0.5 h-3 w-3 shrink-0 text-accent" />
                    <span>{obj}</span>
                  </li>
                ))}
              </ul>

              <button
                type="button"
                disabled={busy || !writable || !authorized || hasActiveLab}
                onClick={() => onLaunch(drill)}
                className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Icon name="play" className="h-3 w-3" />
                {busy ? "Launching…" : "Launch instant lab"}
              </button>
            </article>
          );
        })}
      </div>
    </div>
  );
}
