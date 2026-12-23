import type { AgentSpec, ModelInfo } from "../../types";
import { cardClass, Switch } from "./shared";

const agentTones: Record<string, string> = {
  main: "bg-faint",
  mentor: "bg-accent",
  examiner: "bg-warn",
  archivist: "bg-success",
};

export default function AgentsSettings({
  agents,
  enabled,
  lockedTool,
  onToggle,
  models = [],
  defaultModel,
  agentModels = {},
  onSetAgentModel,
}: {
  agents: AgentSpec[];
  enabled: Record<string, boolean>;
  lockedTool: string | null;
  onToggle: (name: string, next: boolean) => void;
  models?: ModelInfo[];
  defaultModel?: string | null;
  agentModels?: Record<string, string>;
  onSetAgentModel?: (agentId: string, modelId: string) => void;
}) {
  const chatModels = models.filter((m) => m.chat);
  return (
    <div className="space-y-4">
      <section className={cardClass}>
        <h3 className="font-display text-sm font-semibold text-ink">Agent capabilities &amp; model routing</h3>
        <p className="mt-1 text-xs leading-5 text-muted">
          Disabled tools are completely unregistered from the runtime team and prompts adapt
          automatically. Optionally assign a faster or deeper model to individual agents.
        </p>
      </section>

      {agents.map((agent) => {
        const activeCount = agent.tools.filter((tool) => enabled[tool.name] !== false).length;
        const tone = agentTones[agent.id] ?? "bg-faint";
        const override = agentModels[agent.id] ?? "";
        return (
          <section key={agent.id} className={cardClass}>
            <div className="flex flex-wrap items-start gap-3">
              <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${tone}`} />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-x-2">
                  <h3 className="font-display text-sm font-semibold text-ink">{agent.name}</h3>
                  <span className="font-mono text-[10px] text-faint uppercase">{agent.role}</span>
                </div>
                <p className="mt-0.5 text-xs text-muted">{agent.description}</p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {onSetAgentModel && (
                  <select
                    aria-label={`Model for ${agent.name}`}
                    value={override}
                    onChange={(event) => onSetAgentModel(agent.id, event.target.value)}
                    className="max-w-48 rounded-lg border border-line bg-app px-2 py-1 font-mono text-[10px] text-ink focus:border-accent focus:outline-none"
                  >
                    <option value="">
                      Default{defaultModel ? ` (${defaultModel})` : ""}
                    </option>
                    {override && !chatModels.some((m) => m.id === override) && (
                      <option value={override}>{override}</option>
                    )}
                    {chatModels.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name}
                      </option>
                    ))}
                  </select>
                )}
                {agent.tools.length > 0 && (
                  <span className="shrink-0 rounded-md border border-line bg-app px-2 py-0.5 font-mono text-[10px] text-faint">
                    {activeCount}/{agent.tools.length} on
                  </span>
                )}
              </div>
            </div>

            {agent.tools.length === 0 ? (
              <p className="mt-3 rounded-lg border border-line bg-app px-3 py-2 text-[11px] text-faint">
                Prompt-only specialist — no configurable tools.
              </p>
            ) : (
              <div className="mt-3 divide-y divide-line overflow-hidden rounded-xl border border-line">
                {agent.tools.map((tool) => {
                  const on = enabled[tool.name] !== false;
                  const locked = agent.id === "main" && lockedTool === tool.name;
                  return (
                    <div key={tool.name} className="flex items-center gap-4 px-3.5 py-2.5">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-xs font-medium text-ink">{tool.label}</span>
                          <code className="rounded bg-app px-1.5 py-0.5 font-mono text-[10px] text-faint">
                            {tool.name}
                          </code>
                        </div>
                        <p className="mt-0.5 text-[11px] text-faint">{tool.description}</p>
                      </div>
                      <Switch
                        label={`Enable ${tool.label}`}
                        checked={on}
                        disabled={locked}
                        onChange={(next) => onToggle(tool.name, next)}
                      />
                    </div>
                  );
                })}
              </div>
            )}

            {lockedTool && agent.id === "main" && (
              <p className="mt-2 font-mono text-[10px] text-faint">
                At least one specialist must remain enabled.
              </p>
            )}
          </section>
        );
      })}
    </div>
  );
}
