import type { AgentSession, Chat, ChatMessage, LearningSession, SessionDetail, Theme, ToolCall, Usage } from "../types";
import { AGENT_ORDER } from "./agents.js";
import { THEME_VALUES } from "./themes.js";

const CHATS_KEY = "noesis.chats.v1";
const THEME_KEY = "noesis.theme";
const SIDEBAR_KEY = "noesis.sidebar.collapsed";
const DOCK_WIDTH_KEY = "noesis.workbench.width";
const MAX_CHATS = 40;

export const DEFAULT_DOCK_WIDTH = 440;
export const MIN_DOCK_WIDTH = 360;
export const MAX_DOCK_WIDTH = 760;

export function emptyUsage(): Usage {
  return {
    input_tokens: 0,
    output_tokens: 0,
    cache_read_tokens: 0,
    cache_write_tokens: 0,
    requests: 0,
    total_tokens: 0,
    cache_rate: 0,
  };
}

export function addUsage(total: Usage, next: Usage): Usage {
  const inputTokens = total.input_tokens + next.input_tokens;
  const cacheRead = total.cache_read_tokens + next.cache_read_tokens;
  return {
    input_tokens: inputTokens,
    output_tokens: total.output_tokens + next.output_tokens,
    cache_read_tokens: cacheRead,
    cache_write_tokens: total.cache_write_tokens + next.cache_write_tokens,
    requests: total.requests + next.requests,
    total_tokens: total.total_tokens + next.total_tokens,
    cache_rate: inputTokens ? cacheRead / inputTokens : 0,
  };
}

export function createChat(model: string | null): Chat {
  const now = Date.now();
  return {
    id: crypto.randomUUID(),
    title: "New chat",
    hydrated: true,
    createdAt: now,
    updatedAt: now,
    messages: [],
    history: null,
    usage: emptyUsage(),
    lastContext: model ? { inputTokens: 0, contextLength: null, model } : null,
  };
}

export function canContinueChat(chat: Chat | null): chat is Chat {
  // Never attach a new trusted session to (and later overwrite) a legacy transcript.
  return chat !== null && (Boolean(chat.sessionId) || chat.messages.length === 0);
}

/** Restore learner-visible messages only. Model histories remain server-owned. */
export function restoreSession(session: SessionDetail, cached?: Chat): Chat {
  const normalizeToolCalls = (taskId: string, toolCalls?: ToolCall[]): ToolCall[] | undefined => {
    if (!toolCalls?.length) return toolCalls;
    const serverTask = session.tasks.find((task) => task.id === taskId);
    const active = serverTask && ["pending", "running"].includes(serverTask.status);
    if (active) return toolCalls;
    return toolCalls.map((call) =>
      call.status === "running"
        ? { ...call, status: "done", output: call.output ?? "Stopped before completing." }
        : call,
    );
  };

  const messages: ChatMessage[] = session.messages.map((message) => {
    const role = message.role === "learner" ? "user" : "assistant";
    const local = cached?.messages.find(
      (item) => item.taskId === message.task_id && item.role === role,
    );
    const serverChallenges = role === "assistant" ? session.task_challenges?.[message.task_id] : undefined;
    return {
      ...local,
      toolCalls: normalizeToolCalls(message.task_id, local?.toolCalls),
      challenges: serverChallenges?.length ? serverChallenges : local?.challenges,
      id: message.id,
      taskId: message.task_id,
      role,
      text: message.content,
      streaming: false,
    };
  });
  for (const task of session.tasks) {
    if (task.status !== "completed" && !messages.some(
      (message) => message.taskId === task.id && message.role === "assistant",
    )) {
      const localAssistant = cached?.messages.find(
        (item) => item.taskId === task.id && item.role === "assistant",
      );
      const userIndex = messages.findIndex((message) => message.taskId === task.id);
      messages.splice(userIndex + 1, 0, {
        id: `${task.id}-status`, taskId: task.id, role: "assistant",
        text: `Task ${task.status}${task.error_code ? ` (${task.error_code})` : ""}. ` +
          "No proficiency was changed. Interrupted work is not retried automatically.",
        error: !["pending", "running"].includes(task.status),
        toolCalls: normalizeToolCalls(task.id, localAssistant?.toolCalls),
      });
    }
  }
  return {
    ...createChat(null), ...cached,
    id: cached?.id ?? session.id,
    sessionId: session.id,
    title: titleFrom(session.goal),
    goal: session.goal,
    runtimeStatus: session.runtime_status,
    archivedAt: session.archived_at ?? null,
    messageCount: session.messages.length,
    hydrated: true,
    createdAt: Date.parse(session.created_at),
    updatedAt: Date.parse(session.updated_at),
    messages,
    history: null,
    agentSessions: undefined,
    agentHistories: undefined,
  };
}

/** Lightweight sidebar entry hydrated from `GET /api/sessions` without an N+1 detail waterfall. */
export function restoreSessionSummary(session: LearningSession, cached?: Chat): Chat {
  return {
    ...createChat(null),
    ...cached,
    id: cached?.id ?? session.id,
    sessionId: session.id,
    title: titleFrom(session.goal),
    goal: session.goal,
    runtimeStatus: session.runtime_status,
    archivedAt: session.archived_at ?? null,
    messageCount: session.message_count ?? cached?.messages.length ?? 0,
    activeLabStatus: session.active_lab_status ?? null,
    activeLabTitle: session.active_lab_title ?? null,
    hydrated: cached?.hydrated ?? false,
    createdAt: Date.parse(session.created_at),
    updatedAt: Date.parse(session.updated_at),
    messages: cached?.messages ?? [],
    history: null,
    agentSessions: undefined,
    agentHistories: undefined,
  };
}

export function titleFrom(text: string): string {
  const singleLine = text.replace(/\s+/g, " ").trim();
  if (!singleLine) return "New chat";
  return singleLine.length > 60 ? `${singleLine.slice(0, 57)}…` : singleLine;
}

function isChat(value: unknown): value is Chat {
  if (!value || typeof value !== "object") return false;
  const chat = value as Partial<Chat>;
  return (
    typeof chat.id === "string" &&
    typeof chat.title === "string" &&
    Array.isArray(chat.messages) &&
    chat.usage !== undefined
  );
}

function shortTitle(text: string): string {
  const singleLine = text.replace(/\s+/g, " ").trim();
  if (!singleLine) return "";
  return singleLine.length > 64 ? `${singleLine.slice(0, 63).trimEnd()}…` : singleLine;
}

function migrateAgentSessions(chat: Chat): Chat {
  const legacyTitle =
    shortTitle(chat.messages.find((message) => message.role === "user")?.text ?? "") ||
    "Previous thread";

  if (chat.agentSessions?.length || !chat.agentHistories) return chat;

  const agentSessions: AgentSession[] = AGENT_ORDER.filter(
    (agent) =>
      Array.isArray(chat.agentHistories?.[agent]) &&
      (chat.agentHistories?.[agent]?.length ?? 0) > 0,
  ).map((agent) => ({
    id: `${agent}-legacy`,
    agent,
    title: legacyTitle,
    history: chat.agentHistories?.[agent] ?? [],
  }));

  const migrated = { ...chat };
  delete migrated.agentHistories;
  return { ...migrated, agentSessions };
}

function migrateLegacySessionTitles(chat: Chat): Chat {
  if (!chat.agentSessions?.some((session) => session.id.endsWith("-legacy"))) return chat;
  const title =
    shortTitle(chat.messages.find((message) => message.role === "user")?.text ?? "") ||
    "Previous thread";
  return {
    ...chat,
    agentSessions: chat.agentSessions.map((session) =>
      session.id.endsWith("-legacy") &&
      (!session.title || session.title === "Previous thread")
        ? { ...session, title }
        : session,
    ),
  };
}

type StoredToolCall = ToolCall & {
  session_id?: string;
  session_title?: string;
  new_session?: boolean;
};

function migrateToolCalls(chat: Chat): Chat {
  return {
    ...chat,
    messages: chat.messages.map((message) => {
      if (!message.toolCalls) return message;
      return {
        ...message,
        toolCalls: message.toolCalls.map((stored) => {
          const { session_id, session_title, new_session, ...rest } =
            stored as StoredToolCall;
          const staleRunning = rest.status === "running";
          return {
            ...rest,
            status: staleRunning ? "done" : rest.status,
            output: staleRunning ? (rest.output ?? "Stopped before completing.") : rest.output,
            sessionId: rest.sessionId ?? session_id,
            sessionTitle: rest.sessionTitle ?? session_title,
            newSession: rest.newSession ?? new_session,
          };
        }),
      };
    }),
  };
}

export function loadChats(): Chat[] {
  try {
    const raw = localStorage.getItem(CHATS_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(isChat)
      .map((chat) =>
        migrateToolCalls(
          migrateLegacySessionTitles(
            migrateAgentSessions({
              ...chat,
              messages: chat.messages.map((message) => ({
                ...message,
                streaming: false,
              })),
            }),
          ),
        ),
      )
      .sort((a, b) => b.updatedAt - a.updatedAt);
  } catch {
    return [];
  }
}

export function saveChats(chats: Chat[]): void {
  try {
    localStorage.setItem(CHATS_KEY, JSON.stringify(chats.slice(0, MAX_CHATS)));
  } catch {
    // storage unavailable/full: chats stay in memory
  }
}

export function loadTheme(): Theme {
  try {
    const stored = localStorage.getItem(THEME_KEY);
    return THEME_VALUES.includes(stored as Theme) ? (stored as Theme) : "dark";
  } catch {
    return "dark";
  }
}

export function saveTheme(theme: Theme): void {
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    // ignore
  }
}

export function loadSidebarCollapsed(): boolean {
  try {
    return localStorage.getItem(SIDEBAR_KEY) === "1";
  } catch {
    return false;
  }
}

export function saveSidebarCollapsed(collapsed: boolean): void {
  try {
    localStorage.setItem(SIDEBAR_KEY, collapsed ? "1" : "0");
  } catch {
    // ignore
  }
}

export function clampDockWidth(width: number): number {
  if (!Number.isFinite(width)) return DEFAULT_DOCK_WIDTH;
  return Math.max(MIN_DOCK_WIDTH, Math.min(MAX_DOCK_WIDTH, Math.round(width)));
}

export function loadDockWidth(): number {
  try {
    const raw = localStorage.getItem(DOCK_WIDTH_KEY);
    if (!raw) return DEFAULT_DOCK_WIDTH;
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? clampDockWidth(parsed) : DEFAULT_DOCK_WIDTH;
  } catch {
    return DEFAULT_DOCK_WIDTH;
  }
}

export function saveDockWidth(width: number): void {
  try {
    localStorage.setItem(DOCK_WIDTH_KEY, String(clampDockWidth(width)));
  } catch {
    // ignore
  }
}
