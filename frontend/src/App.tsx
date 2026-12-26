import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import ChatView from "./components/ChatView";
import CommandPalette from "./components/CommandPalette";
import SettingsView from "./components/SettingsView";
import ShortcutsModal from "./components/ShortcutsModal";
import Sidebar from "./components/Sidebar";
import { useToast } from "./components/ToastHost";
import {
  archiveSession,
  cancelTask,
  createSession,
  fetchDrills,
  fetchLabLibrary,
  fetchModels,
  fetchProfile,
  fetchSession,
  fetchSessions,
  fetchSettings,
  launchBuiltinDrill,
  renameSession,
  saveSettings,
  streamChat,
  transitionSession,
} from "./lib/api";
import { errorMessage, isLocalBaseUrl } from "./lib/format";
import { formatRoute, parseRoute } from "./lib/router";
import {
  addUsage,
  canContinueChat,
  createChat,
  loadChats,
  loadSidebarCollapsed,
  loadTheme,
  restoreSession,
  restoreSessionSummary,
  saveChats,
  saveSidebarCollapsed,
  saveTheme,
  titleFrom,
} from "./lib/storage";
import type {
  AppSettings,
  BuiltinDrill,
  Chat,
  LabLibrary,
  ModelsResponse,
  SettingsResponse,
  Theme,
  UserProfile,
} from "./types";
import type { SettingsTab } from "./components/settings/shared";

const LabWorkspace = lazy(() => import("./components/LabWorkspace"));
const SkillWorkspace = lazy(() => import("./components/SkillWorkspace"));

export default function App() {
  const initialRoute = useMemo(() => parseRoute(window.location.hash), []);
  const [theme, setTheme] = useState<Theme>(loadTheme);
  const [chats, setChats] = useState<Chat[]>(loadChats);
  const [sessionsLoaded, setSessionsLoaded] = useState(false);
  const [activeId, setActiveId] = useState<string | null>(
    () => initialRoute.sessionId ?? loadChats()[0]?.id ?? null,
  );
  const [view, setView] = useState<"chat" | "settings" | "labs" | "skills">(initialRoute.view);
  const [settingsTab, setSettingsTab] = useState<SettingsTab>(() => {
    const t = initialRoute.settingsTab;
    return t === "provider" || t === "agents" || t === "profile" || t === "appearance" || t === "about"
      ? t
      : "provider";
  });
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(loadSidebarCollapsed);
  const { toast } = useToast();
  const [showArchived, setShowArchived] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [zenMode, setZenMode] = useState(false);
  const [drills, setDrills] = useState<BuiltinDrill[]>([]);
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [catalog, setCatalog] = useState<ModelsResponse | null>(null);
  const [activeLabs, setActiveLabs] = useState<LabLibrary["ctfs"]>([]);
  const [busy, setBusy] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const settingsRef = useRef<AppSettings | null>(null);
  const taskIdRef = useRef<string | null>(null);
  const [sessionError, setSessionError] = useState<string | null>(null);
  const [composerDraft, setComposerDraft] = useState<{ key: number; text: string } | null>(null);
  const draftKey = useRef(0);
  const consumeComposerDraft = useCallback(() => setComposerDraft(null), []);

  useEffect(() => {
    settingsRef.current = settings;
  }, [settings]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    saveTheme(theme);
  }, [theme]);

  useEffect(() => {
    saveSidebarCollapsed(sidebarCollapsed);
  }, [sidebarCollapsed]);

  useEffect(() => {
    const timer = window.setTimeout(() => saveChats(chats), 400);
    return () => window.clearTimeout(timer);
  }, [chats]);

  const refreshActiveLabs = useCallback(async () => {
    try {
      const response = await fetchLabLibrary({ status: "active" });
      setActiveLabs(response.ctfs);
    } catch {
      // keep previous indicator state
    }
  }, []);

  const refreshSettings = useCallback(async () => {
    try {
      const response = await fetchSettings();
      setSettings(response.settings);
      const providerMeta = response.providers.find((p) => p.id === response.settings.provider);
      const providerConfig = response.settings.providers[response.settings.provider];
      const canLoadModels = Boolean(
        providerConfig?.has_api_key ||
          isLocalBaseUrl(providerConfig?.base_url ?? providerMeta?.default_base_url) ||
          providerMeta?.requires_api_key === false,
      );
      if (!canLoadModels) {
        setCatalog(null);
        return;
      }
      try {
        setCatalog(await fetchModels(response.settings.provider, false));
      } catch {
        // Catalog problems are surfaced on the settings page.
      }
      void fetchModels(response.settings.provider, true)
        .then(setCatalog)
        .catch(() => {});
    } catch {
      // Server unreachable: local chat history still works.
    }
  }, []);

  useEffect(() => {
    void refreshSettings();
    void refreshActiveLabs();
    void fetchDrills()
      .then((res) => setDrills(res.drills))
      .catch(() => {});
    void fetchProfile()
      .then(setProfile)
      .catch(() => {});
  }, [refreshSettings, refreshActiveLabs]);

  // Visibility-aware polling for active labs so badges stay fresh across views.
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void refreshActiveLabs();
    }, 15_000);
    return () => window.clearInterval(timer);
  }, [refreshActiveLabs]);

  // Sync URL hash <-> active view/session.
  useEffect(() => {
    if (!sessionsLoaded && view === "chat") return;
    const targetHash = formatRoute({
      view,
      sessionId: view === "chat" ? activeId : null,
      settingsTab: view === "settings" ? settingsTab : null,
    });
    if (window.location.hash !== targetHash) {
      window.history.replaceState(null, "", targetHash);
    }
  }, [sessionsLoaded, view, activeId, settingsTab]);

  useEffect(() => {
    function onHashChange() {
      const next = parseRoute(window.location.hash);
      setView(next.view);
      if (next.view === "chat") {
        setActiveId(next.sessionId ?? null);
      } else if (next.view === "settings" && next.settingsTab) {
        const t = next.settingsTab;
        if (t === "provider" || t === "agents" || t === "profile" || t === "appearance" || t === "about") {
          setSettingsTab(t);
        }
      }
    }
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  // Global keyboard shortcuts: Cmd/Ctrl+K palette, Cmd/Ctrl+B sidebar, Alt+N new session, ? shortcuts.
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null;
      const isTyping =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);

      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      } else if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "b") {
        event.preventDefault();
        setZenMode(false);
        setSidebarCollapsed((v) => !v);
      } else if ((event.metaKey || event.ctrlKey) && event.shiftKey && event.key.toLowerCase() === "f") {
        event.preventDefault();
        setZenMode((v) => !v);
      } else if (event.altKey && !event.metaKey && !event.ctrlKey && event.key.toLowerCase() === "n") {
        event.preventDefault();
        setActiveId(null);
        setView("chat");
        setSidebarOpen(false);
      } else if (!isTyping && !event.metaKey && !event.ctrlKey && !event.altKey && event.key === "?") {
        event.preventDefault();
        setShortcutsOpen((open) => !open);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const refreshSessionsList = useCallback(async (includeArchived: boolean) => {
    const { sessions } = await fetchSessions(includeArchived);
    const serverIds = new Set(sessions.map((session) => session.id));
    setChats((previous) => {
      const restored = sessions.map((session) =>
        restoreSessionSummary(
          session,
          previous.find((chat) => chat.sessionId === session.id),
        ),
      );
      return [
        ...restored,
        ...previous.filter((chat) => !chat.sessionId && !serverIds.has(chat.id)),
      ].sort((a, b) => b.updatedAt - a.updatedAt);
    });
    setActiveId((current) => {
      if (current && serverIds.has(current)) return current;
      return sessions[0]?.id ?? null;
    });
    setSessionsLoaded(true);
  }, []);

  useEffect(() => {
    let disposed = false;
    void refreshSessionsList(showArchived).catch(() => {
      if (!disposed) {
        setSessionsLoaded(true);
        setSessionError("Server sessions could not be restored. Local history is still available.");
      }
    });
    return () => {
      disposed = true;
    };
  }, [showArchived, refreshSessionsList]);

  // Lazy-hydrate only the currently selected session (eliminates 40-request N+1 boot waterfall).
  useEffect(() => {
    if (!sessionsLoaded || busy || !activeId) return;
    const current = chats.find((c) => c.id === activeId);
    if (!current?.sessionId || current.hydrated || current.messages.some((m) => m.streaming)) return;
    const sessionId = current.sessionId;
    let disposed = false;
    void fetchSession(sessionId)
      .then((detail) => {
        if (disposed) return;
        setChats((previous) =>
          previous.map((chat) =>
            chat.sessionId === sessionId && !chat.messages.some((m) => m.streaming)
              ? restoreSession(detail, chat)
              : chat,
          ),
        );
      })
      .catch(() => {});
    return () => {
      disposed = true;
    };
  }, [sessionsLoaded, busy, activeId, chats]);

  const liveSessionIds = useMemo(
    () => new Set(activeLabs.map((item) => item.session_id)),
    [activeLabs],
  );

  const activeChat = sessionsLoaded ? (chats.find((chat) => chat.id === activeId) ?? null) : null;

  const updateChat = useCallback((id: string, update: (chat: Chat) => Chat) => {
    setChats((previous) => previous.map((chat) => (chat.id === id ? update(chat) : chat)));
  }, []);

  function newChat() {
    setActiveId(null);
    setView("chat");
    setSidebarOpen(false);
  }

  function openSkills() {
    setView("skills");
    setSidebarOpen(false);
  }

  function openSkillPractice(prompt: string) {
    newChat();
    draftKey.current += 1;
    setComposerDraft({ key: draftKey.current, text: prompt });
  }

  async function createLearningSession(goal: string) {
    if (busy) throw new Error("Wait for the current task before creating another session.");
    const session = await createSession(goal);
    const restored = restoreSession(await fetchSession(session.id));
    setChats((previous) => [restored, ...previous]);
    setActiveId(restored.id);
    setView("chat");
  }

  function toggleSidebar() {
    if (window.matchMedia("(min-width: 1024px)").matches) {
      setSidebarCollapsed((value) => !value);
    } else {
      setSidebarOpen((value) => !value);
    }
  }

  function selectChat(id: string) {
    setActiveId(id);
    setView("chat");
    setSidebarOpen(false);
  }

  async function openServerSession(sessionId: string) {
    const restored = restoreSession(
      await fetchSession(sessionId),
      chats.find((chat) => chat.sessionId === sessionId),
    );
    setChats((previous) => [restored, ...previous.filter((chat) => chat.sessionId !== sessionId)]);
    setActiveId(restored.id);
    setView("chat");
    setSidebarOpen(false);
  }

  async function archiveChat(id: string, archived: boolean) {
    const chat = chats.find((item) => item.id === id);
    if (!chat?.sessionId) return;
    try {
      await archiveSession(chat.sessionId, archived);
      await refreshSessionsList(showArchived);
      if (archived && !showArchived && activeId === id) {
        setActiveId(null);
      }
      setSessionError(null);
      toast({
        title: archived ? "Session archived" : "Session restored",
        detail: chat.title,
        tone: "info",
      });
    } catch (error) {
      setSessionError(errorMessage(error));
    }
  }

  async function renameChat(id: string, goal: string) {
    const chat = chats.find((item) => item.id === id);
    const cleaned = goal.trim();
    if (!chat?.sessionId || !cleaned) return;
    try {
      const updated = await renameSession(chat.sessionId, cleaned);
      setChats((previous) =>
        previous.map((item) =>
          item.id === id
            ? {
                ...item,
                title: titleFrom(updated.goal),
                goal: updated.goal,
                updatedAt: Date.now(),
              }
            : item,
        ),
      );
      toast({
        title: "Session renamed",
        detail: titleFrom(updated.goal),
        tone: "success",
        durationMs: 2200,
      });
    } catch (error) {
      const message = errorMessage(error);
      setSessionError(message);
      toast({ title: "Rename failed", detail: message, tone: "danger" });
    }
  }

  async function launchInstantDrill(drill: BuiltinDrill) {
    if (busy) return;
    try {
      const session = await createSession(`Practice: ${drill.title}`);
      await launchBuiltinDrill(session.id, {
        request_id: crypto.randomUUID(),
        drill_id: drill.id,
        authorized: true,
      });
      const restored = restoreSession(await fetchSession(session.id));
      setChats((previous) => [restored, ...previous]);
      setActiveId(restored.id);
      setView("chat");
      void refreshActiveLabs();
      toast({
        title: `Instant lab live: ${drill.title}`,
        detail: "Isolated loopback drill ready in Workbench.",
        tone: "success",
      });
    } catch (error) {
      const message = errorMessage(error);
      setSessionError(message);
      toast({
        title: "Could not launch drill",
        detail: message,
        tone: "danger",
      });
    }
  }

  async function send(text: string) {
    if (busy || ["paused", "completed", "running"].includes(activeChat?.runtimeStatus ?? "")) return;
    const model = settingsRef.current?.default_model ?? null;

    let chatId = activeId;
    let existing = activeChat;
    if (!chatId || !canContinueChat(existing)) {
      const chat = createChat(model);
      chat.title = titleFrom(text);
      existing = chat;
      chatId = chat.id;
      setChats((previous) => [chat, ...previous]);
      setActiveId(chat.id);
    }

    const targetId = chatId;
    const replyId = crypto.randomUUID();
    let sessionId = existing.sessionId;

    updateChat(targetId, (chat) => ({
      ...chat,
      title: chat.title === "New chat" ? titleFrom(text) : chat.title,
      updatedAt: Date.now(),
      messages: [
        ...chat.messages,
        { id: crypto.randomUUID(), role: "user", text },
        { id: replyId, role: "assistant", text: "", streaming: true, toolCalls: [] },
      ],
    }));

    const controller = new AbortController();
    abortRef.current = controller;
    setBusy(true);
    setSidebarOpen(false);

    try {
      if (!sessionId) {
        const session = await createSession(text.slice(0, 2000));
        sessionId = session.id;
        updateChat(targetId, (chat) => ({
          ...chat,
          sessionId: session.id,
          goal: session.goal,
          runtimeStatus: session.runtime_status,
          history: null,
          agentSessions: undefined,
          agentHistories: undefined,
        }));
      }
      await streamChat(
        {
          message: text,
          sessionId,
          requestId: replyId,
          model: model ?? undefined,
          signal: controller.signal,
        },
        (event) => {
          switch (event.event) {
            case "task":
              taskIdRef.current = event.data.task_id;
              updateChat(targetId, (chat) => ({
                ...chat,
                runtimeStatus: "running",
                messages: chat.messages.map((message, index) =>
                  message.id === replyId || index === chat.messages.length - 2
                    ? { ...message, taskId: event.data.task_id }
                    : message,
                ),
              }));
              break;
            case "delta":
              updateChat(targetId, (chat) => ({
                ...chat,
                messages: chat.messages.map((message) =>
                  message.id === replyId
                    ? { ...message, text: message.text + event.data }
                    : message,
                ),
              }));
              break;
            case "meta":
              updateChat(targetId, (chat) => ({
                ...chat,
                lastContext: {
                  inputTokens: chat.lastContext?.inputTokens ?? 0,
                  contextLength: event.data.context_length,
                  model: event.data.model,
                },
              }));
              break;
            case "agents":
              updateChat(targetId, (chat) => ({
                ...chat,
                messages: chat.messages.map((message) =>
                  message.id === replyId ? { ...message, agents: event.data.agents } : message,
                ),
              }));
              break;
            case "challenges":
              updateChat(targetId, (chat) => ({
                ...chat,
                messages: chat.messages.map((message) =>
                  message.id === replyId
                    ? { ...message, challenges: event.data.challenges }
                    : message,
                ),
              }));
              break;
            case "tool_call": {
              const { session_id, session_title, new_session, ...call } = event.data;
              const normalized = {
                ...call,
                ...(session_id ? { sessionId: session_id } : {}),
                ...(session_title ? { sessionTitle: session_title } : {}),
                ...(new_session !== undefined ? { newSession: new_session } : {}),
              };
              updateChat(targetId, (chat) => ({
                ...chat,
                messages: chat.messages.map((message) => {
                  if (message.id !== replyId) return message;
                  const calls = message.toolCalls ?? [];
                  const next = calls.some((item) => item.id === event.data.id)
                    ? calls.map((item) =>
                        item.id === event.data.id
                          ? { ...item, ...normalized, status: "running" as const }
                          : item,
                      )
                    : [...calls, { ...normalized, status: "running" as const }];
                  return { ...message, toolCalls: next };
                }),
              }));
              break;
            }
            case "tool_result":
              updateChat(targetId, (chat) => ({
                ...chat,
                messages: chat.messages.map((message) => {
                  if (message.id !== replyId) return message;
                  const calls = message.toolCalls ?? [];
                  const next = calls.some((call) => call.id === event.data.id)
                    ? calls.map((call) =>
                        call.id === event.data.id
                          ? { ...call, output: event.data.output, status: "done" as const }
                          : call,
                      )
                    : [
                        ...calls,
                        {
                          ...event.data,
                          args: null,
                          status: "done" as const,
                        },
                      ];
                  return { ...message, toolCalls: next };
                }),
              }));
              break;
            case "usage":
              updateChat(targetId, (chat) => ({
                ...chat,
                usage: addUsage(chat.usage, event.data),
                lastContext: {
                  inputTokens: event.data.input_tokens,
                  contextLength: chat.lastContext?.contextLength ?? null,
                  model: chat.lastContext?.model ?? null,
                },
              }));
              break;
            case "done":
              updateChat(targetId, (chat) => ({
                ...chat,
                runtimeStatus: "waiting",
                updatedAt: Date.now(),
              }));
              break;
            case "error":
              updateChat(targetId, (chat) => ({
                ...chat,
                messages: chat.messages.map((message) =>
                  message.id === replyId
                    ? { ...message, text: event.data.message, error: true }
                    : message,
                ),
              }));
              break;
          }
        },
      );
    } catch (error) {
      const aborted = error instanceof DOMException && error.name === "AbortError";
      if (!aborted) {
        updateChat(targetId, (chat) => ({
          ...chat,
          messages: chat.messages.map((message) =>
            message.id === replyId
              ? { ...message, text: `Request failed: ${errorMessage(error)}`, error: true }
              : message,
          ),
        }));
      }
    } finally {
      const wasAborted = controller.signal.aborted;
      updateChat(targetId, (chat) => ({
        ...chat,
        messages: chat.messages.flatMap((message) => {
          if (message.id !== replyId) return [message];
          if (wasAborted && !message.text) return [];
          return [
            {
              ...message,
              streaming: false,
              text: message.text || "No response received.",
              toolCalls: message.toolCalls?.map((call) =>
                call.status === "running"
                  ? {
                      ...call,
                      status: "done" as const,
                      output: call.output ?? "Stopped before completing.",
                    }
                  : call,
              ),
            },
          ];
        }),
      }));
      setBusy(false);
      abortRef.current = null;
      taskIdRef.current = null;
      if (sessionId) {
        try {
          const session = await fetchSession(sessionId);
          updateChat(targetId, (chat) => ({
            ...chat,
            runtimeStatus: session.runtime_status,
            updatedAt: Date.now(),
          }));
        } catch {
          setSessionError(
            "The server's task state could not be confirmed. Reload before retrying.",
          );
        }
      }
      void refreshActiveLabs();
    }
  }

  function stop() {
    if (taskIdRef.current) {
      void cancelTask(taskIdRef.current).catch(() => {
        setSessionError("Cancellation could not be confirmed. Check the session before retrying.");
      });
    }
    abortRef.current?.abort();
  }

  async function changeSessionState() {
    if (!activeChat?.sessionId || busy) return;
    try {
      const session = await transitionSession(
        activeChat.sessionId,
        activeChat.runtimeStatus === "paused" ? "resume" : "pause",
      );
      updateChat(activeChat.id, (chat) => ({ ...chat, runtimeStatus: session.runtime_status }));
      setSessionError(null);
    } catch (error) {
      setSessionError(errorMessage(error));
    }
  }

  async function selectModel(modelId: string) {
    if (!modelId) {
      setView("settings");
      return;
    }
    setSettings((current) => (current ? { ...current, default_model: modelId } : current));
    try {
      const response = await saveSettings({ default_model: modelId });
      setSettings(response.settings);
    } catch {
      void refreshSettings();
    }
  }

  async function selectEffort(effort: string | null) {
    const current = settingsRef.current;
    if (!current?.default_model) return;
    const modelId = current.default_model;
    const models = { ...current.models };
    if (effort) models[modelId] = { reasoning_effort: effort };
    else delete models[modelId];
    setSettings({ ...current, models });
    try {
      const response = await saveSettings({ models });
      setSettings(response.settings);
    } catch {
      void refreshSettings();
    }
  }

  function handleSaved(response: SettingsResponse) {
    setSettings(response.settings);
    void fetchModels(response.settings.provider, true)
      .then(setCatalog)
      .catch(() => undefined);
    toast({
      title: "Settings saved",
      detail: `Provider: ${response.settings.provider}`,
      tone: "success",
    });
  }

  const providerConfig = settings ? settings.providers[settings.provider] : undefined;
  const configured =
    Boolean(settings?.default_model) &&
    Boolean(
      providerConfig?.has_api_key ||
        isLocalBaseUrl(providerConfig?.base_url) ||
        settings?.provider === "openai_compat",
    );

  return (
    <div className="flex h-dvh overflow-hidden bg-app text-ink">
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/45 backdrop-blur-[1px] lg:hidden"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      <div
        className={`fixed inset-y-0 left-0 z-50 w-68 shrink-0 overflow-hidden transition-[width,transform] duration-200 ease-out lg:static lg:z-auto lg:translate-x-0 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        } ${zenMode ? "lg:w-0 lg:border-r-0" : sidebarCollapsed ? "lg:w-[60px]" : "lg:w-68"}`}
      >
        <Sidebar
          chats={chats}
          activeId={activeId}
          activeView={view}
          activeSettingsTab={settingsTab}
          activeLabCount={activeLabs.length}
          liveSessionIds={liveSessionIds}
          configured={configured}
          profile={profile}
          theme={theme}
          collapsed={sidebarCollapsed}
          onSelect={selectChat}
          onNewChat={newChat}
          onArchive={(id, archived) => {
            void archiveChat(id, archived);
          }}
          onRename={renameChat}
          showArchived={showArchived}
          onToggleArchived={() => setShowArchived((value) => !value)}
          onOpenCommandPalette={() => setPaletteOpen(true)}
          onOpenShortcuts={() => setShortcutsOpen(true)}
          onOpenSettings={() => {
            setSettingsTab("provider");
            setView("settings");
            setSidebarOpen(false);
          }}
          onOpenProfile={() => {
            setSettingsTab("profile");
            setView("settings");
            setSidebarOpen(false);
          }}
          onOpenLabs={() => {
            setView("labs");
            setSidebarOpen(false);
          }}
          onOpenSkills={openSkills}
          onTheme={setTheme}
          onCollapse={() => setSidebarCollapsed(true)}
          onExpand={() => setSidebarCollapsed(false)}
          onClose={() => setSidebarOpen(false)}
        />
      </div>

      <main className="flex min-w-0 flex-1 flex-col">
        {sessionError && (
          <div
            role="alert"
            className="flex items-center justify-between gap-2 border-b border-warn/30 bg-warn/10 px-4 py-2 text-xs text-warn"
          >
            <span>{sessionError}</span>
            <button
              type="button"
              onClick={() => setSessionError(null)}
              className="rounded p-0.5 hover:bg-warn/20"
              aria-label="Dismiss error"
            >
              ×
            </button>
          </div>
        )}
        {view === "settings" ? (
          <SettingsView
            initialTab={settingsTab}
            onTabChange={setSettingsTab}
            onProfileUpdated={setProfile}
            onClose={() => setView("chat")}
            onSaved={handleSaved}
            theme={theme}
            onTheme={setTheme}
            sidebarCollapsed={sidebarCollapsed}
            onToggleSidebar={toggleSidebar}
          />
        ) : view === "skills" ? (
          <Suspense
            fallback={
              <p role="status" className="p-5 text-xs text-muted">
                Loading Skill Map…
              </p>
            }
          >
            <SkillWorkspace
              onOpenSession={openServerSession}
              onPracticeSkill={openSkillPractice}
              sidebarCollapsed={sidebarCollapsed}
              onToggleSidebar={toggleSidebar}
            />
          </Suspense>
        ) : view === "labs" ? (
          <Suspense
            fallback={
              <p role="status" className="p-5 text-xs text-muted">
                Loading Lab Ops…
              </p>
            }
          >
            <LabWorkspace
              onOpenSession={openServerSession}
              onDiscover={newChat}
              drills={drills}
              onLaunchDrill={launchInstantDrill}
              sidebarCollapsed={sidebarCollapsed}
              onToggleSidebar={toggleSidebar}
              onLabMutated={() => {
                void refreshActiveLabs();
              }}
            />
          </Suspense>
        ) : (
          <ChatView
            chat={activeChat}
            busy={busy}
            initialDraft={composerDraft}
            onDraftConsumed={consumeComposerDraft}
            onOpenSkills={openSkills}
            onOpenSession={openServerSession}
            onLaunchDrill={launchInstantDrill}
            drills={drills}
            settings={settings}
            models={catalog?.models ?? []}
            configured={configured}
            activeLabBanner={activeLabs[0] ?? null}
            onSend={send}
            onStop={stop}
            onOpenSettings={() => setView("settings")}
            onSelectModel={selectModel}
            onSelectEffort={selectEffort}
            sidebarCollapsed={sidebarCollapsed}
            onToggleSidebar={toggleSidebar}
            zenMode={zenMode}
            onToggleZenMode={() => setZenMode((v) => !v)}
            onRenameSession={
              activeChat?.sessionId
                ? (goal) => renameChat(activeChat.id, goal)
                : undefined
            }
            onSessionState={() => {
              void changeSessionState();
            }}
            onCreateLearningSession={createLearningSession}
            onLabMutated={() => {
              void refreshActiveLabs();
            }}
          />
        )}
      </main>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        chats={chats}
        drills={drills}
        theme={theme}
        onNewSession={newChat}
        onOpenSkills={openSkills}
        onOpenLabs={() => setView("labs")}
        onOpenProfile={() => {
          setSettingsTab("profile");
          setView("settings");
        }}
        onOpenSettings={() => {
          setSettingsTab("provider");
          setView("settings");
        }}
        onOpenShortcuts={() => setShortcutsOpen(true)}
        onToggleSidebar={toggleSidebar}
        onToggleZenMode={() => setZenMode((v) => !v)}
        onSelectChat={selectChat}
        onLaunchDrill={(drill) => {
          void launchInstantDrill(drill);
        }}
        onTheme={setTheme}
      />

      <ShortcutsModal open={shortcutsOpen} onClose={() => setShortcutsOpen(false)} />
    </div>
  );
}
