import { useCallback, useEffect, useState } from "react";
import { fetchArtifactIntegrity } from "../../lib/api";
import { errorMessage } from "../../lib/format";
import type { ArtifactIntegrityReport } from "../../types";
import { Icon } from "../icons";
import { cardClass, outlineButton } from "./shared";

export default function AboutSettings() {
  const [report, setReport] = useState<ArtifactIntegrityReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const verify = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setReport(await fetchArtifactIntegrity());
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void verify();
  }, [verify]);

  const healthy = report !== null && report.invalid_artifact_refs.length === 0;

  return (
    <div className="space-y-4">
      <section className={cardClass}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="font-display text-sm font-semibold text-ink">
              SHA-256 Artifact Ledger Integrity
            </h3>
            <p className="mt-0.5 text-xs text-muted">
              Verifies that every private Notebook artifact matches its recorded content-addressed
              SHA-256 digest and byte length on disk.
            </p>
          </div>
          <button
            type="button"
            disabled={loading}
            onClick={() => void verify()}
            className={outlineButton}
          >
            <Icon name="refresh" className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Verify ledger
          </button>
        </div>

        {error && (
          <p role="alert" className="mt-3 rounded-lg border border-warn/30 bg-warn/10 px-3 py-2 text-xs text-warn">
            {error}
          </p>
        )}

        {loading && !report ? (
          <div className="mt-4 grid grid-cols-3 gap-2.5">
            {[0, 1, 2].map((i) => (
              <div key={i} className="ops-shimmer h-16 rounded-xl" />
            ))}
          </div>
        ) : report ? (
          <div className="mt-4 space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[10.5px] font-semibold ${
                  healthy
                    ? "border-success/35 bg-success/10 text-success"
                    : "border-danger/35 bg-danger/10 text-danger"
                }`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${healthy ? "bg-success" : "bg-danger"}`} />
                {healthy ? "All digests verified" : "Integrity issue detected"}
              </span>
              <span className="font-mono text-[10px] text-faint">
                0600 local store · proficiency unchanged
              </span>
            </div>

            <div className="grid grid-cols-3 gap-2.5">
              <div className="rounded-xl border border-line bg-app/70 p-3">
                <p className="font-mono text-[9.5px] tracking-wider text-faint uppercase">
                  Checked
                </p>
                <p className="mt-1 font-display text-xl font-bold text-ink tabular-nums">
                  {report.checked}
                </p>
              </div>
              <div className="rounded-xl border border-line bg-app/70 p-3">
                <p className="font-mono text-[9.5px] tracking-wider text-faint uppercase">
                  Invalid refs
                </p>
                <p
                  className={`mt-1 font-display text-xl font-bold tabular-nums ${
                    report.invalid_artifact_refs.length === 0 ? "text-success" : "text-danger"
                  }`}
                >
                  {report.invalid_artifact_refs.length}
                </p>
              </div>
              <div className="rounded-xl border border-line bg-app/70 p-3">
                <p className="font-mono text-[9.5px] tracking-wider text-faint uppercase">
                  Unreferenced
                </p>
                <p className="mt-1 font-display text-xl font-bold text-muted tabular-nums">
                  {report.unreferenced_files}
                </p>
              </div>
            </div>

            {report.invalid_artifact_refs.length > 0 && (
              <p className="rounded-lg border border-danger/30 bg-danger/10 px-3 py-2 font-mono text-[10.5px] text-danger">
                Affected artifact IDs: {report.invalid_artifact_refs.join(", ")}
              </p>
            )}
          </div>
        ) : null}
      </section>

      <section className={cardClass}>
        <h3 className="font-display text-base font-bold text-ink">NoeSIS</h3>
        <p className="mt-1 text-xs leading-5 text-muted">
          A local cybersecurity learning workbench that guides, evaluates reasoning honestly, and
          spins up isolated CTF instances—rather than solving challenges for you.
        </p>
        <ul className="mt-4 space-y-2 text-xs leading-5 text-muted">
          <li className="flex gap-2">
            <span className="font-mono text-accent">01</span>
            <span>
              <strong className="text-ink">Four-agent team</strong> in{" "}
              <code className="font-mono text-[11px] text-ink">src/noesis/agents/</code>: Main routes
              each turn to Mentor (teaching), Examiner (rubric proposals), or Archivist (research &amp;
              archive discovery).
            </span>
          </li>
          <li className="flex gap-2">
            <span className="font-mono text-accent">02</span>
            <span>
              <strong className="text-ink">Server-owned state &amp; isolation</strong>: learning
              sessions, evidence artifacts, and private flag digests live in a local SQLite database
              with capability-scoped tool execution.
            </span>
          </li>
          <li className="flex gap-2">
            <span className="font-mono text-accent">03</span>
            <span>
              <strong className="text-ink">Constrained local labs</strong>: generated Dockerfiles run
              non-root with dropped capabilities, no host mounts, and an internal loopback relay.
            </span>
          </li>
          <li className="flex gap-2">
            <span className="font-mono text-accent">04</span>
            <span>
              <strong className="text-ink">Pluggable providers</strong>: connectors in{" "}
              <code className="font-mono text-[11px] text-ink">src/noesis/providers/</code> store
              secrets server-side in{" "}
              <code className="font-mono text-[11px] text-ink">~/.config/noesis/config.json</code>.
            </span>
          </li>
        </ul>
      </section>
    </div>
  );
}
