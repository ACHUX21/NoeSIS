export interface AgentMeta {
  label: string;
  className: string;
  dotClassName: string;
  description: string;
}

export const AGENT_ORDER = ["mentor", "examiner", "archivist"];

export const AGENT_META: Record<string, AgentMeta> = {
  mentor: {
    label: "Mentor",
    className: "border-accent/30 bg-accent-soft text-accent",
    dotClassName: "bg-accent",
    description: "teach",
  },
  examiner: {
    label: "Examiner",
    className: "border-warn/30 bg-warn/10 text-warn",
    dotClassName: "bg-warn",
    description: "evaluate",
  },
  archivist: {
    label: "Archivist",
    className: "border-success/30 bg-success/10 text-success",
    dotClassName: "bg-success",
    description: "find resources",
  },
};

export const DELEGATION_AGENTS = new Set(Object.keys(AGENT_META));

export function agentMeta(name: string): AgentMeta {
  return (
    AGENT_META[name] ?? {
      label: name.replace(/_/g, " "),
      className: "border-line bg-app text-muted",
      dotClassName: "bg-faint",
      description: "handle this request",
    }
  );
}

export function toolLabel(name: string): string {
  if (AGENT_META[name]) return `${AGENT_META[name].label} delegation`;
  if (name === "fetch_user_information") return "Read user profile";
  if (name === "search_resources") return "Curated resources";
  if (name === "web_search") return "Web search";
  if (name === "web_fetch") return "Web fetch";
  if (name === "search_papers") return "Search papers";
  return name.replace(/_/g, " ");
}

export function toolRequest(args: Record<string, unknown> | null): string {
  const request = args?.request;
  if (typeof request === "string") return request;
  if (request != null) return JSON.stringify(request);
  return "";
}
