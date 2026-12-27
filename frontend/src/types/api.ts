export type Role = 'viewer' | 'analyst' | 'admin';

export interface User {
  id: string;
  username: string;
  role: Role;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface ReadyStorageStatus {
  checkpoints_dir_ok: boolean;
  experiments_dir_ok: boolean;
}

export interface ReadyGateState {
  criteria: Record<string, number>;
  active_model_id: string | null;
  active_model_eligible: boolean;
  active_checkpoint_on_disk: boolean | null;
  validated_candidates: number;
  rejected_candidates: number;
}

export interface ReadyStatus {
  ready: boolean;
  database: string;
  mode_label: string;
  model_status: string;
  ai_status: AIStatus;
  app_env: string;
  storage?: ReadyStorageStatus;
  gate_state?: ReadyGateState;
  data_warnings?: string[];
}

export interface AIStatus {
  ai_enabled: boolean;
  provider: string;
  mode_label: 'Live' | 'Mock' | 'Offline';
  model: string;
  base_url_configured: boolean;
  api_key_configured: boolean;
  daily_request_limit: number;
  requests_used_today: number;
  requests_remaining_today: number;
  timeout_seconds: number;
  max_output_tokens: number;
}

export interface ConfigVersion {
  id: string;
  kind: 'system_layers' | 'model' | 'network';
  version: number;
  status: string;
  payload: Record<string, any>;
  sha256: string;
  author: string;
  approver: string | null;
  reason: string;
  parent_version: number | null;
  created_at: string;
  approved_at: string | null;
  activated_at: string | null;
}

export interface RunItem {
  id: string;
  name: string;
  owner_username: string;
  shared: boolean;
  status: string;
  mode_label: string;
  seed: number;
  scenario: string;
  max_ticks: number;
  current_tick: number;
  episode: number;
  config_snapshot: Record<string, any>;
  summary_metrics: Record<string, any>;
  created_at: string;
  updated_at: string;
}

export interface RewardBreakdown {
  protect: number;
  miss: number;
  unresolved?: number;
  early_loss?: number;
  false_positive: number;
  disruption: number;
  action_cost: number;
  raw_total: number;
  clipped_total: number;
}

export interface PolicyChoice {
  index: number;
  asset: string | null;
  action: string;
  probability: number;
}

export interface PolicyDistribution {
  top: PolicyChoice[];
  entropy_nats: number;
  padding: boolean;
}

export interface StepRecord {
  id: string;
  run_id: string;
  episode: number;
  tick: number;
  seq: number;
  event_id: string;
  trace_id: string;
  severity: string;
  family: string;
  asset_id: string;
  payload: Record<string, any> & {
    reward?: RewardBreakdown;
    policy_distribution?: PolicyDistribution | null;
    policy_fallback?: string | null;
  };
  created_at: string;
}

export interface ApprovalItem {
  id: string;
  run_id: string;
  step_record_id: string | null;
  asset_id: string;
  asset_version_at_request: number;
  action: string;
  risk_score: number;
  proposer_source: string;
  proposer_user: string;
  reason: string;
  evidence_ids: string[];
  expected_impact: Record<string, any>;
  status: string;
  decided_by: string | null;
  decision_reason: string | null;
  decision_source: string | null;
  trace_id: string;
  expires_at: string;
  created_at: string;
  decided_at: string | null;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface ApiError {
  code: string;
  message: string;
  trace_id?: string;
  details?: Record<string, any>;
}
