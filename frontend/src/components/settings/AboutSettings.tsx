import { cardClass } from "./shared";

export default function AboutSettings() {
  return (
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
  );
}
