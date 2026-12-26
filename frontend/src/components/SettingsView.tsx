import { useEffect, useState } from "react";
import type {
  AgentSpec,
  AppSettings,
  ModelsResponse,
  ProviderMeta,
  SettingsResponse,
  SettingsUpdate,
  Theme,
  UserProfile,
} from "../types";
import {
  deleteProfileAvatar,
  fetchModels,
  fetchProfile,
  fetchSettings,
  saveProfile,
  saveSettings,
  testProvider,
  uploadProfileAvatar,
} from "../lib/api";
import { errorMessage, isLocalBaseUrl } from "../lib/format";
import { Icon, type IconName } from "./icons";
import { useToast } from "./ToastHost";
import AboutSettings from "./settings/AboutSettings";
import AgentsSettings from "./settings/AgentsSettings";
import AppearanceSettings from "./settings/AppearanceSettings";
import ProfileSettings from "./settings/ProfileSettings";
import ProviderSettings from "./settings/ProviderSettings";
import { cardClass, type SettingsTab, type TestState } from "./settings/shared";

const tabs: { id: SettingsTab; label: string; icon: IconName }[] = [
  { id: "provider", label: "LLM Provider", icon: "server" },
  { id: "agents", label: "Agents & Tools", icon: "users" },
  { id: "profile", label: "Profile", icon: "user" },
  { id: "appearance", label: "Appearance", icon: "palette" },
  { id: "about", label: "About", icon: "info" },
];

interface SettingsViewProps {
  initialTab?: SettingsTab;
  onTabChange?: (tab: SettingsTab) => void;
  onProfileUpdated?: (profile: UserProfile) => void;
  onClose: () => void;
  onSaved: (response: SettingsResponse) => void;
  theme: Theme;
  onTheme: (theme: Theme) => void;
  sidebarCollapsed: boolean;
  onToggleSidebar: () => void;
}

export default function SettingsView({
  initialTab = "provider",
  onTabChange,
  onProfileUpdated,
  onClose,
  onSaved,
  theme,
  onTheme,
  sidebarCollapsed,
  onToggleSidebar,
}: SettingsViewProps) {
  const { toast } = useToast();
  const [tab, setTab] = useState<SettingsTab>(initialTab);
  const [confirmDiscardProfile, setConfirmDiscardProfile] = useState(false);
  const [avatarBusy, setAvatarBusy] = useState(false);
  const [avatarError, setAvatarError] = useState<string | null>(null);

  useEffect(() => {
    setTab(initialTab);
  }, [initialTab]);

  function selectTab(next: SettingsTab) {
    setTab(next);
    onTabChange?.(next);
  }
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [config, setConfig] = useState<AppSettings | null>(null);
  const [providers, setProviders] = useState<ProviderMeta[]>([]);
  const [agents, setAgents] = useState<AgentSpec[]>([]);
  const [catalog, setCatalog] = useState<ModelsResponse | null>(null);
  const [catalogBusy, setCatalogBusy] = useState(false);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [apiKey, setApiKey] = useState("");
  const [keyTouched, setKeyTouched] = useState(false);
  const [baseUrl, setBaseUrl] = useState("");
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [test, setTest] = useState<TestState>({ state: "idle" });
  const [profileDraft, setProfileDraft] = useState<UserProfile | null>(null);
  const [savedProfile, setSavedProfile] = useState<UserProfile | null>(null);
  const [profileDirty, setProfileDirty] = useState(false);
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileSaved, setProfileSaved] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const response = await fetchSettings();
        if (cancelled) return;
        setConfig(response.settings);
        setProviders(response.providers);
        setAgents(response.agents);
        setBaseUrl(response.settings.providers[response.settings.provider]?.base_url ?? "");
        setLoading(false);
        const providerMeta = response.providers.find((p) => p.id === response.settings.provider);
        const providerSettings = response.settings.providers[response.settings.provider];
        if (
          providerSettings?.has_api_key ||
          isLocalBaseUrl(providerSettings?.base_url) ||
          providerMeta?.requires_api_key === false
        ) {
          void fetchModels(response.settings.provider, false)
            .then((cached) => {
              if (!cancelled) setCatalog(cached);
            })
            .catch(() => {})
            .finally(() => {
              if (!cancelled) void loadModels(response.settings.provider, true);
            });
        }
        try {
          const loadedProfile = await fetchProfile();
          if (!cancelled) {
            setProfileDraft(loadedProfile);
            setSavedProfile(loadedProfile);
          }
        } catch (error) {
          if (!cancelled) setProfileError(errorMessage(error));
        }
      } catch (error) {
        if (cancelled) return;
        setLoadError(errorMessage(error));
        setLoading(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function loadModels(providerId: string, force: boolean) {
    setCatalogBusy(true);
    setCatalogError(null);
    try {
      const response = await fetchModels(providerId, force);
      setCatalog(response);
      if (response.error) setCatalogError(response.error);
    } catch (error) {
      setCatalogError(errorMessage(error));
    } finally {
      setCatalogBusy(false);
    }
  }

  function touch() {
    setDirty(true);
    setSaved(false);
    setSaveError(null);
  }

  function update(patch: Partial<AppSettings>) {
    if (patch.provider && config && patch.provider !== config.provider) {
      const nextProvider = patch.provider;
      const nextBaseUrl = config.providers[nextProvider]?.base_url ?? "";
      setBaseUrl(nextBaseUrl);
      setApiKey("");
      setKeyTouched(false);
      setCatalog(null);
      setCatalogError(null);
      setTest({ state: "idle" });
      setConfig((current) =>
        current ? { ...current, ...patch, default_model: null } : current,
      );
      touch();
      const nextMeta = providers.find((p) => p.id === nextProvider);
      const nextSettings = config.providers[nextProvider];
      if (
        nextSettings?.has_api_key ||
        isLocalBaseUrl(nextBaseUrl || nextMeta?.default_base_url) ||
        nextMeta?.requires_api_key === false
      ) {
        void loadModels(nextProvider, true);
      }
      return;
    }
    setConfig((current) => (current ? { ...current, ...patch } : current));
    touch();
  }

  function setAgentModel(agentId: string, modelId: string) {
    setConfig((current) => {
      if (!current) return current;
      const next = { ...(current.agent_models ?? {}) };
      if (modelId) next[agentId] = modelId;
      else delete next[agentId];
      return { ...current, agent_models: next };
    });
    touch();
  }

  function setEffort(modelId: string, effort: string) {
    setConfig((current) => {
      if (!current) return current;
      const models = { ...current.models };
      if (effort) models[modelId] = { reasoning_effort: effort };
      else delete models[modelId];
      return { ...current, models };
    });
    touch();
  }

  function setTool(name: string, enabled: boolean) {
    setConfig((current) =>
      current ? { ...current, tools: { ...current.tools, [name]: enabled } } : current,
    );
    touch();
  }

  function updateProfile(patch: Partial<UserProfile>) {
    setProfileDraft((current) => (current ? { ...current, ...patch } : current));
    setProfileDirty(true);
    setProfileSaved(false);
    setProfileError(null);
  }

  async function saveProfileForm() {
    if (!profileDraft) return;
    setProfileSaving(true);
    setProfileError(null);
    try {
      const result = await saveProfile(profileDraft);
      setProfileDraft(result);
      setSavedProfile(result);
      setProfileDirty(false);
      setProfileSaved(true);
      onProfileUpdated?.(result);
      toast({ title: "Profile saved", tone: "success", durationMs: 2200 });
    } catch (error) {
      setProfileError(errorMessage(error));
    } finally {
      setProfileSaving(false);
    }
  }

  async function handleUploadAvatar(blob: Blob) {
    setAvatarBusy(true);
    setAvatarError(null);
    try {
      const updated = await uploadProfileAvatar(blob);
      setProfileDraft((current) =>
        current
          ? { ...current, has_avatar: updated.has_avatar, avatar_url: updated.avatar_url }
          : updated,
      );
      setSavedProfile((current) =>
        current
          ? { ...current, has_avatar: updated.has_avatar, avatar_url: updated.avatar_url }
          : updated,
      );
      onProfileUpdated?.(updated);
      toast({ title: "Avatar updated", tone: "success", durationMs: 2200 });
    } catch (error) {
      setAvatarError(errorMessage(error));
    } finally {
      setAvatarBusy(false);
    }
  }

  async function handleDeleteAvatar() {
    setAvatarBusy(true);
    setAvatarError(null);
    try {
      const updated = await deleteProfileAvatar();
      setProfileDraft((current) =>
        current
          ? { ...current, has_avatar: false, avatar_url: null }
          : updated,
      );
      setSavedProfile((current) =>
        current
          ? { ...current, has_avatar: false, avatar_url: null }
          : updated,
      );
      onProfileUpdated?.(updated);
      toast({ title: "Avatar updated", tone: "success", durationMs: 2200 });
    } catch (error) {
      setAvatarError(errorMessage(error));
    } finally {
      setAvatarBusy(false);
    }
  }

  function discardProfile() {
    if (!savedProfile) return;
    setProfileDraft(savedProfile);
    setProfileDirty(false);
    setProfileSaved(false);
    setProfileError(null);
  }

  function closeSettings() {
    if (profileDirty && !confirmDiscardProfile) {
      setConfirmDiscardProfile(true);
      return;
    }
    setConfirmDiscardProfile(false);
    onClose();
  }

  useEffect(() => {
    if (tab !== "profile") return;
    function onKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        if (profileDirty && !profileSaving) void saveProfileForm();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [tab, profileDirty, profileSaving, profileDraft]);

  async function save() {
    if (!config) return;
    setSaving(true);
    setSaveError(null);
    const payload: SettingsUpdate = {
      provider: config.provider,
      default_model: config.default_model,
      models: config.models,
      tools: config.tools,
      agent_models: config.agent_models ?? {},
      base_url: baseUrl.trim(),
    };
    if (keyTouched) payload.api_key = apiKey;
    try {
      const response = await saveSettings(payload);
      setConfig(response.settings);
      setProviders(response.providers);
      setAgents(response.agents);
      setBaseUrl(response.settings.providers[response.settings.provider]?.base_url ?? "");
      setApiKey("");
      setKeyTouched(false);
      setDirty(false);
      setSaved(true);
      setTest({ state: "idle" });
      onSaved(response);
      const savedMeta = response.providers.find((p) => p.id === response.settings.provider);
      const savedProvider = response.settings.providers[response.settings.provider];
      if (
        savedProvider?.has_api_key ||
        isLocalBaseUrl(savedProvider?.base_url) ||
        savedMeta?.requires_api_key === false
      ) {
        void loadModels(response.settings.provider, true);
      }
    } catch (error) {
      setSaveError(errorMessage(error));
    } finally {
      setSaving(false);
    }
  }

  async function runTest() {
    if (!config) return;
    setTest({ state: "busy" });
    try {
      const result = await testProvider(config.provider, {
        ...(keyTouched ? { api_key: apiKey } : {}),
        base_url: baseUrl.trim(),
      });
      if (result.ok && result.models) {
        setCatalog({
          provider: config.provider,
          updated_at: new Date().toISOString(),
          cached: false,
          stale: false,
          error: null,
          models: result.models,
        });
        setCatalogError(null);
      }
      setTest(
        result.ok
          ? {
              state: "ok",
              message: `Connected — ${result.model_count} model${
                result.model_count === 1 ? "" : "s"
              } available.`,
            }
          : { state: "fail", message: result.error ?? "Connection failed." },
      );
      toast(
        result.ok
          ? {
              title: "Provider connected",
              detail: `${result.model_count} model${result.model_count === 1 ? "" : "s"} available.`,
              tone: "success",
            }
          : {
              title: "Connection failed",
              detail: result.error ?? "Check your URL or API key.",
              tone: "danger",
            },
      );
    } catch (error) {
      setTest({ state: "fail", message: errorMessage(error) });
    }
  }

  const provider = providers.find((item) => item.id === config?.provider) ?? null;
  const providerConfig = config?.providers[config.provider];
  const hasKey = providerConfig?.has_api_key ?? false;
  const canFetchModels =
    hasKey ||
    isLocalBaseUrl(baseUrl || providerConfig?.base_url || provider?.default_base_url) ||
    provider?.requires_api_key === false;
  const mainTools = agents.find((agent) => agent.id === "main")?.tools ?? [];
  const activeDelegations = mainTools.filter(
    (tool) => tool.delegation && config?.tools[tool.name] !== false,
  );
  const lockedTool = activeDelegations.length === 1 ? activeDelegations[0].name : null;

  return (
    <div className="flex h-full flex-col">
      <header className="ops-header flex h-13 shrink-0 items-center gap-2 border-b border-line px-4 lg:px-6">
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
        <button
          type="button"
          onClick={closeSettings}
          className="flex items-center gap-1 rounded-md px-1.5 py-1 text-xs text-muted transition-colors hover:text-ink"
        >
          <Icon name="chevron-left" className="h-3.5 w-3.5" />
          Back
        </button>
        <span className="text-line-strong">/</span>
        <h1 className="font-display text-sm font-bold text-ink">Settings</h1>
        <div className="ml-auto flex items-center gap-3">
          {saveError && (
            <span className="hidden font-mono text-[10px] text-danger sm:block">{saveError}</span>
          )}
          {!saveError && dirty && (
            <span className="hidden font-mono text-[10px] text-warn sm:block">Unsaved changes</span>
          )}
          {!saveError && !dirty && saved && (
            <span className="hidden font-mono text-[10px] text-success sm:block">Saved</span>
          )}
          <button
            type="button"
            onClick={save}
            disabled={!dirty || saving || !config}
            className="rounded-lg bg-accent px-3.5 py-1.5 text-xs font-semibold text-on-accent transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40"
          >
            {saving ? "Saving…" : "Save changes"}
          </button>
        </div>
      </header>

      {confirmDiscardProfile && (
        <div
          role="alert"
          className="animate-fade-up flex flex-wrap items-center justify-between gap-2 border-b border-warn/30 bg-warn/10 px-4 py-2 text-xs text-warn lg:px-6"
        >
          <span>You have unsaved profile changes. Leave without saving?</span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setConfirmDiscardProfile(false);
                onClose();
              }}
              className="rounded-lg border border-warn/40 bg-warn/15 px-2.5 py-1 text-[11px] font-semibold text-warn hover:bg-warn/25"
            >
              Discard &amp; leave
            </button>
            <button
              type="button"
              onClick={() => setConfirmDiscardProfile(false)}
              className="rounded-lg border border-line bg-card px-2.5 py-1 text-[11px] font-medium text-ink hover:bg-hover"
            >
              Keep editing
            </button>
          </div>
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 py-6 md:flex-row md:px-6">
          <nav className="flex flex-wrap gap-1 md:w-48 md:shrink-0 md:flex-col">
            {tabs.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => selectTab(item.id)}
                className={`flex items-center gap-2 rounded-lg px-3 py-2 text-left text-xs font-medium transition-colors ${
                  tab === item.id
                    ? "bg-hover text-ink"
                    : "text-muted hover:bg-hover/60 hover:text-ink"
                }`}
              >
                <Icon
                  name={item.icon}
                  className={`h-3.5 w-3.5 shrink-0 ${tab === item.id ? "text-accent" : ""}`}
                />
                {item.label}
              </button>
            ))}
          </nav>

          <div className="min-w-0 flex-1">
            {loading ? (
              <div className="space-y-4" role="status" aria-label="Loading settings">
                <div className="ops-shimmer h-36 rounded-2xl" />
                <div className="ops-shimmer h-44 rounded-2xl" />
              </div>
            ) : loadError ? (
              <div className={`${cardClass} text-xs text-danger`}>{loadError}</div>
            ) : config ? (
              tab === "provider" ? (
                <ProviderSettings
                  config={config}
                  providers={providers}
                  provider={provider}
                  catalog={catalog}
                  catalogBusy={catalogBusy}
                  catalogError={catalogError}
                  apiKey={apiKey}
                  keyTouched={keyTouched}
                  hasKey={hasKey}
                  baseUrl={baseUrl}
                  dirty={dirty}
                  canFetchModels={canFetchModels}
                  test={test}
                  onUpdate={update}
                  onEditKey={(value) => {
                    setApiKey(value);
                    setKeyTouched(true);
                    touch();
                  }}
                  onClearKey={() => {
                    setApiKey("");
                    setKeyTouched(true);
                    touch();
                  }}
                  onUndoKey={() => {
                    setApiKey("");
                    setKeyTouched(false);
                    touch();
                  }}
                  onEditBaseUrl={(value) => {
                    setBaseUrl(value);
                    touch();
                  }}
                  onSetEffort={setEffort}
                  onRunTest={runTest}
                  onRefreshModels={() => config && loadModels(config.provider, true)}
                />
              ) : tab === "agents" ? (
                <AgentsSettings
                  agents={agents}
                  enabled={config.tools}
                  lockedTool={lockedTool}
                  onToggle={setTool}
                  models={catalog?.models ?? []}
                  defaultModel={config.default_model}
                  agentModels={config.agent_models ?? {}}
                  onSetAgentModel={setAgentModel}
                />
              ) : tab === "profile" ? (
                <ProfileSettings
                  profileDraft={profileDraft}
                  profileDirty={profileDirty}
                  profileSaving={profileSaving}
                  profileSaved={profileSaved}
                  profileError={profileError}
                  avatarBusy={avatarBusy}
                  avatarError={avatarError}
                  onUpdate={updateProfile}
                  onSave={() => {
                    void saveProfileForm();
                  }}
                  onDiscard={discardProfile}
                  onUploadAvatar={handleUploadAvatar}
                  onDeleteAvatar={handleDeleteAvatar}
                  onManageTools={() => selectTab("agents")}
                />
              ) : tab === "appearance" ? (
                <AppearanceSettings theme={theme} onTheme={onTheme} />
              ) : (
                <AboutSettings />
              )
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}
