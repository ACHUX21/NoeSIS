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
import AgentChatDialog from "./AgentChatDialog";
import Composer from "./Composer";
import MessageBubble from "./MessageBubble";
import UsageBars from "./UsageBars";
import WorkbenchDock, { type DockTab } from "./WorkbenchDock";
import { Icon, type IconName } from "./icons";

const MISSION_STARTERS: {
  title: string;
  subtitle: string;
  tag: string;
  icon: IconName;
  prompt: string;
}[] = [
  {
    title: "Hunt fresh XSS labs",
    subtitle: "Discover recent browser & DOM XSS challenges with writeup signals",
    tag: "Archivist",
    icon: "terminal",
    prompt: "Find me some new and interesting XSS CTFs",
  },
  {
    title: "Web exploit chains",
    subtitle: "Search multi-step web challenges worth spinning up locally",
    tag: "Archivist",
    icon: "layers",
    prompt: "Find recent interesting web chain CTF challenges",
  },
  {
    title: "Methodology drill",
    subtitle: "Test your SSRF & trust-boundary reasoning with the Examiner",
    tag: "Examiner",
    icon: "shield",
    prompt: "Quiz me on SSRF trust boundaries, redirects, and server-side mitigations",
  },
  {
    title: "Guided walkthrough",
    subtitle: "Bring a stuck challenge and get Socratic method hints, not flags",
    tag: "Mentor",
    icon: "spark",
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
  onSessionState,
  onCreateLearningSession,
  onLabMutated,
  initialDraft,
  onDraftConsumed,
}: ChatViewProps) {
  const [draft, setDraft] = useState("");
  const [agentChat, setAgentChat] = useState<string | null>(null);
  const [dockOpen, setDockOpen] = useState(true);
  const [dockTab, setDockTab] = useState<DockTab>("lab");
  const [activeLab, setActiveLab] = useState<LiveCtf | null>(null);
  const [recommendationCount, setRecommendationCount] = useState(0);
  const [showScrollDown, setShowScrollDown] = useState(false);
  const [labRefreshTick, setLabRefreshTick] = useState(0);
  const [preferredLabView, setPreferredLabView] = useState<{
    key: number;
    view: "live" | "drills" | "discover" | "history";
  } | null>(null);
  const labViewSeq = useRef(0);
  const closeAgentChat = useCallback(() => setAgentChat(null), []);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);
  const appliedDraftKey = useRef<number | null>(null);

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

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="flex h-13 shrink-0 items-center gap-2 border-b border-line bg-app/90 px-4">
        <button
          type="button"
          onClick={onToggleSidebar}
          className={`rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink ${
            sidebarCollapsed ? "" : "lg:hidden"
          }`}
          aria-label="Toggle sidebar"
          title="Toggle sidebar"
        >
          <Icon name="panel-left" className="h-4 w-4" />
        </button>

        <div className="flex min-w-0 flex-1 items-center gap-2">
          <span className="truncate font-display text-sm font-semibold text-ink">
            {chat?.title ?? "Mission Control"}
          </span>
          {chat?.sessionId && (
            <button
              type="button"
              disabled={busy || ["running", "completed"].includes(chat.runtimeStatus ?? "")}
              onClick={onSessionState}
              title={
                chat.runtimeStatus === "paused"
                  ? "Resume session"
                  : "Pause session"
              }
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
            className="flex shrink-0 items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 py-1.5 text-[11px] font-medium text-muted transition-colors hover:border-line-strong hover:text-ink"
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

        <button
          type="button"
          onClick={() => setDockOpen((value) => !value)}
          aria-expanded={dockOpen}
          className={`flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
            dockOpen
              ? "border-accent/40 bg-accent-soft text-accent"
              : "border-line bg-card text-muted hover:border-line-strong hover:text-ink"
          }`}
          title="Toggle Lab, Notebook & Rubric dock"
        >
          <Icon name="panel-right" className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Workbench</span>
          {activeLab && (
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                activeLab.lab_status === "running"
                  ? "bg-success"
                  : activeLab.lab_status === "starting"
                    ? "animate-pulse bg-accent"
                    : "bg-warn"
              }`}
            />
          )}
        </button>
      </header>

      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        <div className="flex min-w-0 flex-1 flex-col">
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
              <div className="workbench-grid flex min-h-full items-center justify-center px-5 py-8">
                <div className="animate-fade-up w-full max-w-2xl space-y-6">
                  <div className="text-center">
                    <span className="glow-accent mx-auto mb-5 flex h-16 w-16 items-center justify-center rounded-2xl border border-line-strong bg-card shadow-card">
                      <span className="logo-mark h-9 w-11" aria-hidden="true" />
                    </span>
                    <h1 className="font-display text-3xl font-bold tracking-tight text-ink sm:text-4xl">
                      Sharpen the method. Land the exploit.
                    </h1>
                    <p className="mx-auto mt-2.5 max-w-lg text-sm text-muted">
                      Isolated local CTF labs, Socratic guidance, and honest competency evidence—
                      built to train you, not solve for you.
                    </p>

                    <div className="mt-4 flex flex-wrap items-center justify-center gap-2 font-mono text-[10px]">
                      <span className="rounded-md border border-line bg-card/80 px-2 py-1 text-faint">
                        Main routes
                      </span>
                      {settings?.tools.mentor !== false && (
                        <span className="rounded-md border border-accent/30 bg-accent-soft px-2 py-1 text-accent">
                          Mentor · teaches
                        </span>
                      )}
                      {settings?.tools.examiner !== false && (
                        <span className="rounded-md border border-warn/30 bg-warn/10 px-2 py-1 text-warn">
                          Examiner · evaluates
                        </span>
                      )}
                      {settings?.tools.archivist !== false && (
                        <span className="rounded-md border border-success/30 bg-success/10 px-2 py-1 text-success">
                          Archivist · discovers
                        </span>
                      )}
                    </div>
                  </div>

                  {activeLabBanner && (
                    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-success/35 bg-success/10 px-4 py-3">
                      <span className="h-2 w-2 animate-pulse rounded-full bg-success" />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-xs font-semibold text-ink">
                          Active lab: {activeLabBanner.challenge.title}
                        </p>
                        <p className="font-mono text-[10px] text-muted">
                          {activeLabBanner.lab_status.replaceAll("_", " ")} · {activeLabBanner.points} pts
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          void onOpenSession(activeLabBanner.session_id);
                        }}
                        className="rounded-lg bg-success px-3 py-1.5 text-xs font-semibold text-on-accent transition-opacity hover:opacity-90"
                      >
                        Resume lab →
                      </button>
                    </div>
                  )}

                  {drills.length > 0 && (
                    <section className="space-y-2.5">
                      <div className="flex items-center justify-between">
                        <span className="inline-flex items-center gap-1.5 font-mono text-[10px] font-semibold tracking-[0.14em] text-faint uppercase">
                          <span className="h-1.5 w-1.5 rounded-full bg-success" />
                          Instant Practice Labs · No Docker or API key
                        </span>
                        <span className="font-mono text-[10px] text-faint">
                          {drills.length} built-in drills
                        </span>
                      </div>
                      <div className="grid gap-2 sm:grid-cols-3">
                        {drills.slice(0, 3).map((drill) => (
                          <button
                            key={drill.id}
                            type="button"
                            disabled={busy}
                            onClick={() => {
                              setDockTab("lab");
                              setDockOpen(true);
                              void onLaunchDrill(drill);
                            }}
                            className="group flex flex-col gap-1.5 rounded-xl border border-line bg-card/90 p-3 text-left transition-all hover:border-success/50 hover:bg-hover/70 disabled:opacity-50"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="rounded border border-success/30 bg-success/10 px-1.5 py-0.5 font-mono text-[9px] text-success uppercase">
                                {drill.difficulty}
                              </span>
                              <span className="font-mono text-[9px] text-faint">
                                ~{drill.estimated_minutes}m
                              </span>
                            </div>
                            <span className="font-display text-xs font-semibold text-ink group-hover:text-success">
                              {drill.title}
                            </span>
                            <span className="font-mono text-[10px] text-accent">
                              Launch live →
                            </span>
                          </button>
                        ))}
                      </div>
                    </section>
                  )}

                  <div className="grid gap-2.5 sm:grid-cols-2">
                    {MISSION_STARTERS.map((starter) => (
                      <button
                        key={starter.title}
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          if (configured) sendText(starter.prompt);
                          else setDraft(starter.prompt);
                        }}
                        className="group flex flex-col gap-1.5 rounded-xl border border-line bg-card/90 p-3.5 text-left transition-all hover:border-accent/50 hover:bg-hover/70 disabled:opacity-50"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="flex items-center gap-2 font-display text-xs font-semibold text-ink group-hover:text-accent">
                            <Icon name={starter.icon} className="h-3.5 w-3.5 text-accent" />
                            {starter.title}
                          </span>
                          <span className="rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[9px] text-faint">
                            {starter.tag}
                          </span>
                        </div>
                        <p className="text-xs leading-5 text-muted">{starter.subtitle}</p>
                      </button>
                    ))}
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
                  <div className="flex items-center gap-2.5 rounded-2xl border border-line/80 bg-card/50 px-3.5 py-2 text-xs">
                    <Icon name="flag" className="h-3.5 w-3.5 shrink-0 text-accent" />
                    <span className="min-w-0 flex-1 truncate text-muted">
                      <span className="font-mono text-[10px] tracking-wider text-faint uppercase">
                        Goal ·{" "}
                      </span>
                      <span className="text-ink">{chat.goal}</span>
                    </span>
                    <button
                      type="button"
                      onClick={() => openDockOn("notebook")}
                      className="shrink-0 font-mono text-[10px] text-accent hover:underline"
                    >
                      Notes
                    </button>
                  </div>
                )}

                {empty && hasSession && (
                  <div className="rounded-2xl border border-dashed border-line bg-card/40 px-5 py-8 text-center">
                    <p className="font-display text-sm font-semibold text-ink">
                      Guided session ready
                    </p>
                    <p className="mt-1 text-xs text-muted">
                      Ask NoeSIS to find a challenge, or use the Workbench dock to search the
                      archive, track a manual attempt, or attach a rubric.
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
                  />
                ))}
              </div>
            )}
          </div>

          <div className="relative mx-auto w-full max-w-[780px] shrink-0 px-4 pb-4 sm:px-6">
            {showScrollDown && (
              <div className="pointer-events-none absolute -top-11 right-0 left-0 flex justify-center">
                <button
                  type="button"
                  onClick={scrollToBottom}
                  aria-label="Scroll to latest message"
                  className="pointer-events-auto inline-flex items-center gap-1 rounded-full border border-line bg-card/95 px-3 py-1 font-mono text-[10.5px] text-muted shadow-card backdrop-blur transition-colors hover:border-line-strong hover:text-ink"
                >
                  Jump to latest ↓
                </button>
              </div>
            )}
            {hasSession && !activeLab && recommendationCount > 0 && !dockOpen && (
              <div className="mb-2.5 flex flex-wrap items-center gap-2.5 rounded-xl border border-accent/35 bg-accent-soft px-3.5 py-2.5 text-xs">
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
                  onClick={() => {
                    labViewSeq.current += 1;
                    setPreferredLabView({ key: labViewSeq.current, view: "discover" });
                    setDockTab("lab");
                    setDockOpen(true);
                  }}
                  className="shrink-0 rounded-lg bg-accent px-2.5 py-1 text-[11px] font-semibold text-on-accent transition-colors hover:bg-accent-hover"
                >
                  Open Archive cards →
                </button>
              </div>
            )}

            {settings && !configured && (
              <div className="mb-2.5 flex items-center gap-2 rounded-xl border border-warn/30 bg-warn/10 px-3 py-2 text-xs text-warn">
                <Icon name="alert" className="h-3.5 w-3.5 shrink-0" />
                <p className="flex-1">Connect Ollama, OpenAI, OpenRouter, or a local endpoint for AI guidance. Instant labs work offline.</p>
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
              onSelectModel={onSelectModel}
              onSelectEffort={onSelectEffort}
              onOpenSettings={onOpenSettings}
            />
          </div>
        </div>

        {/* Right Workbench Dock: side-by-side on xl+, slide-over drawer below xl */}
        {dockOpen && (
          <>
            <div
              className="fixed inset-0 z-40 bg-black/45 backdrop-blur-[1px] xl:hidden"
              onClick={() => setDockOpen(false)}
              aria-hidden="true"
            />
            <div className="fixed inset-y-0 right-0 z-50 w-[min(92vw,420px)] border-l border-line shadow-card xl:static xl:z-auto xl:w-[410px] xl:shrink-0 xl:shadow-none 2xl:w-[440px]">
              <WorkbenchDock
                sessionId={chat?.sessionId}
                goal={chat?.goal ?? ""}
                runtimeStatus={chat?.runtimeStatus}
                refreshKey={(chat?.updatedAt ?? 0) + labRefreshTick}
                busy={busy}
                configured={configured && settings?.tools.mentor !== false}
                tab={dockTab}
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
