export type AppView = "chat" | "settings" | "labs" | "skills";

export interface AppRoute {
  view: AppView;
  sessionId?: string | null;
  skillId?: string | null;
  settingsTab?: string | null;
}

export function parseRoute(hash: string): AppRoute {
  const cleaned = hash.replace(/^#\/?/, "").trim();
  if (!cleaned) return { view: "chat", sessionId: null };
  const parts = cleaned.split("/").map((segment) => {
    try {
      return decodeURIComponent(segment);
    } catch {
      return segment;
    }
  });
  const [head, param] = parts;
  if (head === "skills") {
    return { view: "skills", skillId: param || null };
  }
  if (head === "labs") {
    return { view: "labs" };
  }
  if (head === "settings") {
    return { view: "settings", settingsTab: param || null };
  }
  if (head === "chat") {
    return { view: "chat", sessionId: param || null };
  }
  return { view: "chat", sessionId: null };
}

export function formatRoute(route: AppRoute): string {
  if (route.view === "skills") {
    return route.skillId ? `#/skills/${encodeURIComponent(route.skillId)}` : "#/skills";
  }
  if (route.view === "labs") {
    return "#/labs";
  }
  if (route.view === "settings") {
    return route.settingsTab ? `#/settings/${encodeURIComponent(route.settingsTab)}` : "#/settings";
  }
  return route.sessionId ? `#/chat/${encodeURIComponent(route.sessionId)}` : "#/chat";
}
