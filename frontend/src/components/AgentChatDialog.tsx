import { useEffect } from "react";
import type { AgentSession, ChatMessage, ToolCall } from "../types";
import { AGENT_ORDER, agentMeta, toolRequest } from "../lib/agents";
import { MarkdownText } from "./MessageBubble";
import { Icon } from "./icons";

interface AgentChatDialogProps {
  agent: string;
  messages: ChatMessage[];
  sessions: AgentSession[];
  enabledAgents: string[];
  onSelectAgent: (agent: string) => void;
  onClose: () => void;
}

interface SessionGroup {
  id: string;
  title: string;
  calls: ToolCall[];
}

export default function AgentChatDialog({
  agent,
  messages,
  sessions,
  enabledAgents,
  onSelectAgent,
  onClose,
}: AgentChatDialogProps) {
  const meta = agentMeta(agent);
  const allCalls = messages.flatMap((message) => message.toolCalls ?? []);
  const callsFor = (name: string) => allCalls.filter((call) => call.name === name);
  const present = new Set(allCalls.map((call) => call.name));
  const tabs = AGENT_ORDER.filter(
    (name) => enabledAgents.includes(name) || present.has(name) || name === agent,
  );
  const calls = callsFor(agent);
  const totalDelegations = AGENT_ORDER.reduce(
    (total, name) => total + callsFor(name).length,
    0,
  );
  const isEnabled = enabledAgents.includes(agent);

  const agentSessions = sessions.filter((session) => session.agent === agent);
  const knownSessionIds = new Set(agentSessions.map((session) => session.id));
  for (const call of calls) {
    if (call.sessionId && !knownSessionIds.has(call.sessionId)) {
      knownSessionIds.add(call.sessionId);
      agentSessions.push({
        id: call.sessionId,
        agent,
        title: call.sessionTitle ?? "",
        history: [],
      });
    }
  }

  const assigned = new Set<string>();
  const groups: SessionGroup[] = agentSessions.map((session) => {
    const sessionCalls = calls.filter((call) => call.sessionId === session.id);
    for (const call of sessionCalls) assigned.add(call.id);
    return {
      id: session.id,
      title: session.title || "Session",
      calls: sessionCalls,
    };
  });
  const unassigned = calls.filter((call) => !assigned.has(call.id));
  if (unassigned.length > 0) {
    if (groups.length === 1 && groups[0].calls.length === 0) {
      groups[0].calls = unassigned;
    } else {
      groups.push({ id: "earlier", title: "Earlier thread", calls: unassigned });
    }
  }
  if (groups.length === 0) {
    groups.push({ id: "earlier", title: "", calls });
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label={`Main and ${meta.label} conversation`}
    >
      <div
        className="absolute inset-0 bg-black/50 backdrop-blur-sm"
        onClick={onClose}
        aria-hidden="true"
      />
      <div className="animate-fade-up relative flex max-h-[82vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-line bg-card shadow-card">
        <header className="flex shrink-0 items-center gap-3 border-b border-line px-4 py-3">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-line bg-app text-muted">
            <Icon name="users" className="h-4 w-4" />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="truncate text-sm font-semibold text-ink">Agent threads</h2>
            <p className="text-[11px] text-faint">
              Main ↔ specialists · sessions retained for this task
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink"
            aria-label="Close agent conversations"
          >
            <Icon name="x" className="h-4 w-4" />
          </button>
        </header>

        <nav
          className="flex shrink-0 gap-1 overflow-x-auto border-b border-line px-3 py-2"
          aria-label="Agent conversations"
        >
          {tabs.map((name) => {
            const style = agentMeta(name);
            const count = callsFor(name).length;
            const running = callsFor(name).some((call) => call.status === "running");
            const active = name === agent;
            return (
              <button
                key={name}
                type="button"
                onClick={() => onSelectAgent(name)}
                aria-current={active ? "page" : undefined}
                className={`flex shrink-0 items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] transition-colors ${
                  active
                    ? "border-line-strong bg-hover text-ink"
                    : "border-transparent text-muted hover:bg-hover/60 hover:text-ink"
                }`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${style.dotClassName}`} />
                <span>{style.label}</span>
                {count > 0 && (
                  <span className="rounded bg-app px-1 text-[9px] tabular-nums text-faint">
                    {count}
                  </span>
                )}
                {running && (
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-warn" />
                )}
                {!enabledAgents.includes(name) && (
                  <span className="text-[9px] text-faint">off</span>
                )}
              </button>
            );
          })}
        </nav>

        {!isEnabled && (
          <div className="shrink-0 border-b border-warn/20 bg-warn/10 px-4 py-2 text-[11px] text-warn">
            This specialist is disabled in Settings → Agents. Existing threads are read-only.
          </div>
        )}

        <div key={agent} className="min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-4">
          {calls.length === 0 && agentSessions.length === 0 ? (
            <p className="py-10 text-center text-xs text-faint">
              No {meta.label} delegation in this task yet. Main routes here when it needs to{" "}
              {meta.description}.
            </p>
          ) : (
            groups.map((group) => (
              <section key={group.id} className="space-y-3">
                <div className="flex items-center gap-2 border-b border-line pb-1.5">
                  <span className="shrink-0 text-[9px] font-medium tracking-[0.14em] text-faint uppercase">
                    Session
                  </span>
                  <span className="min-w-0 flex-1 truncate text-[11px] text-muted">
                    {group.title || "Earlier thread"}
                  </span>
                  <span className="shrink-0 text-[10px] text-faint">
                    {group.calls.length} exchange{group.calls.length === 1 ? "" : "s"}
                  </span>
                </div>

                {group.calls.length === 0 ? (
                  <p className="py-2 text-center text-[11px] text-faint">
                    This session has history but no captured exchanges in this view.
                  </p>
                ) : (
                  group.calls.map((call) => {
                    const request = toolRequest(call.args);
                    return (
                      <div key={call.id} className="space-y-2">
                        <div className="flex justify-end">
                          <div className="max-w-[88%] rounded-2xl rounded-br-md border border-line bg-hover px-3 py-2">
                            <p className="mb-1 flex items-center gap-1.5 text-[10px] font-medium tracking-[0.14em] text-faint uppercase">
                              <span>Main</span>
                              {call.newSession === true && (
                                <span className="rounded bg-accent-soft px-1 text-[9px] tracking-normal text-accent normal-case">
                                  new session
                                </span>
                              )}
                              {call.newSession === false && (
                                <span className="rounded bg-app px-1 text-[9px] tracking-normal text-faint normal-case">
                                  follow-up
                                </span>
                              )}
                            </p>
                            <p className="text-[13px] leading-6 whitespace-pre-wrap text-ink">
                              {request || "Delegated task"}
                            </p>
                          </div>
                        </div>

                        <div className="flex justify-start">
                          <div className="max-w-[92%] rounded-2xl rounded-bl-md border border-line bg-app px-3 py-2">
                            <p className="mb-1 flex items-center gap-1.5 text-[10px] font-medium tracking-[0.14em] text-muted uppercase">
                              <span>{meta.label}</span>
                              {call.status === "running" && (
                                <span className="flex items-center gap-1 text-warn normal-case tracking-normal">
                                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-warn" />
                                  working
                                </span>
                              )}
                            </p>
                            {call.output ? (
                              <div className="md-prose text-[13px] leading-6 text-ink">
                                <MarkdownText text={call.output} />
                              </div>
                            ) : (
                              <p className="flex items-center gap-2 text-[12px] text-faint">
                                {call.status === "running"
                                  ? `${meta.label} is working on this request…`
                                  : "No reply captured."}
                              </p>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })
                )}
              </section>
            ))
          )}
        </div>

        <footer className="flex shrink-0 items-center justify-between border-t border-line px-4 py-2.5 text-[11px] text-faint">
          <span>
            {calls.length} Main ↔ {meta.label} · {groups.length} session
            {groups.length === 1 ? "" : "s"} · {totalDelegations} total
          </span>
          <span className="hidden sm:inline">Esc to close</span>
        </footer>
      </div>
    </div>
  );
}
