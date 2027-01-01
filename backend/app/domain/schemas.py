from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import (
    ActionType,
    ApprovalStatus,
    ConfigKind,
    ConfigStatus,
    MemoryStatus,
    ModelStatus,
    Role,
    RunStatus,
    Severity,
    TrainingJobStatus,
)

T = TypeVar("T")


class ErrorBody(BaseModel):
    code: str
    message: str
    trace_id: str
    details: dict[str, Any] | None = None


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    role: Role
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class WsTicketResponse(BaseModel):
    ticket: str
    expires_in: int


class AssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    zone_id: str
    ip: str
    asset_type: str
    criticality: str
    version: int
    health: float = 1.0
    status: str = "healthy"


class ConfigVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: ConfigKind
    version: int
    status: ConfigStatus
    payload: dict[str, Any]
    sha256: str
    author: str
    approver: str | None = None
    reason: str
    parent_version: int | None = None
    created_at: datetime
    approved_at: datetime | None = None
    activated_at: datetime | None = None


class ConfigDraftCreate(BaseModel):
    kind: ConfigKind
    payload: dict[str, Any]
    reason: str = Field(min_length=3, max_length=500)
    base_version: int | None = None


class ConfigDraftUpdate(BaseModel):
    payload: dict[str, Any]
    reason: str = Field(min_length=3, max_length=500)
    base_version: int


class ConfigActionRequest(BaseModel):
    reason: str = Field(default="Xác nhận thao tác cấu hình", min_length=2, max_length=500)


class ConfigImportYamlRequest(BaseModel):
    kind: ConfigKind
    yaml_content: str = Field(min_length=1, max_length=200_000)
    reason: str = Field(min_length=3, max_length=500)
    base_version: int | None = None


class RunCreateRequest(BaseModel):
    strategy: Literal["active", "rank", "selective", "idle", "recover"] = "active"
    name: str = Field(default="Phiên mô phỏng SOC", min_length=1, max_length=120)
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)
    max_ticks: int | None = Field(default=None, ge=5, le=1000)
    scenario: str | None = None
    shared: bool = True
    tick_interval_ms: int = Field(default=250, ge=10, le=5000)


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    owner_username: str
    shared: bool
    status: RunStatus
    mode_label: str = "Simulation"
    seed: int
    scenario: str
    max_ticks: int
    current_tick: int
    episode: int
    config_snapshot: dict[str, Any]
    summary_metrics: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class StepRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: str
    episode: int
    tick: int
    seq: int
    event_id: str
    trace_id: str
    severity: Severity
    family: str
    asset_id: str
    payload: dict[str, Any]
    created_at: datetime


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: str
    step_record_id: str | None = None
    asset_id: str
    asset_version_at_request: int
    action: ActionType
    risk_score: float
    proposer_source: str
    proposer_user: str
    reason: str
    evidence_ids: list[str]
    expected_impact: dict[str, Any]
    status: ApprovalStatus
    decided_by: str | None = None
    decision_reason: str | None = None
    decision_source: str | None = None
    trace_id: str
    idempotency_key: str
    expires_at: datetime
    created_at: datetime
    decided_at: datetime | None = None


class ApprovalDecisionRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=500)


class MemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    encoder_version: str
    evidence_ids: list[str]
    approved_action: ActionType
    outcome: dict[str, Any]
    status: MemoryStatus
    support_count: int
    provenance: dict[str, Any]
    expires_at_tick: int | None = None
    expires_at: datetime | None = None
    created_at: datetime


class TrainingJobCreate(BaseModel):
    model_config_version: int | None = None
    profile: str = Field(default="smoke", pattern="^(smoke|research|custom)$")
    total_timesteps: int | None = Field(default=None, ge=256, le=200_000)
    seed: int = Field(default=42, ge=0, le=2_147_483_647)
    use_memory: bool = True
    imitate_rank: bool | None = None
    imitate_recover: bool | None = None


class TrainingJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: TrainingJobStatus
    profile: str
    seed: int
    use_memory: bool
    model_config_snapshot: dict[str, Any]
    total_timesteps: int
    current_timesteps: int
    episodes_completed: int
    model_updates: int
    model_id: str | None = None
    validation_metrics: dict[str, Any] | None = None
    error_message: str | None = None
    created_by: str
    created_at: datetime
    updated_at: datetime


class ModelCheckpointOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    status: ModelStatus
    algorithm: str
    seed: int
    use_memory: bool
    checksum: str
    feature_schema_hash: str
    model_config_payload: dict[str, Any]
    validation_metrics: dict[str, Any]
    promotion_reason: str | None = None
    promoted_by: str | None = None
    created_at: datetime


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    actor: str
    action_type: str
    resource_type: str
    resource_id: str
    decision_source: str
    reason: str
    before_state: dict[str, Any] | None = None
    after_state: dict[str, Any] | None = None
    trace_id: str
    created_at: datetime
