import { useCallback, useEffect, useRef, useState } from "react";
import type {
  AppSettings,
  ArchiveCandidate,
  BuiltinDrill,
  Chat,
  LabLibrary,
  LiveCtf,
  ModelInfo,
} from "../types";
import { fetchLiveCtfs, selectArchiveCtf } from "../lib/api";
import { AGENT_ORDER, DELEGATION_AGENTS } from "../lib/agents";
import { sourceRequirementBadge } from "../lib/live-ctfs";
import {
  DEFAULT_DOCK_WIDTH,
  clampDockWidth,
  loadDockWidth,
  saveDockWidth,
} from "../lib/storage";
import AgentChatDialog from "./AgentChatDialog";
import Composer from "./Composer";
import MessageBubble from "./MessageBubble";
import UsageBars from "./UsageBars";
import WorkbenchDock, { type DockTab } from "./WorkbenchDock";
import { type ArtifactDraft } from "./workbench/NotebookTab";
import { Icon, type IconName } from "./icons";

type AgentFilter = "all" | "mentor" | "examiner" | "archivist";

const AGENT_FILTER_COPY: Record<AgentFilter, string> = {
  all: "Main routes each turn across your specialist team automatically.",
  mentor: "Mentor uses Socratic guidance and structured methodology—never handing you flags.",
  examiner: "Examiner evaluates shared artifacts against frozen rubrics and proposes feedback.",
  archivist: "Archivist discovers spoiler-free CTF archive challenges, web docs, and papers.",
};

const DIFFICULTY_ACCENT: Record<string, string> = {
  beginner: "bg-success",
  intermediate: "bg-accent",
  advanced: "bg-warn",
};

const MISSION_STARTERS: {
  title: string;
  subtitle: string;
  tag: string;
  agent: Exclude<AgentFilter, "all">;
  icon: IconName;
  chipClass: string;
  prompt: string;
}[] = [
  {
    title: "Hunt fresh XSS labs",
    subtitle: "Discover recent browser & DOM XSS challenges with writeup signals",
    tag: "Archivist",
    agent: "archivist",
    icon: "terminal",
    chipClass: "border-success/30 bg-success/10 text-success",
    prompt: "Find me some new and interesting XSS CTFs",
  },
  {
    title: "Web exploit chains",
    subtitle: "Search multi-step web challenges worth spinning up locally",
    tag: "Archivist",
    agent: "archivist",
    icon: "layers",
    chipClass: "border-success/30 bg-success/10 text-success",
    prompt: "Find recent interesting web chain CTF challenges",
  },
  {
    title: "Methodology drill",
    subtitle: "Test your SSRF & trust-boundary reasoning with the Examiner",
    tag: "Examiner",
    agent: "examiner",
    icon: "shield",
    chipClass: "border-warn/30 bg-warn/10 text-warn",
    prompt: "Quiz me on SSRF trust boundaries, redirects, and server-side mitigations",
  },
  {
    title: "Guided walkthrough",
    subtitle: "Bring a stuck challenge and get Socratic method hints, not flags",
    tag: "Mentor",
    agent: "mentor",
    icon: "spark",
    chipClass: "border-accent/30 bg-accent-soft text-accent",
    prompt: "I'm practicing authorization bypasses (IDOR). Walk me through a structured methodology for testing object vs function level checks.",
  },
];

interface ChatViewProps {
  chat: Chat | null;
  busy: boolean;
  settings: AppSettings | null;
  models: ModelInfo[];
  configured: boolean;
  drills: BuiltinDrill[];
  activeLabBanner?: LabLibrary["ctfs"][number] | null;
  onSend: (text: string) => void;
  onStop: () => void;
  onOpenSettings: () => void;
  onOpenSkills: () => void;
  onOpenSession: (sessionId: string) => Promise<void>;
  onLaunchDrill: (drill: BuiltinDrill) => Promise<void>;
  onSelectModel: (modelId: string) => void;
  onSelectEffort: (effort: string | null) => void;
  sidebarCollapsed: boolean;
  onToggleSidebar: () => void;
  zenMode?: boolean;
  onToggleZenMode?: () => void;
  onRenameSession?: (goal: string) => Promise<void>;
  onSessionState: () => void;
  onCreateLearningSession: (goal: string) => Promise<void>;
  onLabMutated: () => void;
  initialDraft?: { key: number; text: string } | null;
  onDraftConsumed: () => void;
}

export default function ChatView({
  chat,
  busy,
  settings,
  models,
  configured,
  drills,
  activeLabBanner,
  onSend,
  onStop,
  onOpenSettings,
  onOpenSkills,
  onOpenSession,
  onLaunchDrill,
  onSelectModel,
  onSelectEffort,
  sidebarCollapsed,
  onToggleSidebar,
  zenMode = false,
  onToggleZenMode,
  onRenameSession,
  onSessionState,
  onCreateLearningSession,
  onLabMutated,
  initialDraft,
  onDraftConsumed,
}: ChatViewProps) {
  const [draft, setDraft] = useState("");
  const [renamingHeader, setRenamingHeader] = useState(false);
  const [renameDraft, setRenameDraft] = useState("");
  const [agentChat, setAgentChat] = useState<string | null>(null);
  const [agentFilter, setAgentFilter] = useState<AgentFilter>("all");
  const [showAllDrills, setShowAllDrills] = useState(false);
  const [launchingDrillId, setLaunchingDrillId] = useState<string | null>(null);
  const [dockOpen, setDockOpen] = useState(true);
  const [dockTab, setDockTab] = useState<DockTab>("lab");
  const [dockWidth, setDockWidth] = useState<number>(loadDockWidth);
  const [dockExpanded, setDockExpanded] = useState(false);
  const [draggingDock, setDraggingDock] = useState(false);
  const [activeLab, setActiveLab] = useState<LiveCtf | null>(null);
  const [recommendationCount, setRecommendationCount] = useState(0);
  const [showScrollDown, setShowScrollDown] = useState(false);
  const [labRefreshTick, setLabRefreshTick] = useState(0);
  const [externalDraft, setExternalDraft] = useState<ArtifactDraft | null>(null);
  const externalDraftSeq = useRef(0);
  const [preferredLabView, setPreferredLabView] = useState<{
    key: number;
    view: "live" | "drills" | "discover" | "history";
  } | null>(null);
  const [preferredToolTab, setPreferredToolTab] = useState<{
    key: number;
    tab: "overview" | "repeater" | "source";
  } | null>(null);
  const labViewSeq = useRef(0);
  const toolTabSeq = useRef(0);
  const closeAgentChat = useCallback(() => setAgentChat(null), []);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);
  const appliedDraftKey = useRef<number | null>(null);
  const dockWidthRef = useRef(dockWidth);
  dockWidthRef.current = dockWidth;

  const messages = chat?.messages ?? [];
  const empty = messages.length === 0;
  const hasSession = Boolean(chat?.sessionId);
  const enabledAgents = AGENT_ORDER.filter((name) => settings?.tools[name] !== false);
  const delegationCalls = messages
    .flatMap((message) => message.toolCalls ?? [])
    .filter((call) => DELEGATION_AGENTS.has(call.name));
  const lastDelegatedAgent = delegationCalls.at(-1)?.name;
  const delegationRunning = busy && delegationCalls.some((call) => call.status === "running");

  const composerDisabled = ["paused", "completed", "running"].includes(chat?.runtimeStatus ?? "");

  function openAgentThreads() {
    setAgentChat(lastDelegatedAgent ?? enabledAgents[0] ?? "mentor");
  }

  useEffect(() => {
    setDraft("");
    setActiveLab(null);
    setRecommendationCount(0);
    setShowScrollDown(false);
    stickToBottom.current = true;
  }, [chat?.id]);

  // Keep active lab & archive recommendation count in sync even when the dock is closed.
  useEffect(() => {
    const sid = chat?.sessionId;
    if (!sid || busy) return;
    let disposed = false;
    void fetchLiveCtfs(sid)
      .then((state) => {
        if (disposed) return;
        setRecommendationCount(state.recommendations.length);
        const found = state.ctfs.find((ctf) => ctf.status === "active") ?? null;
        setActiveLab(found);
      })
      .catch(() => {});
    return () => {
      disposed = true;
    };
  }, [chat?.sessionId, chat?.updatedAt, busy]);

  // Auto-open dock on desktop when entering a session; collapse on blank landing unless opened.
  useEffect(() => {
    if (hasSession && window.matchMedia("(min-width: 1280px)").matches) {
      setDockOpen(true);
    } else if (!hasSession) {
      setDockOpen(false);
    }
  }, [hasSession]);

  useEffect(() => {
    if (!initialDraft || appliedDraftKey.current === initialDraft.key) return;
    appliedDraftKey.current = initialDraft.key;
    setDraft(initialDraft.text);
    onDraftConsumed();
  }, [initialDraft, onDraftConsumed]);

  useEffect(() => {
    const element = scrollRef.current;
    if (element && stickToBottom.current) {
      element.scrollTop = element.scrollHeight;
    }
  }, [messages]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && dockOpen && !window.matchMedia("(min-width: 1280px)").matches) {
        setDockOpen(false);
      } else if ((event.metaKey || event.ctrlKey) && event.key === "\\") {
        event.preventDefault();
        setDockOpen((value) => !value);
      }
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [dockOpen]);

  // Drag-resize workbench dock on desktop
  useEffect(() => {
    if (!draggingDock) return;
    const prevCursor = document.body.style.cursor;
    const prevSelect = document.body.style.userSelect;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";

    function onMove(event: MouseEvent) {
      const next = clampDockWidth(window.innerWidth - event.clientX);
      setDockExpanded(false);
      setDockWidth(next);
    }
    function onUp() {
      setDraggingDock(false);
      saveDockWidth(dockWidthRef.current);
    }

    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      document.body.style.cursor = prevCursor;
      document.body.style.userSelect = prevSelect;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, [draggingDock]);

  function scroll() {
    const element = scrollRef.current;
    if (!element) return;
    const atBottom = element.scrollHeight - element.scrollTop - element.clientHeight < 96;
    stickToBottom.current = atBottom;
    setShowScrollDown(!atBottom && element.scrollHeight - element.clientHeight > 160);
  }

  function scrollToBottom() {
    const element = scrollRef.current;
    if (!element) return;
    stickToBottom.current = true;
    setShowScrollDown(false);
    element.scrollTo({ top: element.scrollHeight, behavior: "smooth" });
  }

  const openArchiveDock = useCallback(() => {
    labViewSeq.current += 1;
    setPreferredLabView({ key: labViewSeq.current, view: "discover" });
    setDockTab("lab");
    setDockOpen(true);
  }, []);

  const openRepeaterDock = useCallback(() => {
    labViewSeq.current += 1;
    toolTabSeq.current += 1;
    setPreferredLabView({ key: labViewSeq.current, view: "live" });
    setPreferredToolTab({ key: toolTabSeq.current, tab: "repeater" });
    setDockTab("lab");
    setDockOpen(true);
  }, []);

  const captureSnippetToNotebook = useCallback(
    (snippet: { title: string; kind: string; content: string }) => {
      externalDraftSeq.current += 1;
      setExternalDraft({ key: externalDraftSeq.current, ...snippet });
      setDockTab("notebook");
      setDockOpen(true);
    },
    [],
  );

  const launchChallengeFromCard = useCallback(
    async (candidate: ArchiveCandidate) => {
      const sid = chat?.sessionId;
      if (!sid) return;
      const launched = await selectArchiveCtf(sid, {
        request_id: crypto.randomUUID(),
        candidate_id: candidate.id,
        authorized: true,
        prepare_lab: true,
        acknowledge_untrusted_build: true,
        acknowledge_rootful: true,
      });
      setActiveLab(launched);
      setLabRefreshTick((v) => v + 1);
      labViewSeq.current += 1;
      setPreferredLabView({ key: labViewSeq.current, view: "live" });
      setDockTab("lab");
      setDockOpen(true);
      onLabMutated();
    },
    [chat?.sessionId, onLabMutated],
  );

  function sendText(text: string) {
    const trimmed = text.trim();
    if (!trimmed || busy || composerDisabled) return;
    onSend(trimmed);
  }

  function send() {
    const text = draft.trim();
    if (!text || busy || composerDisabled) return;
    onSend(text);
    setDraft("");
  }

  function openDockOn(tab: DockTab) {
    setDockTab(tab);
    setDockOpen(true);
  }

  async function handleLandingDrill(drill: BuiltinDrill) {
    if (busy || launchingDrillId) return;
    setLaunchingDrillId(drill.id);
    setDockTab("lab");
    setDockOpen(true);
    try {
      await onLaunchDrill(drill);
    } finally {
      setLaunchingDrillId(null);
    }
  }

  const effectiveDockWidth = dockExpanded
    ? clampDockWidth(Math.min(720, Math.floor(window.innerWidth * 0.54)))
    : dockWidth;

  const visibleDrills = showAllDrills ? drills : drills.slice(0, 3);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="ops-header flex h-13 shrink-0 items-center gap-2 border-b border-line px-4">
        <button
          type="button"
          onClick={onToggleSidebar}
          className={`rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink ${
            sidebarCollapsed ? "lg:hidden" : "lg:hidden"
          }`}
          aria-label="Toggle sidebar"
          title="Toggle sidebar"
        >
          <Icon name="panel-left" className="h-4 w-4" />
        </button>

        <div className="flex min-w-0 flex-1 items-center gap-2">
          {renamingHeader && onRenameSession ? (
            <form
              className="flex min-w-0 flex-1 max-w-md items-center gap-1.5"
              onSubmit={(event) => {
                event.preventDefault();
                const cleaned = renameDraft.trim();
                setRenamingHeader(false);
                if (cleaned) void onRenameSession(cleaned);
              }}
            >
              <input
                autoFocus
                value={renameDraft}
                maxLength={2000}
                aria-label="Rename current session"
                onChange={(event) => setRenameDraft(event.target.value)}
                onBlur={() => setRenamingHeader(false)}
                onKeyDown={(event) => {
                  if (event.key === "Escape") setRenamingHeader(false);
                }}
                className="min-w-0 flex-1 rounded-md border border-accent bg-app px-2 py-0.5 font-display text-sm font-semibold text-ink focus:outline-none"
              />
            </form>
          ) : (
            <div className="group/title flex min-w-0 items-center gap-1.5">
              <span className="truncate font-display text-sm font-semibold text-ink">
                {chat?.title ?? "Mission Control"}
              </span>
              {chat?.sessionId && onRenameSession && (
                <button
                  type="button"
                  onClick={() => {
                    setRenameDraft(chat.goal ?? chat.title);
                    setRenamingHeader(true);
                  }}
                  className="hidden rounded p-1 text-faint transition-colors hover:bg-hover hover:text-ink group-hover/title:inline-flex"
                  aria-label="Rename session"
                  title="Rename session"
                >
                  <Icon name="edit" className="h-3 w-3" />
                </button>
              )}
            </div>
          )}
          {chat?.sessionId && (
            <button
              type="button"
              disabled={busy || ["running", "completed"].includes(chat.runtimeStatus ?? "")}
              onClick={onSessionState}
              title={chat.runtimeStatus === "paused" ? "Resume session" : "Pause session"}
              className={`inline-flex shrink-0 items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[10px] font-medium transition-colors disabled:opacity-50 ${
                chat.runtimeStatus === "paused"
                  ? "border-warn/40 bg-warn/10 text-warn hover:bg-warn/20"
                  : "border-line bg-card text-muted hover:border-line-strong hover:text-ink"
              }`}
            >
              <Icon
                name={chat.runtimeStatus === "paused" ? "play" : "pause"}
                className="h-2.5 w-2.5"
              />
              {chat.runtimeStatus === "paused"
                ? "Paused"
                : chat.runtimeStatus === "completed"
                  ? "Completed"
                  : "Guided"}
            </button>
          )}
        </div>

        <UsageBars />

        {!empty && (
          <button
            type="button"
            onClick={openAgentThreads}
            className="flex shrink-0 items-center gap-1.5 rounded-lg border border-line bg-card/85 px-2.5 py-1.5 text-[11px] font-medium text-muted transition-colors hover:border-line-strong hover:text-ink"
            aria-label="Open agent threads"
          >
            <Icon name="users" className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">Agents</span>
            {delegationRunning && (
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-warn" />
            )}
            <span className="rounded bg-app px-1 font-mono text-[10px] tabular-nums text-faint">
              {delegationCalls.length}
            </span>
          </button>
        )}

        {onToggleZenMode && (
          <button
            type="button"
            onClick={onToggleZenMode}
            title="Toggle Zen Focus Mode (Ctrl/⌘+Shift+F)"
            aria-label={zenMode ? "Exit Focus Mode" : "Enter Focus Mode"}
            className={`hidden shrink-0 items-center gap-1.5 rounded-lg border px-2 py-1.5 text-[11px] font-medium transition-colors lg:inline-flex ${
              zenMode
                ? "border-purple/45 bg-purple/12 text-purple"
                : "border-line bg-card/85 text-muted hover:border-line-strong hover:text-ink"
            }`}
          >
            <Icon name="focus" className="h-3.5 w-3.5" />
            {zenMode && <span>Exit Focus</span>}
          </button>
        )}

        <button
          type="button"
          onClick={() => setDockOpen((value) => !value)}
          aria-expanded={dockOpen}
          className={`flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-all ${
            dockOpen
              ? "border-accent/45 bg-accent-soft text-accent"
              : "border-line bg-card/85 text-muted hover:border-line-strong hover:text-ink"
          }`}
          title="Toggle Lab, Notebook & Rubric dock (Ctrl/⌘+\)"
        >
          <Icon name="panel-right" className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Workbench</span>
          {activeLab && (
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                activeLab.lab_status === "running"
                  ? "bg-success ring-2 ring-success/25"
                  : activeLab.lab_status === "starting"
                    ? "animate-pulse bg-accent"
                    : "bg-warn"
              }`}
            />
          )}
        </button>
      </header>

      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        <div className="relative flex min-w-0 flex-1 flex-col">
          {!hasSession && !empty && (
            <p className="border-b border-line bg-card/60 px-4 py-1.5 text-[11px] text-faint">
              Legacy local transcript. Sending a message starts a fresh server-owned session without
              importing old agent history.
            </p>
          )}
          {chat?.runtimeStatus === "paused" && (
            <div
              role="status"
              className="flex items-center justify-between border-b border-warn/25 bg-warn/10 px-4 py-2 text-xs text-warn"
            >
              <span>Session paused. Resume to continue chatting or modifying lab records.</span>
              <button
                type="button"
                onClick={onSessionState}
                className="font-semibold underline underline-offset-2"
              >
                Resume
              </button>
            </div>
          )}
          {chat?.runtimeStatus === "completed" && (
            <p
              role="status"
              className="border-b border-line bg-card/60 px-4 py-1.5 text-xs text-faint"
            >
              Session completed. Start a new session to continue practicing.
            </p>
          )}
          {chat?.runtimeStatus === "running" && !busy && (
            <p
              role="status"
              className="border-b border-warn/25 bg-warn/10 px-4 py-2 text-xs text-warn"
            >
              A task is already running in this session. Reload to refresh its status before sending.
            </p>
          )}

          <div ref={scrollRef} onScroll={scroll} className="min-h-0 flex-1 overflow-y-auto">
            {empty && !hasSession ? (
              <div className="ops-canvas flex min-h-full items-center justify-center px-5 py-8">
                <div className="animate-fade-up w-full max-w-2xl space-y-6">
                  <div className="text-center">
                    <span className="ops-card glow-accent mx-auto mb-4 flex h-15 w-15 items-center justify-center rounded-2xl border border-line-strong bg-card/95 shadow-card">
                      <span className="logo-mark h-8.5 w-10.5" aria-hidden="true" />
                    </span>
                    <p className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-line bg-card/75 px-2.5 py-0.5 font-mono text-[9.5px] font-medium tracking-[0.16em] text-faint uppercase">
                      <span className="h-1.5 w-1.5 rounded-full bg-success" />
                      Local-first cybersecurity studio
                    </p>
                    <h1 className="font-display text-3xl font-bold tracking-tight text-ink sm:text-4xl">
                      Sharpen the method.{" "}
                      <span className="bg-gradient-to-r from-accent via-purple to-accent bg-clip-text text-transparent">
                        Land the exploit.
                      </span>
                    </h1>
                    <p className="mx-auto mt-2.5 max-w-lg text-sm leading-6 text-muted">
                      Isolated local CTF labs, Socratic guidance, and honest competency evidence—
                      built to train you, not solve for you.
                    </p>

                    <div
                      className="mt-4 flex flex-wrap items-center justify-center gap-1.5 font-mono text-[10px]"
                      role="group"
                      aria-label="Filter mission starters by agent"
                    >
                      <button
                        type="button"
                        onClick={() => setAgentFilter("all")}
                        aria-pressed={agentFilter === "all"}
                        className={`rounded-full border px-2.5 py-1 transition-all ${
                          agentFilter === "all"
                            ? "border-line-strong bg-hover text-ink"
                            : "border-line bg-card/75 text-faint hover:text-ink"
                        }`}
                      >
                        Main routes
                      </button>
                      {settings?.tools.mentor !== false && (
                        <button
                          type="button"
                          onClick={() =>
                            setAgentFilter((v) => (v === "mentor" ? "all" : "mentor"))
                          }
                          aria-pressed={agentFilter === "mentor"}
                          className={`rounded-full border px-2.5 py-1 transition-all ${
                            agentFilter === "mentor"
                              ? "border-accent bg-accent-soft text-accent ring-1 ring-accent/35"
                              : "border-accent/30 bg-accent-soft/70 text-accent hover:border-accent/60"
                          }`}
                        >
                          Mentor · teaches
                        </button>
                      )}
                      {settings?.tools.examiner !== false && (
                        <button
                          type="button"
                          onClick={() =>
                            setAgentFilter((v) => (v === "examiner" ? "all" : "examiner"))
                          }
                          aria-pressed={agentFilter === "examiner"}
                          className={`rounded-full border px-2.5 py-1 transition-all ${
                            agentFilter === "examiner"
                              ? "border-warn bg-warn/15 text-warn ring-1 ring-warn/35"
                              : "border-warn/30 bg-warn/10 text-warn hover:border-warn/60"
                          }`}
                        >
                          Examiner · evaluates
                        </button>
                      )}
                      {settings?.tools.archivist !== false && (
                        <button
                          type="button"
                          onClick={() =>
                            setAgentFilter((v) => (v === "archivist" ? "all" : "archivist"))
                          }
                          aria-pressed={agentFilter === "archivist"}
                          className={`rounded-full border px-2.5 py-1 transition-all ${
                            agentFilter === "archivist"
                              ? "border-success bg-success/15 text-success ring-1 ring-success/35"
                              : "border-success/30 bg-success/10 text-success hover:border-success/60"
                          }`}
                        >
                          Archivist · discovers
                        </button>
                      )}
                    </div>
                    <p className="mt-2 font-mono text-[10.5px] text-faint">
                      {AGENT_FILTER_COPY[agentFilter]}
                    </p>
                  </div>

                  {activeLabBanner && (() => {
                    const isLiveRunning =
                      activeLabBanner.lab_status === "running" ||
                      activeLabBanner.lab_status === "starting";
                    return (
                      <div
                        className={`ops-card flex flex-wrap items-center gap-3 rounded-xl border px-4 py-3 ${
                          isLiveRunning
                            ? "border-success/40 bg-success/10"
                            : "border-line-strong bg-card/80"
                        }`}
                      >
                        <span
                          className={`h-2.5 w-2.5 shrink-0 rounded-full ${
                            isLiveRunning
                              ? "animate-pulse bg-success ring-4 ring-success/20"
                              : "bg-line-strong"
                          }`}
                        />
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-xs font-semibold text-ink">
                            {isLiveRunning ? "Live lab:" : "Saved lab session:"}{" "}
                            {activeLabBanner.challenge.title}
                          </p>
                          <p className="font-mono text-[10px] text-muted">
                            {activeLabBanner.lab_status.replaceAll("_", " ")} ·{" "}
                            {activeLabBanner.points} pts
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => {
                            void onOpenSession(activeLabBanner.session_id);
                          }}
                          className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                            isLiveRunning
                              ? "bg-success text-on-accent hover:opacity-90"
                              : "border border-line-strong bg-app text-ink hover:border-accent/45 hover:text-accent"
                          }`}
                        >
                          {isLiveRunning ? "Resume lab →" : "Open session →"}
                        </button>
                      </div>
                    );
                  })()}

                  {drills.length > 0 && (
                    <section className="space-y-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 font-mono text-[10px] font-semibold tracking-[0.14em] text-faint uppercase">
                          <span className="h-1.5 w-1.5 rounded-full bg-success" />
                          Instant Practice Labs · No Docker or API key
                        </span>
                        {drills.length > 3 ? (
                          <button
                            type="button"
                            onClick={() => setShowAllDrills((v) => !v)}
                            className="inline-flex items-center gap-1 rounded-md border border-line bg-card/80 px-2 py-0.5 font-mono text-[10px] text-muted transition-colors hover:border-accent/45 hover:text-accent"
                          >
                            {showAllDrills ? "Show top 3" : `Show all ${drills.length}`}
                            <Icon
                              name={showAllDrills ? "chevron-up" : "chevron-down"}
                              className="h-3 w-3"
                            />
                          </button>
                        ) : (
                          <span className="font-mono text-[10px] text-faint">
                            {drills.length} built-in drills
                          </span>
                        )}
                      </div>
                      <div className="grid gap-2.5 sm:grid-cols-3">
                        {visibleDrills.map((drill) => {
                          const srcBadge = sourceRequirementBadge(drill.source_requirement);
                          const isLaunching = launchingDrillId === drill.id;
                          return (
                            <button
                              key={drill.id}
                              type="button"
                              disabled={busy || Boolean(launchingDrillId)}
                              onClick={() => void handleLandingDrill(drill)}
                              className="ops-card-interactive group relative flex flex-col gap-1.5 overflow-hidden rounded-xl border border-line bg-card/90 p-3 text-left hover:border-success/50 hover:bg-hover/70 disabled:opacity-55"
                            >
                              <span
                                aria-hidden="true"
                                className={`absolute inset-x-0 top-0 h-[2px] opacity-60 transition-opacity group-hover:opacity-100 ${
                                  DIFFICULTY_ACCENT[drill.difficulty] ?? "bg-accent"
                                }`}
                              />
                              <div className="flex items-center justify-between gap-2 pt-0.5">
                                <span className="rounded border border-success/30 bg-success/10 px-1.5 py-0.5 font-mono text-[9px] text-success uppercase">
                                  {drill.difficulty}
                                </span>
                                <span className="font-mono text-[9px] text-faint tabular-nums">
                                  ~{drill.estimated_minutes}m
                                </span>
                              </div>
                              <span className="font-display text-xs font-semibold text-ink transition-colors group-hover:text-success">
                                {drill.title}
                              </span>
                              <p className="line-clamp-2 text-[11px] leading-4 text-faint">
                                {drill.summary}
                              </p>
                              <div className="mt-auto flex items-center justify-between gap-2 pt-1.5">
                                <span className="font-mono text-[10px] font-medium text-accent">
                                  {isLaunching ? "Launching…" : "Launch live →"}
                                </span>
                                {srcBadge && (
                                  <span
                                    title={srcBadge.reason}
                                    className={`font-mono text-[9px] ${
                                      srcBadge.mode === "required"
                                        ? "font-semibold text-accent"
                                        : "text-faint"
                                    }`}
                                  >
                                    {srcBadge.mode === "required" ? "white-box" : "black-box"}
                                  </span>
                                )}
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    </section>
                  )}

                  <div className="grid gap-2.5 sm:grid-cols-2">
                    {MISSION_STARTERS.map((starter) => {
                      const matches = agentFilter === "all" || starter.agent === agentFilter;
                      return (
                        <button
                          key={starter.title}
                          type="button"
                          disabled={busy}
                          onClick={() => {
                            if (configured) sendText(starter.prompt);
                            else setDraft(starter.prompt);
                          }}
                          className={`ops-card-interactive group flex flex-col gap-1.5 rounded-xl border bg-card/90 p-3.5 text-left disabled:opacity-50 ${
                            matches
                              ? agentFilter !== "all"
                                ? "border-accent/55 bg-card ring-1 ring-accent/20"
                                : "border-line hover:border-accent/50 hover:bg-hover/70"
                              : "border-line/60 opacity-40 hover:opacity-85"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="flex items-center gap-2 font-display text-xs font-semibold text-ink group-hover:text-accent">
                              <span
                                className={`flex h-6 w-6 items-center justify-center rounded-lg border ${starter.chipClass}`}
                              >
                                <Icon name={starter.icon} className="h-3.5 w-3.5" />
                              </span>
                              {starter.title}
                            </span>
                            <span className="rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[9px] text-faint">
                              {starter.tag}
                            </span>
                          </div>
                          <p className="text-xs leading-5 text-muted">{starter.subtitle}</p>
                        </button>
                      );
                    })}
                  </div>

                  <div className="flex items-center justify-center gap-4 text-xs text-faint">
                    <button
                      type="button"
                      onClick={() => openDockOn("lab")}
                      className="inline-flex items-center gap-1.5 font-mono text-[11px] text-muted transition-colors hover:text-accent"
                    >
                      <Icon name="book" className="h-3.5 w-3.5" />
                      Start offline session (no AI)
                    </button>
                    <span className="opacity-30">·</span>
                    <button
                      type="button"
                      onClick={onOpenSkills}
                      className="inline-flex items-center gap-1.5 font-mono text-[11px] text-muted transition-colors hover:text-accent"
                    >
                      <Icon name="compass" className="h-3.5 w-3.5" />
                      Explore Skill Map
                    </button>
                  </div>
                </div>
              </div>
            ) : (
              <div className="mx-auto w-full max-w-[780px] space-y-6 px-4 pt-6 pb-10 sm:px-6">
                {chat?.goal && (
                  <div className="ops-card flex items-center gap-2.5 rounded-2xl border border-line/85 bg-card/65 px-3.5 py-2 text-xs">
                    <Icon name="flag" className="h-3.5 w-3.5 shrink-0 text-accent" />
                    <span className="min-w-0 flex-1 truncate text-muted">
                      <span className="font-mono text-[10px] tracking-wider text-faint uppercase">
                        Goal ·{" "}
                      </span>
                      <span className="text-ink">{chat.goal}</span>
                    </span>
                    <div className="flex shrink-0 items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => openDockOn("notebook")}
                        className="rounded-md px-2 py-0.5 font-mono text-[10px] text-muted transition-colors hover:bg-hover hover:text-accent"
                      >
                        Notes
                      </button>
                      <button
                        type="button"
                        onClick={() => openDockOn("rubric")}
                        className="rounded-md px-2 py-0.5 font-mono text-[10px] text-muted transition-colors hover:bg-hover hover:text-accent"
                      >
                        Rubric
                      </button>
                    </div>
                  </div>
                )}

                {empty && hasSession && (
                  <div className="ops-card rounded-2xl border border-dashed border-line bg-card/45 px-5 py-8 text-center">
                    <p className="font-display text-sm font-semibold text-ink">
                      Guided session ready
                    </p>
                    <p className="mt-1 text-xs text-muted">
                      Ask NoeSIS to find a challenge, type <kbd className="rounded border border-line bg-app px-1 font-mono text-[10px] text-ink">/</kbd> for commands, or use the Workbench dock.
                    </p>
                  </div>
                )}

                {messages.map((message) => (
                  <MessageBubble
                    key={message.id}
                    message={message}
                    sessionId={chat?.sessionId}
                    activeLab={activeLab}
                    writable={!busy && !composerDisabled}
                    onOpenAgentChat={setAgentChat}
                    onLaunchChallenge={launchChallengeFromCard}
                    onOpenArchive={openArchiveDock}
                    onCaptureToNotebook={hasSession ? captureSnippetToNotebook : undefined}
                  />
                ))}
              </div>
            )}
          </div>

          <div className="relative mx-auto w-full max-w-[780px] shrink-0 px-4 pt-1 pb-4 sm:px-6">
            {showScrollDown && !(empty && !hasSession) && (
              <div className="pointer-events-none absolute -top-11 right-0 left-0 flex justify-center">
                <button
                  type="button"
                  onClick={scrollToBottom}
                  aria-label="Scroll to latest message"
                  className="ops-card pointer-events-auto inline-flex items-center gap-1 rounded-full border border-line-strong bg-card/95 px-3 py-1 font-mono text-[10.5px] text-muted shadow-card backdrop-blur-md transition-colors hover:text-ink"
                >
                  Jump to latest ↓
                </button>
              </div>
            )}
            {hasSession && !activeLab && recommendationCount > 0 && !dockOpen && (
              <div className="ops-card mb-2.5 flex flex-wrap items-center gap-2.5 rounded-xl border border-accent/35 bg-accent-soft px-3.5 py-2.5 text-xs">
                <span className="h-2 w-2 shrink-0 rounded-full bg-accent" />
                <p className="min-w-0 flex-1 text-ink">
                  <span className="font-semibold">
                    {recommendationCount} archive CTF card{recommendationCount === 1 ? "" : "s"} ready
                  </span>
                  <span className="hidden text-muted sm:inline">
                    {" "}— review, authorize, and launch in Workbench.
                  </span>
                </p>
                <button
                  type="button"
                  onClick={openArchiveDock}
                  className="shrink-0 rounded-lg bg-accent px-2.5 py-1 text-[11px] font-semibold text-on-accent transition-colors hover:bg-accent-hover"
                >
                  Open Archive cards →
                </button>
              </div>
            )}

            {settings && !configured && (
              <div className="mb-2.5 flex items-center gap-2 rounded-xl border border-warn/30 bg-warn/10 px-3 py-2 text-xs text-warn">
                <Icon name="alert" className="h-3.5 w-3.5 shrink-0" />
                <p className="flex-1">
                  Connect Ollama, OpenAI, OpenRouter, or a local endpoint for AI guidance. Instant
                  labs work offline.
                </p>
                <button
                  type="button"
                  onClick={onOpenSettings}
                  className="font-semibold underline underline-offset-2"
                >
                  Open settings
                </button>
              </div>
            )}

            <Composer
              value={draft}
              onChange={setDraft}
              onSend={send}
              onStop={onStop}
              busy={busy}
              disabled={composerDisabled}
              models={models}
              settings={settings}
              usage={
                chat?.usage ?? {
                  input_tokens: 0,
                  output_tokens: 0,
                  cache_read_tokens: 0,
                  cache_write_tokens: 0,
                  requests: 0,
                  total_tokens: 0,
                  cache_rate: 0,
                }
              }
              lastContext={chat?.lastContext ?? null}
              activeLab={activeLab}
              canRequestHint={configured && settings?.tools.mentor !== false}
              onRequestHint={() =>
                sendText("/hint Give me one short conceptual hint for the active CTF.")
              }
              onOpenLabDock={() => openDockOn("lab")}
              onOpenRepeater={openRepeaterDock}
              onSelectModel={onSelectModel}
              onSelectEffort={onSelectEffort}
              onOpenSettings={onOpenSettings}
            />
          </div>
        </div>

        {/* Right Workbench Dock: drag-resizable side-by-side on xl+, slide-over drawer below xl */}
        {dockOpen && (
          <>
            <div
              className="fixed inset-0 z-40 bg-black/45 backdrop-blur-[2px] xl:hidden"
              onClick={() => setDockOpen(false)}
              aria-hidden="true"
            />
            <div
              role="separator"
              aria-orientation="vertical"
              aria-label="Resize workbench panel"
              title="Drag to resize · Double-click to reset width"
              onMouseDown={(event) => {
                event.preventDefault();
                setDraggingDock(true);
              }}
              onDoubleClick={() => {
                setDockExpanded(false);
                setDockWidth(DEFAULT_DOCK_WIDTH);
                saveDockWidth(DEFAULT_DOCK_WIDTH);
              }}
              className={`group hidden w-1.5 shrink-0 cursor-col-resize items-center justify-center border-l border-line transition-colors xl:flex ${
                draggingDock ? "bg-accent/25" : "bg-transparent hover:bg-accent/15"
              }`}
            >
              <span
                className={`h-8 w-[3px] rounded-full transition-colors ${
                  draggingDock ? "bg-accent" : "bg-line-strong/60 group-hover:bg-accent"
                }`}
              />
            </div>
            <div
              style={{ ["--dock-w" as string]: `${effectiveDockWidth}px` }}
              className="fixed inset-y-0 right-0 z-50 w-[min(92vw,440px)] border-l border-line shadow-card xl:static xl:z-auto xl:w-[var(--dock-w)] xl:shrink-0 xl:border-l-0 xl:shadow-none"
            >
              <WorkbenchDock
                sessionId={chat?.sessionId}
                goal={chat?.goal ?? ""}
                runtimeStatus={chat?.runtimeStatus}
                refreshKey={(chat?.updatedAt ?? 0) + labRefreshTick}
                busy={busy}
                configured={configured && settings?.tools.mentor !== false}
                tab={dockTab}
                expanded={dockExpanded}
                onToggleExpand={() => setDockExpanded((v) => !v)}
                onTabChange={setDockTab}
                onClose={() => setDockOpen(false)}
                onOpenSkills={onOpenSkills}
                onCreateSession={onCreateLearningSession}
                onHint={() =>
                  sendText("/hint Give me one short conceptual hint for the active CTF.")
                }
                onRequestExaminer={() => {
                  sendText(
                    "Please review my shared reasoning and artifacts against the attached formative rubric and propose criterion feedback.",
                  );
                }}
                onDraftPrompt={(prompt) => setDraft(prompt)}
                onActiveLabChange={setActiveLab}
                onLabMutated={onLabMutated}
                activeLab={activeLab}
                onRecommendationsChange={setRecommendationCount}
                preferredLabView={preferredLabView}
                preferredToolTab={preferredToolTab}
                externalArtifactDraft={externalDraft}
              />
            </div>
          </>
        )}
      </div>

      {agentChat && (
        <AgentChatDialog
          agent={agentChat}
          messages={messages}
          sessions={chat?.agentSessions ?? []}
          enabledAgents={enabledAgents}
          onSelectAgent={setAgentChat}
          onClose={closeAgentChat}
        />
      )}
    </div>
  );
}
