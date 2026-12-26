import { useEffect, useRef, useState } from "react";
import type { Chat, Theme, UserProfile } from "../types";
import { relativeTime } from "../lib/format";
import { THEME_GROUPS, themeOption } from "../lib/themes";
import { Icon } from "./icons";

interface SidebarProps {
  chats: Chat[];
  activeId: string | null;
  activeView: "chat" | "settings" | "labs" | "skills";
  activeSettingsTab?: string;
  activeLabCount: number;
  liveSessionIds: Set<string>;
  configured: boolean;
  profile: UserProfile | null;
  theme: Theme;
  collapsed?: boolean;
  onSelect: (id: string) => void;
  onNewChat: () => void;
  onArchive: (id: string, archived: boolean) => void;
  onRename: (id: string, goal: string) => Promise<void>;
  showArchived: boolean;
  onToggleArchived: () => void;
  onOpenCommandPalette: () => void;
  onOpenShortcuts: () => void;
  onOpenSettings: () => void;
  onOpenProfile: () => void;
  onOpenLabs: () => void;
  onOpenSkills: () => void;
  onTheme: (theme: Theme) => void;
  onCollapse: () => void;
  onExpand?: () => void;
  onClose: () => void;
}

const navItem =
  "relative flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium transition-all";

const activeBar =
  "before:absolute before:top-1.5 before:bottom-1.5 before:-left-1.5 before:w-[3px] before:rounded-full before:bg-accent";

function profileInitials(profile: UserProfile | null): string | null {
  const name = (profile?.display_name || profile?.username || "").trim();
  if (!name) return null;
  const parts = name.split(/\s+/);
  return parts.length === 1
    ? name.slice(0, 2).toUpperCase()
    : (parts[0][0] + parts[1][0]).toUpperCase();
}

export default function Sidebar({
  chats,
  activeId,
  activeView,
  activeSettingsTab,
  activeLabCount,
  liveSessionIds,
  configured,
  profile,
  theme,
  collapsed = false,
  onSelect,
  onNewChat,
  onArchive,
  onRename,
  showArchived,
  onToggleArchived,
  onOpenCommandPalette,
  onOpenShortcuts,
  onOpenSettings,
  onOpenProfile,
  onOpenLabs,
  onOpenSkills,
  onTheme,
  onCollapse,
  onExpand,
  onClose,
}: SidebarProps) {
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingValue, setEditingValue] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);
  const editRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (editingId) {
      editRef.current?.focus();
      editRef.current?.select();
    }
  }, [editingId]);

  async function commitRename(id: string) {
    const trimmed = editingValue.trim();
    setEditingId(null);
    if (!trimmed) return;
    await onRename(id, trimmed);
  }

  useEffect(() => {
    if (activeView === "settings" || collapsed) {
      setSearching(false);
      setQuery("");
    }
  }, [activeView, collapsed]);

  useEffect(() => {
    if (searching) searchRef.current?.focus();
  }, [searching]);

  const initials = profileInitials(profile);
  const profileActive = activeView === "settings" && activeSettingsTab === "profile";
  const settingsActive = activeView === "settings" && activeSettingsTab !== "profile";

  // Sleek desktop mini icon rail when collapsed
  if (collapsed) {
    return (
      <aside
        className="hidden h-full w-[60px] flex-col items-center border-r border-line bg-sidebar py-3 select-none lg:flex"
        aria-label="Collapsed workspace navigation"
      >
        <button
          type="button"
          onClick={onNewChat}
          title="NoeSIS · Mission Control"
          aria-label="Mission Control"
          className="mb-3 flex h-9 w-9 items-center justify-center rounded-xl transition-colors hover:bg-hover"
        >
          <span className="logo-mark h-6 w-7" aria-hidden="true" />
        </button>

        <button
          type="button"
          onClick={onNewChat}
          title="New session (Alt+N)"
          aria-label="New session"
          className="mb-2 flex h-9 w-9 items-center justify-center rounded-xl bg-accent text-on-accent shadow-xs transition-all hover:bg-accent-hover"
        >
          <Icon name="plus" className="h-4 w-4" strokeWidth={2.4} />
        </button>

        <button
          type="button"
          onClick={onOpenCommandPalette}
          title="Command palette (Ctrl/⌘+K)"
          aria-label="Open command palette"
          className="mb-3 flex h-9 w-9 items-center justify-center rounded-xl border border-line bg-app/70 text-muted transition-colors hover:border-line-strong hover:text-ink"
        >
          <Icon name="search" className="h-4 w-4" />
        </button>

        <nav className="flex w-full flex-col items-center gap-1 border-t border-line/70 pt-3">
          <button
            type="button"
            onClick={onOpenSkills}
            title="Skill Map"
            aria-label="Skill Map"
            className={`relative flex h-9 w-9 items-center justify-center rounded-xl transition-colors ${
              activeView === "skills"
                ? `bg-hover text-accent ${activeBar}`
                : "text-muted hover:bg-hover/60 hover:text-ink"
            }`}
          >
            <Icon name="compass" className="h-4 w-4" />
          </button>

          <button
            type="button"
            onClick={onOpenLabs}
            title={activeLabCount > 0 ? `Lab Ops (${activeLabCount} live)` : "Lab Ops"}
            aria-label="Lab Ops"
            className={`relative flex h-9 w-9 items-center justify-center rounded-xl transition-colors ${
              activeView === "labs"
                ? `bg-hover text-accent ${activeBar}`
                : "text-muted hover:bg-hover/60 hover:text-ink"
            }`}
          >
            <Icon name="terminal" className="h-4 w-4" />
            {activeLabCount > 0 && (
              <span className="absolute top-1.5 right-1.5 h-2 w-2 rounded-full bg-success ring-2 ring-sidebar" />
            )}
          </button>

          <button
            type="button"
            onClick={onOpenSettings}
            title={configured ? "Settings" : "Settings · Setup LLM provider"}
            aria-label="Settings"
            className={`relative flex h-9 w-9 items-center justify-center rounded-xl transition-colors ${
              settingsActive
                ? `bg-hover text-accent ${activeBar}`
                : "text-muted hover:bg-hover/60 hover:text-ink"
            }`}
          >
            <Icon name="sliders" className="h-4 w-4" />
            {!configured && (
              <span className="absolute top-1.5 right-1.5 h-2 w-2 rounded-full bg-warn ring-2 ring-sidebar" />
            )}
          </button>
        </nav>

        <div className="mt-auto flex flex-col items-center gap-2 border-t border-line/70 pt-3">
          <button
            type="button"
            onClick={onOpenProfile}
            title={profile?.display_name || "Learner Profile"}
            aria-label="Open profile"
            className={`rounded-full transition-all ${
              profileActive ? "ring-2 ring-accent ring-offset-2 ring-offset-sidebar" : ""
            }`}
          >
            {profile?.has_avatar && profile.avatar_url ? (
              <img
                src={profile.avatar_url}
                alt="Profile avatar"
                className="h-8 w-8 rounded-full border border-line object-cover"
              />
            ) : (
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-gradient-to-br from-accent to-purple font-display text-[11px] font-bold text-on-accent">
                {initials ?? <Icon name="user" className="h-3.5 w-3.5" />}
              </span>
            )}
          </button>

          <button
            type="button"
            onClick={onOpenShortcuts}
            title="Keyboard shortcuts (?)"
            aria-label="Keyboard shortcuts"
            className="flex h-8 w-8 items-center justify-center rounded-lg text-faint transition-colors hover:bg-hover hover:text-ink"
          >
            <Icon name="keyboard" className="h-3.5 w-3.5" />
          </button>

          {onExpand && (
            <button
              type="button"
              onClick={onExpand}
              title="Expand sidebar (Ctrl/⌘+B)"
              aria-label="Expand sidebar"
              className="flex h-8 w-8 items-center justify-center rounded-lg text-muted transition-colors hover:bg-hover hover:text-ink"
            >
              <Icon name="panel-left" className="h-4 w-4" />
            </button>
          )}
        </div>
      </aside>
    );
  }

  const visibleChats = query.trim()
    ? chats.filter(
        (chat) =>
          chat.title.toLowerCase().includes(query.trim().toLowerCase()) ||
          (chat.goal ?? "").toLowerCase().includes(query.trim().toLowerCase()),
      )
    : chats;

  return (
    <aside className="flex h-full w-68 flex-col border-r border-line bg-sidebar select-none">
      <div className="flex items-center gap-2.5 px-4 pt-4 pb-3">
        <button
          type="button"
          onClick={onNewChat}
          className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
          title="Mission Control"
        >
          <span className="logo-mark h-7 w-8" aria-hidden="true" />
          <div className="flex items-center gap-2">
            <span className="font-brand text-[19px] leading-none font-bold tracking-[-0.03em]">
              <span className="text-ink">Noe</span>
              <span className="text-accent">SIS</span>
            </span>
            <span className="rounded border border-line bg-app/90 px-1.5 py-0.5 font-mono text-[9px] font-medium tracking-wider text-faint uppercase">
              local
            </span>
          </div>
        </button>
        <button
          type="button"
          onClick={onCollapse}
          className="hidden rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink lg:block"
          aria-label="Collapse sidebar"
          title="Collapse to icon rail (Ctrl/⌘+B)"
        >
          <Icon name="panel-left" className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md p-1.5 text-muted hover:bg-hover hover:text-ink lg:hidden"
          aria-label="Close sidebar"
        >
          <Icon name="x" className="h-4 w-4" />
        </button>
      </div>

      <div className="space-y-1 px-3">
        <button
          type="button"
          onClick={onNewChat}
          className="ops-card mb-1.5 flex w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-b from-accent to-accent/90 px-3 py-2 text-xs font-semibold text-on-accent shadow-xs transition-all hover:from-accent-hover hover:to-accent active:scale-[0.99]"
        >
          <Icon name="plus" className="h-3.5 w-3.5" strokeWidth={2.4} />
          New session
        </button>

        <button
          type="button"
          onClick={onOpenCommandPalette}
          className="mb-2 flex w-full items-center gap-2 rounded-lg border border-line bg-app/70 px-2.5 py-1.5 text-xs text-faint transition-all hover:border-line-strong hover:bg-card/80 hover:text-ink"
        >
          <Icon name="search" className="h-3.5 w-3.5" />
          <span className="flex-1 text-left">Command palette…</span>
          <kbd className="rounded border border-line bg-card px-1 py-0.5 font-mono text-[9px] text-faint">
            ⌘K
          </kbd>
        </button>

        <nav className="space-y-0.5" aria-label="Workspace navigation">
          <button
            type="button"
            onClick={onOpenSkills}
            className={`${navItem} ${
              activeView === "skills"
                ? `bg-hover text-ink ${activeBar}`
                : "text-muted hover:bg-hover/60 hover:text-ink"
            }`}
          >
            <Icon
              name="compass"
              className={`h-4 w-4 shrink-0 ${activeView === "skills" ? "text-accent" : ""}`}
            />
            <span className="flex-1 text-left">Skill Map</span>
          </button>

          <button
            type="button"
            onClick={onOpenLabs}
            className={`${navItem} ${
              activeView === "labs"
                ? `bg-hover text-ink ${activeBar}`
                : "text-muted hover:bg-hover/60 hover:text-ink"
            }`}
          >
            <Icon
              name="terminal"
              className={`h-4 w-4 shrink-0 ${activeView === "labs" ? "text-accent" : ""}`}
            />
            <span className="flex-1 text-left">Lab Ops</span>
            {activeLabCount > 0 && (
              <span className="flex items-center gap-1 rounded-full border border-success/30 bg-success/15 px-1.5 py-0.5 font-mono text-[10px] font-medium text-success">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-success" />
                {activeLabCount}
              </span>
            )}
          </button>

          <button
            type="button"
            onClick={onOpenSettings}
            className={`${navItem} ${
              settingsActive
                ? `bg-hover text-ink ${activeBar}`
                : "text-muted hover:bg-hover/60 hover:text-ink"
            }`}
          >
            <Icon
              name="sliders"
              className={`h-4 w-4 shrink-0 ${settingsActive ? "text-accent" : ""}`}
            />
            <span className="flex-1 text-left">Settings</span>
            {!configured && (
              <span className="h-2 w-2 rounded-full bg-warn" title="Provider setup required" />
            )}
          </button>
        </nav>
      </div>

      <div className="mt-4 flex min-h-0 flex-1 flex-col border-t border-line/70 pt-3">
        <div className="flex items-center justify-between px-4 pb-1.5">
          <span className="font-mono text-[10px] font-semibold tracking-[0.16em] text-faint uppercase">
            {showArchived ? "All Sessions" : "Sessions"}
          </span>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={onToggleArchived}
              className={`rounded px-1.5 py-0.5 font-mono text-[9px] uppercase transition-colors ${
                showArchived
                  ? "bg-accent-soft text-accent"
                  : "text-faint hover:bg-hover hover:text-ink"
              }`}
              title={showArchived ? "Hide archived sessions" : "Show archived sessions"}
            >
              {showArchived ? "All" : "Archived"}
            </button>
            <button
              type="button"
              onClick={() => {
                if (searching) setQuery("");
                setSearching(!searching);
              }}
              className={`rounded p-1 transition-colors ${
                searching ? "bg-hover text-accent" : "text-faint hover:bg-hover hover:text-ink"
              }`}
              aria-label="Search sessions"
              title="Search sessions"
            >
              <Icon name="search" className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {searching && (
          <div className="px-3 pb-2">
            <div className="relative">
              <Icon
                name="search"
                className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-faint"
              />
              <input
                ref={searchRef}
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Escape") {
                    setQuery("");
                    setSearching(false);
                  }
                }}
                placeholder="Filter sessions…"
                className="w-full rounded-lg border border-line bg-app py-1.5 pr-2 pl-8 text-xs text-ink placeholder:text-faint focus:border-accent focus:outline-none"
              />
            </div>
          </div>
        )}

        <div className="min-h-0 flex-1 space-y-0.5 overflow-y-auto px-3 pb-2">
          {visibleChats.length === 0 ? (
            <p className="px-2.5 py-3 text-xs text-faint">
              {query ? "No sessions match that filter." : "Start a mission to see sessions here."}
            </p>
          ) : (
            visibleChats.map((chat) => {
              const active = activeView === "chat" && chat.id === activeId;
              const isArchived = Boolean(chat.archivedAt);
              const hasLiveLab = Boolean(
                chat.activeLabStatus === "running" ||
                  (chat.sessionId && liveSessionIds.has(chat.sessionId)),
              );
              const isPaused = chat.runtimeStatus === "paused";
              const isRunning = chat.runtimeStatus === "running";
              const isEditing = editingId === chat.id;
              return (
                <div
                  key={chat.id}
                  className={`group relative flex items-center rounded-lg border transition-all ${
                    active
                      ? `border-line-strong/80 bg-hover/95 ${activeBar}`
                      : "border-transparent hover:bg-hover/55"
                  } ${isArchived ? "opacity-60" : ""}`}
                >
                  {isEditing ? (
                    <form
                      className="flex min-w-0 flex-1 items-center gap-1 px-2 py-1.5"
                      onSubmit={(event) => {
                        event.preventDefault();
                        void commitRename(chat.id);
                      }}
                    >
                      <input
                        ref={editRef}
                        value={editingValue}
                        maxLength={2000}
                        aria-label="Rename session"
                        onChange={(event) => setEditingValue(event.target.value)}
                        onBlur={() => void commitRename(chat.id)}
                        onKeyDown={(event) => {
                          if (event.key === "Escape") {
                            event.preventDefault();
                            setEditingId(null);
                          }
                        }}
                        className="min-w-0 flex-1 rounded border border-accent bg-app px-1.5 py-0.5 text-[12px] text-ink focus:outline-none"
                      />
                    </form>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => onSelect(chat.id)}
                        onDoubleClick={() => {
                          if (!chat.sessionId) return;
                          setEditingId(chat.id);
                          setEditingValue(chat.goal ?? chat.title);
                        }}
                        className="flex min-w-0 flex-1 items-center gap-2 px-2.5 py-2 text-left"
                      >
                        <span
                          className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                            hasLiveLab
                              ? "bg-success ring-2 ring-success/25"
                              : isRunning
                                ? "animate-pulse bg-accent"
                                : isPaused
                                  ? "bg-warn"
                                  : "bg-line-strong"
                          }`}
                          title={
                            hasLiveLab
                              ? "Active CTF lab"
                              : isArchived
                                ? "Archived session"
                                : isPaused
                                  ? "Paused session"
                                  : isRunning
                                    ? "Task running"
                                    : "Guided session"
                          }
                        />
                        <span
                          className={`min-w-0 flex-1 truncate text-[13px] ${
                            active ? "font-medium text-ink" : "text-muted group-hover:text-ink"
                          }`}
                        >
                          {chat.title}
                        </span>
                        <span className="shrink-0 font-mono text-[10px] text-faint group-hover:hidden">
                          {isArchived ? "arch" : relativeTime(chat.updatedAt)}
                        </span>
                      </button>
                      {chat.sessionId && (
                        <div className="mr-1 hidden shrink-0 items-center gap-0.5 group-hover:flex">
                          <button
                            type="button"
                            onClick={() => {
                              setEditingId(chat.id);
                              setEditingValue(chat.goal ?? chat.title);
                            }}
                            className="rounded-md p-1 text-faint hover:bg-line hover:text-ink"
                            aria-label={`Rename ${chat.title}`}
                            title="Rename session (or double-click title)"
                          >
                            <Icon name="edit" className="h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            onClick={() => onArchive(chat.id, !isArchived)}
                            className="rounded-md px-1.5 py-1 font-mono text-[9px] text-faint hover:bg-line hover:text-ink"
                            aria-label={isArchived ? `Restore ${chat.title}` : `Archive ${chat.title}`}
                            title={isArchived ? "Restore session" : "Archive session"}
                          >
                            {isArchived ? "Restore" : "Archive"}
                          </button>
                        </div>
                      )}
                    </>
                  )}
                </div>
              );
            })
          )}
        </div>
      </div>

      <div className="space-y-1.5 border-t border-line px-3 pt-2.5 pb-2">
        <button
          type="button"
          onClick={onOpenProfile}
          className={`ops-card flex w-full items-center gap-2.5 rounded-xl border px-2.5 py-2 text-left transition-all ${
            profileActive
              ? "border-accent/45 bg-hover text-ink"
              : "border-transparent bg-app/55 text-muted hover:border-line hover:bg-hover/70 hover:text-ink"
          }`}
          title="Open learner profile"
        >
          {profile?.has_avatar && profile.avatar_url ? (
            <img
              src={profile.avatar_url}
              alt="Profile avatar"
              className="h-7 w-7 shrink-0 rounded-full border border-line object-cover"
            />
          ) : (
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-accent to-purple font-display text-[11px] font-bold text-on-accent">
              {initials ?? <Icon name="user" className="h-3.5 w-3.5" />}
            </span>
          )}
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-semibold text-ink">
              {profile?.display_name || (profile?.username ? `@${profile.username}` : "Profile")}
            </p>
            <p className="truncate font-mono text-[10px] text-faint">
              {profile?.username && profile?.display_name
                ? `@${profile.username}`
                : profile?.ctf_team || "Edit photo & bio"}
            </p>
          </div>
          <Icon name="chevron-right" className="h-3.5 w-3.5 shrink-0 text-faint" />
        </button>

        <div className="flex items-center gap-1">
          <ThemePicker theme={theme} onTheme={onTheme} />
          <button
            type="button"
            onClick={onOpenShortcuts}
            className="ml-auto rounded-md p-1.5 text-faint transition-colors hover:bg-hover hover:text-ink"
            aria-label="Keyboard shortcuts"
            title="Keyboard shortcuts (?)"
          >
            <Icon name="keyboard" className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={onOpenSettings}
            className="flex items-center gap-1.5 rounded-md px-2 py-1 font-mono text-[10px] text-faint transition-colors hover:bg-hover hover:text-ink"
            title={configured ? "LLM provider configured" : "Configure LLM provider"}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${configured ? "bg-success" : "bg-warn"}`} />
            {configured ? "Ready" : "Setup"}
          </button>
        </div>
      </div>
    </aside>
  );
}

function ThemePicker({
  theme,
  onTheme,
}: {
  theme: Theme;
  onTheme: (theme: Theme) => void;
}) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const current = themeOption(theme);

  useEffect(() => {
    if (!open) return;

    function onPointerDown(event: MouseEvent) {
      if (!containerRef.current?.contains(event.target as Node)) setOpen(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }

    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div
      ref={containerRef}
      className="relative min-w-0"
      onBlur={(event) => {
        if (!containerRef.current?.contains(event.relatedTarget as Node)) {
          setOpen(false);
        }
      }}
    >
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={`Theme: ${current.fullLabel}`}
        title={`Theme: ${current.fullLabel}`}
        className="flex max-w-[132px] items-center gap-1.5 rounded-lg px-2 py-1.5 text-[11px] text-muted transition-colors hover:bg-hover hover:text-ink"
      >
        <span className="flex shrink-0 items-center -space-x-1" aria-hidden="true">
          <span
            className="h-2.5 w-2.5 rounded-full ring-1 ring-sidebar"
            style={{ background: current.preview.accent }}
          />
          <span
            className="h-2.5 w-2.5 rounded-full ring-1 ring-sidebar"
            style={{ background: current.preview.purple }}
          />
        </span>
        <span className="truncate">{current.label}</span>
      </button>

      {open && (
        <div
          role="listbox"
          aria-label="Theme"
          className="ops-card animate-scale-in absolute bottom-full left-0 z-50 mb-2 w-60 overflow-hidden rounded-xl border border-line-strong bg-card/95 shadow-card backdrop-blur-xl"
        >
          <div className="max-h-72 overflow-y-auto py-1">
            {THEME_GROUPS.map((group) => (
              <div key={group.label}>
                <p className="px-3 pt-2 pb-1 font-mono text-[10px] font-medium tracking-[0.14em] text-faint uppercase">
                  {group.label}
                </p>
                {group.themes.map((option) => {
                  const active = option.value === theme;
                  return (
                    <button
                      key={option.value}
                      type="button"
                      role="option"
                      aria-selected={active}
                      onClick={() => {
                        onTheme(option.value);
                        setOpen(false);
                      }}
                      className={`flex w-full items-center gap-2.5 px-3 py-1.5 text-left text-xs transition-colors ${
                        active
                          ? "bg-hover text-ink"
                          : "text-muted hover:bg-hover/60 hover:text-ink"
                      }`}
                    >
                      <span
                        className="flex h-4 w-7 shrink-0 items-center gap-0.5 rounded border px-1"
                        style={{
                          background: option.preview.bg,
                          borderColor: option.preview.border,
                        }}
                      >
                        <span
                          className="h-2 w-2 rounded-full"
                          style={{ background: option.preview.accent }}
                        />
                        <span
                          className="h-2 w-2 rounded-full"
                          style={{ background: option.preview.purple }}
                        />
                      </span>
                      <span className="min-w-0 flex-1 truncate">{option.label}</span>
                      {active && (
                        <Icon name="check" className="h-3.5 w-3.5 shrink-0 text-accent" />
                      )}
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
