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
  onSelect: (id: string) => void;
  onNewChat: () => void;
  onArchive: (id: string, archived: boolean) => void;
  showArchived: boolean;
  onToggleArchived: () => void;
  onOpenCommandPalette: () => void;
  onOpenSettings: () => void;
  onOpenProfile: () => void;
  onOpenLabs: () => void;
  onOpenSkills: () => void;
  onTheme: (theme: Theme) => void;
  onCollapse: () => void;
  onClose: () => void;
}

const navItem =
  "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] font-medium transition-colors";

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
  onSelect,
  onNewChat,
  onArchive,
  showArchived,
  onToggleArchived,
  onOpenCommandPalette,
  onOpenSettings,
  onOpenProfile,
  onOpenLabs,
  onOpenSkills,
  onTheme,
  onCollapse,
  onClose,
}: SidebarProps) {
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (activeView === "settings") {
      setSearching(false);
      setQuery("");
    }
  }, [activeView]);

  useEffect(() => {
    if (searching) searchRef.current?.focus();
  }, [searching]);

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
        <span className="logo-mark h-7 w-8" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="font-brand text-[19px] leading-none font-bold tracking-[-0.03em]">
              <span className="text-ink">Noe</span>
              <span className="text-accent">SIS</span>
            </span>
            <span className="rounded border border-line bg-app px-1.5 py-0.5 font-mono text-[9px] font-medium tracking-wider text-faint uppercase">
              local
            </span>
          </div>
        </div>
        <button
          type="button"
          onClick={onCollapse}
          className="hidden rounded-md p-1.5 text-muted transition-colors hover:bg-hover hover:text-ink lg:block"
          aria-label="Collapse sidebar"
          title="Collapse sidebar"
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
          className="mb-1.5 flex w-full items-center justify-center gap-2 rounded-lg bg-accent px-3 py-2 text-xs font-semibold text-on-accent shadow-sm transition-colors hover:bg-accent-hover"
        >
          <Icon name="plus" className="h-3.5 w-3.5" strokeWidth={2.4} />
          New session
        </button>

        <button
          type="button"
          onClick={onOpenCommandPalette}
          className="mb-2 flex w-full items-center gap-2 rounded-lg border border-line bg-app/70 px-2.5 py-1.5 text-xs text-faint transition-colors hover:border-line-strong hover:text-ink"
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
                ? "bg-hover text-ink"
                : "text-muted hover:bg-hover/60 hover:text-ink"
            }`}
          >
            <Icon name="compass" className="h-4 w-4 shrink-0" />
            <span className="flex-1 text-left">Skill Map</span>
          </button>

          <button
            type="button"
            onClick={onOpenLabs}
            className={`${navItem} ${
              activeView === "labs"
                ? "bg-hover text-ink"
                : "text-muted hover:bg-hover/60 hover:text-ink"
            }`}
          >
            <Icon name="terminal" className="h-4 w-4 shrink-0" />
            <span className="flex-1 text-left">Lab Ops</span>
            {activeLabCount > 0 && (
              <span className="flex items-center gap-1 rounded-full bg-success/15 px-1.5 py-0.5 font-mono text-[10px] font-medium text-success">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-success" />
                {activeLabCount}
              </span>
            )}
          </button>

          <button
            type="button"
            onClick={onOpenSettings}
            className={`${navItem} ${
              activeView === "settings" && activeSettingsTab !== "profile"
                ? "bg-hover text-ink"
                : "text-muted hover:bg-hover/60 hover:text-ink"
            }`}
          >
            <Icon name="sliders" className="h-4 w-4 shrink-0" />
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
              return (
                <div
                  key={chat.id}
                  className={`group flex items-center rounded-lg border transition-colors ${
                    active
                      ? "border-line-strong/80 bg-hover"
                      : "border-transparent hover:bg-hover/55"
                  } ${isArchived ? "opacity-60" : ""}`}
                >
                  <button
                    type="button"
                    onClick={() => onSelect(chat.id)}
                    className="flex min-w-0 flex-1 items-center gap-2 px-2.5 py-2 text-left"
                  >
                    <span
                      className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                        hasLiveLab
                          ? "bg-success"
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
                    <button
                      type="button"
                      onClick={() => onArchive(chat.id, !isArchived)}
                      className="mr-1 hidden shrink-0 rounded-md px-1.5 py-1 font-mono text-[9px] text-faint hover:bg-line hover:text-ink group-hover:block"
                      aria-label={isArchived ? `Restore ${chat.title}` : `Archive ${chat.title}`}
                      title={isArchived ? "Restore session" : "Archive session"}
                    >
                      {isArchived ? "Restore" : "Archive"}
                    </button>
                  )}
                </div>
              );
            })
          )}
        </div>
      </div>

      <div className="border-t border-line px-3 pt-2.5 pb-2 space-y-1.5">
        {(() => {
          const name = (profile?.display_name || profile?.username || "").trim();
          const initials = name
            ? name.split(/\s+/).length === 1
              ? name.slice(0, 2).toUpperCase()
              : (name.split(/\s+/)[0][0] + name.split(/\s+/)[1][0]).toUpperCase()
            : null;
          const profileActive = activeView === "settings" && activeSettingsTab === "profile";
          return (
            <button
              type="button"
              onClick={onOpenProfile}
              className={`flex w-full items-center gap-2.5 rounded-xl border px-2.5 py-2 text-left transition-colors ${
                profileActive
                  ? "border-accent/40 bg-hover text-ink"
                  : "border-transparent bg-app/50 text-muted hover:border-line hover:bg-hover/70 hover:text-ink"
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
          );
        })()}
        <div className="flex items-center justify-between gap-2">
          <ThemePicker theme={theme} onTheme={onTheme} />
          <button
            type="button"
            onClick={onOpenSettings}
            className="flex items-center gap-1.5 rounded-md px-2 py-1 font-mono text-[10px] text-faint transition-colors hover:bg-hover hover:text-ink"
            title={configured ? "LLM provider configured" : "Configure LLM provider"}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${configured ? "bg-success" : "bg-warn"}`} />
            {configured ? "Ready" : "Setup LLM"}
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
        className="flex max-w-[148px] items-center gap-1.5 rounded-lg px-2 py-1.5 text-[11px] text-muted transition-colors hover:bg-hover hover:text-ink"
      >
        <Icon name="palette" className="h-3.5 w-3.5 shrink-0 text-accent" />
        <span className="truncate">{current.label}</span>
      </button>

      {open && (
        <div
          role="listbox"
          aria-label="Theme"
          className="absolute bottom-full left-0 z-50 mb-2 w-60 overflow-hidden rounded-xl border border-line bg-card shadow-card"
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
                        className="flex h-4 w-6 shrink-0 items-start rounded border"
                        style={{
                          background: option.preview.bg,
                          borderColor: option.preview.border,
                        }}
                      >
                        <span
                          className="mt-1 ml-1 block h-2 w-2 rounded-full"
                          style={{ background: option.preview.accent }}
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
