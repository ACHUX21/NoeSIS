export type Theme =
  | "dark"
  | "light"
  | "storm"
  | "moon"
  | "catppuccin-mocha"
  | "catppuccin-macchiato"
  | "catppuccin-frappe"
  | "catppuccin-latte"
  | "rose-pine"
  | "rose-pine-moon"
  | "rose-pine-dawn";

export type HistoryMessage = Record<string, unknown>;

export interface ProviderMeta {
  id: string;
  name: string;
  description: string;
  default_base_url: string | null;
  docs_url: string | null;
  requires_api_key: boolean;
}

export interface ModelInfo {
  id: string;
  name: string;
  family: string | null;
  parameter_size: string | null;
  quantization: string | null;
  size_bytes: number | null;
  modified_at: string | null;
  inputs: string[];
  supports_tools: boolean;
  supports_thinking: boolean;
  context_length: number | null;
  reasoning_efforts: string[];
  chat: boolean;
}

export interface ProviderSettingsPublic {
  base_url: string | null;
  has_api_key: boolean;
}

export interface ModelConfig {
  reasoning_effort: string | null;
}

export interface AppSettings {
  provider: string;
  default_model: string | null;
  providers: Record<string, ProviderSettingsPublic>;
  models: Record<string, ModelConfig>;
  tools: Record<string, boolean>;
  agent_models?: Record<string, string>;
}

export interface ToolSpec {
  name: string;
  label: string;
  description: string;
  delegation: boolean;
}

export interface UserProfile {
  display_name: string;
  username: string;
  email: string;
  github: string;
  linkedin: string;
  website: string;
  location: string;
  ctf_team: string;
  bio: string;
  has_avatar?: boolean;
  avatar_url?: string | null;
}

export interface AgentSpec {
  id: string;
  name: string;
  role: string;
  description: string;
  tools: ToolSpec[];
}

export interface SettingsResponse {
  settings: AppSettings;
  providers: ProviderMeta[];
  agents: AgentSpec[];
}

export interface SettingsUpdate {
  provider?: string;
  default_model?: string | null;
  api_key?: string;
  base_url?: string;
  models?: Record<string, ModelConfig>;
  tools?: Record<string, boolean>;
  agent_models?: Record<string, string | null>;
}

export interface ModelsResponse {
  provider: string;
  updated_at: string | null;
  cached: boolean;
  stale: boolean;
  error: string | null;
  models: ModelInfo[];
}

export interface ProviderTestResult {
  ok: boolean;
  error: string | null;
  model_count: number;
  models?: ModelInfo[];
}

export interface Usage {
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  requests: number;
  total_tokens: number;
  cache_rate: number;
}

export interface BalanceBar {
  id: string;
  label: string;
  remaining_percent: number;
  resets_at: string | null;
}

export interface ProviderBalance {
  available: boolean;
  provider: string;
  plan?: string | null;
  bars: BalanceBar[];
  purchased_balance_usd?: number | null;
  error: string | null;
  fetched_at: string | null;
}

export interface ModelMeta {
  model: string;
  provider: string;
  context_length: number | null;
  reasoning_effort: string | null;
}

export interface ToolCall {
  id: string;
  name: string;
  args: Record<string, unknown> | null;
  output?: string;
  status: "running" | "done";
  /** Specialist session this call belongs to. */
  sessionId?: string;
  sessionTitle?: string;
  /** True when Main started a new session; false for a follow-up. */
  newSession?: boolean;
}

export interface AgentSession {
  id: string;
  agent: string;
  title: string;
  history: HistoryMessage[];
}

export interface LearningSession {
  id: string;
  goal: string;
  mode: "guided";
  phase: string;
  runtime_status: string;
  created_at: string;
  updated_at: string;
  archived_at?: string | null;
  message_count?: number;
  active_lab_status?: string | null;
  active_lab_title?: string | null;
}

export interface SourceRequirement {
  mode: "required" | "not_required" | "unknown";
  verified: boolean;
  basis: string;
  label: string;
  reason: string;
}

export interface BuiltinDrill {
  id: string;
  title: string;
  skill_id: string;
  difficulty: "beginner" | "intermediate" | "advanced" | string;
  estimated_minutes: number;
  summary: string;
  learning_objectives: string[];
  default_probe_path: string;
  source_required?: boolean;
  source_requirement?: SourceRequirement;
  source_files: string[];
}

export interface LabProbeRequest {
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE" | "OPTIONS" | "HEAD";
  path: string;
  headers: Record<string, string>;
  body?: string | null;
}

export interface LabProbeResponse {
  url: string;
  method: string;
  status_code: number;
  reason: string;
  elapsed_ms: number;
  request_raw: string;
  response_headers: { name: string; value: string }[];
  response_body: string;
  truncated: boolean;
}

export interface SourcePreviewResponse {
  path: string;
  language: string;
  content: string;
  line_count: number;
  truncated: boolean;
}

export interface Competency {
  id: string;
  name: string;
  parent: string | null;
  prerequisites: string[];
  criteria: string[];
}

export interface SkillCatalog {
  version: string;
  status: string;
  description: string;
  content_hash: string;
  skills: Competency[];
}

export interface LearningArtifact {
  id: string;
  title: string;
  kind: string;
  digest: string;
  size: number;
  share_with_agents: boolean;
  validation_status: "unvalidated";
}

export interface FormativeRubric {
  revision_hash: string;
  version: string;
  ontology_version: string;
  review: { method: string; limitations: string; reviewed_at: string; status: string };
  skills: Competency[];
  criteria: {
    id: string; dimension: string; description: string;
    demonstrated: string; partial: string; not_demonstrated: string;
  }[];
}

export interface ChallengeAssessment {
  verdict: "strong" | "worth_a_look" | "unclear";
  educational_value: string;
  reasons: string[];
  topic_match: boolean;
  recent: boolean;
  writeup_reviewed: boolean;
  writeup: {
    url: string; title: string; event: string; tags: string[];
    word_count: number; code_sections: number;
  } | null;
  caution: string;
}

export interface ArchiveCandidate {
  id: string;
  title: string;
  description: string;
  path: string;
  revision: string;
  source_url: string;
  snapshot_hash: string;
  source_identity_hash: string;
  skill_id: string;
  topic: string;
  year: number | null;
  topic_match_verified: false;
  source_files: string[];
  source_requirement?: SourceRequirement;
  assessment?: ChallengeAssessment;
  hosting_adapter?: LabTopology;
}

export interface LabTopology {
  id: string;
  name: string;
  components: { name: string; role: string; public: boolean }[];
  adaptations: string[];
  difficulty: "not_calibrated";
}

export interface LiveCtfBuild {
  stage: string;
  message: string;
  error: string | null;
  profile: string | null;
  started_at: string;
  updated_at: string;
  finished_at: string | null;
}

export interface LiveCtf {
  id: string;
  attempt_id: string;
  status: "active" | "solved" | "stopped";
  lab_status: "needs_setup" | "starting" | "running" | "stopped" | "failed";
  lab_url: string | null;
  expires_at: string | null;
  created_at: string;
  completed_at: string | null;
  auto_prepare: boolean;
  build: LiveCtfBuild | null;
  topology?: LabTopology | null;
  runtime_mode: "rootless" | "rootful_hardened" | "unavailable" | "builtin_loopback";
  challenge: ArchiveCandidate;
  points: number;
  hint_cost: 5;
  hints_used: number;
  setup_required: string | null;
  flag_check_ready: boolean;
  source_files: string[];
  source_requirement?: SourceRequirement;
}

export interface LiveCtfState {
  recommendations: ArchiveCandidate[];
  ctfs: LiveCtf[];
}

export interface LabLibrary {
  ctfs: (LiveCtf & { session_id: string; session_goal: string })[];
  total: number;
  next_cursor: number | null;
  summary: { active: number; solved: number; stopped: number; managed_labs: number };
  runtime: { mode: LiveCtf["runtime_mode"]; socket_available: boolean; rootful_allowed: boolean };
}

export interface EvidenceGap {
  code: string;
  label: string;
  detail: string;
}

export interface SkillEvidenceActivity {
  guided_attempts: number;
  active_attempts: number;
  closed_attempts: number;
  assisted_ctf_runs: number;
  assisted_solves: number;
  assistance_records: number;
  artifacts: number;
  exposures: number;
  formative_rubrics: number;
  formative_proposals: number;
  formative_reviews: number;
  reviewed_feedback_items: number;
  latest_activity_at: string | null;
  latest_session_id: string | null;
}

export interface SkillEvidence {
  id: string;
  name: string;
  parent: string | null;
  prerequisites: string[];
  criteria: string[];
  assessment_status: "unassessed";
  proficiency: null;
  mastery: "unassessed";
  correctness_verified: false;
  independent_evidence: false;
  evidence_class: string;
  evidence_label: string;
  activity: SkillEvidenceActivity;
  prerequisite_evidence: { id: string; name: string; has_guided_attempt: boolean }[];
  evidence_gaps: EvidenceGap[];
  next_step: {
    label: string; action: string; detail: string; query: string;
    skill_id: string; session_id: string | null;
  };
}

export interface SkillOverview {
  generated_at: string;
  ontology: { version: string; status: string; description: string; content_hash: string };
  policy: {
    proficiency_policy: string; score_kind: string; proficiency: null;
    mastery: "unassessed"; correctness_verified: false;
    independent_assessment: "unavailable"; unknown_means: string; weights: string;
  };
  summary: {
    observable_skills: number; skills_with_guided_activity: number;
    skills_with_feedback_reviews: number; skills_without_recorded_evidence: number;
    distinct_guided_attempts: number; assisted_ctf_solves: number;
    independent_assessments: number; attempts_from_other_ontology_versions: number;
    latest_activity_at: string | null; proficiency: null;
  };
  system_gaps: EvidenceGap[];
  rubric_criteria: { id: string; dimension: string; description: string }[];
  recommended_next: {
    skill_id: string; name: string; reason: string; query: string;
    action: string; session_id: string | null;
  }[];
  skills: SkillEvidence[];
}

export interface FormativeRating {
  criterion_id: string;
  judgment: "demonstrated" | "partial" | "not_demonstrated" | "insufficient_evidence";
  rationale: string;
  evidence_refs: string[];
  uncertainty: "low" | "medium" | "high";
}

export interface FormativeCalculation {
  policy_version: string;
  rubric_hash: string;
  input_hash: string;
  blocked_reason: string | null;
  composite: null;
  skills: {
    skill_id: string;
    assessed_weight_percent: number;
    reviewed_criterion_count: number;
    dimensions: { id: string; value: number | null; weight: number; known_criteria: number; required_criteria: number }[];
    criteria: { criterion_id: string; value: number | null; review_ref: string | null; proposal_ref: string | null }[];
  }[];
}

export interface FormativeFeedback {
  attempt_ref: string;
  status: "attached" | "not_attached";
  rubric: FormativeRubric | null;
  available_rubric: FormativeRubric | null;
  proposals: {
    id: string;
    created_at: string;
    evaluator: { role: string; model: string | null };
    submission: { rubric_hash: string; skill_id: string; ratings: FormativeRating[] };
    evidence_manifest: { ref: string; sha256: string; kind: string }[];
  }[];
  reviews: {
    id: string;
    created_at: string;
    reviewer: "learner_self_review";
    submission: {
      proposal_id: string; decision: "accept_guided_feedback" | "reject";
      rationale: string; supersedes: string | null;
    };
    calculation_at_review: FormativeCalculation;
  }[];
  calculation: FormativeCalculation | null;
}

export interface ChallengeAttempt {
  id: string;
  title: string;
  challenge_key: string;
  challenge_version: string | null;
  family_key: string | null;
  objective: string;
  skill_ids: string[];
  ontology_version: string;
  status: "active" | "closed";
  prior_exposure_snapshot: { status: string; refs: string[] };
  outcome: string | null;
  reflection: string | null;
  assistance_count: number;
  independent_evidence: false;
  proficiency: null;
  challenge_identity_provenance?: "learner_declared" | "reviewed_catalog";
  catalog_entry?: CatalogEntrySnapshot | null;
  catalog_exposure?: CatalogExposure | null;
  artifacts: LearningArtifact[];
  exposures: { id: string; kind: string; provenance: string; notes: string }[];
  assistance: {
    id: string; channel: string; assistance_level: null; initial_excerpt: string; content_status: string;
  }[];
}

export interface CatalogEntrySnapshot {
  id: string;
  version: string;
  revision_hash: string;
  title: string;
  description: string;
  family_id: string;
  family_rationale: string;
  difficulty: "introductory" | "intermediate" | "advanced";
  upstream_difficulty: number;
  skill_ids: string[];
  prerequisites: string[];
  learning_objectives: string[];
  ontology_version: string;
  review: {
    status: "reviewed" | "needs_review" | "withdrawn";
    scope: string; method: string; reviewed_at: string; notes: string;
  };
  source: {
    name: string; repository: string; revision: string; release_label: string;
    license_spdx: string; license_status: string; attribution: string;
    reviewed_at: string; access_note: string; spoiler_warning: string;
    metadata_path: string; metadata_sha256: string; license_sha256: string;
  };
}

export interface CatalogExposure {
  status: "unknown" | "known_exposure";
  attempt_count: number;
  unseen_verified: false;
  warnings: { code: string; count: number; message: string }[];
}

export interface LearningRecords {
  attempts: ChallengeAttempt[];
  active_attempt_id: string | null;
  ontology_version: string;
}

export interface SessionAuditEvent {
  sequence: number;
  event_id: string;
  schema_version?: number;
  event_type: string;
  actor: string;
  learner_id?: string;
  session_id: string;
  task_id: string | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface ArtifactIntegrityReport {
  checked: number;
  invalid_artifact_refs: string[];
  unreferenced_files: number;
  deleted: number;
  proficiency_changed: boolean;
}

export interface SessionDetail extends LearningSession {
  messages: {
    id: string;
    task_id: string;
    role: "learner" | "assistant";
    content: string;
    created_at: string;
  }[];
  tasks: { id: string; status: string; error_code: string | null }[];
  task_challenges?: Record<string, ArchiveCandidate[]>;
}

export type ChatEvent =
  | { event: "delta"; data: string }
  | { event: "meta"; data: ModelMeta }
  | { event: "agents"; data: { agents: string[] } }
  | { event: "challenges"; data: { challenges: ArchiveCandidate[] } }
  | {
      event: "tool_call";
      data: {
        id: string;
        name: string;
        args: Record<string, unknown> | null;
        session_id?: string;
        session_title?: string;
        new_session?: boolean;
      };
    }
  | { event: "tool_result"; data: { id: string; name: string; output: string } }
  | { event: "usage"; data: Usage }
  | {
      event: "task";
      data: { session_id: string; task_id: string; message_ref: string; status: string };
    }
  | {
      event: "done";
      data: {
        session_id: string;
        task_id: string;
        replayed: boolean;
      };
    }
  | { event: "error"; data: { code?: string; message: string } };

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  error?: boolean;
  streaming?: boolean;
  /** Specialists the Main agent delegated to for this reply. */
  agents?: string[];
  /** Tool calls made by Main while working on this reply. */
  toolCalls?: ToolCall[];
  /** Interactive archive challenge cards discovered during this turn. */
  challenges?: ArchiveCandidate[];
  taskId?: string;
}

export interface Chat {
  id: string;
  title: string;
  sessionId?: string;
  goal?: string;
  runtimeStatus?: string;
  archivedAt?: string | null;
  messageCount?: number;
  activeLabStatus?: string | null;
  activeLabTitle?: string | null;
  hydrated?: boolean;
  createdAt: number;
  updatedAt: number;
  messages: ChatMessage[];
  history: HistoryMessage[] | null;
  /** Main ↔ specialist sessions in this task. */
  agentSessions?: AgentSession[];
  /** Legacy per-agent threads, migrated to sessions on load. */
  agentHistories?: Record<string, HistoryMessage[]>;
  usage: Usage;
  lastContext: {
    inputTokens: number;
    contextLength: number | null;
    model: string | null;
  } | null;
}
