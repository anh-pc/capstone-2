from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    VIEWER = "viewer"
    ANALYST = "analyst"
    ADMIN = "admin"


class ActionType(StrEnum):
    MONITOR = "MONITOR"
    FLAG = "FLAG"
    RESTRICT_TEMP = "RESTRICT_TEMP"
    ISOLATE_LOGICAL = "ISOLATE_LOGICAL"
    RESTORE = "RESTORE"


ACTION_ORDER: tuple[ActionType, ...] = (
    ActionType.MONITOR,
    ActionType.FLAG,
    ActionType.RESTRICT_TEMP,
    ActionType.ISOLATE_LOGICAL,
    ActionType.RESTORE,
)

ACTION_COST: dict[ActionType, float] = {
    ActionType.MONITOR: 0.0,
    ActionType.FLAG: 0.1,
    ActionType.RESTRICT_TEMP: 0.4,
    ActionType.ISOLATE_LOGICAL: 1.0,
    ActionType.RESTORE: 0.2,
}


class Criticality(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


CRITICALITY_NORM: dict[Criticality, float] = {
    Criticality.LOW: 0.25,
    Criticality.MEDIUM: 0.5,
    Criticality.HIGH: 0.75,
    Criticality.CRITICAL: 1.0,
}


class Severity(StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ConfigKind(StrEnum):
    SYSTEM_LAYERS = "system_layers"
    MODEL = "model"
    NETWORK = "network"


class ConfigStatus(StrEnum):
    DRAFT = "draft"
    VALIDATED = "validated"
    APPROVED = "approved"
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    REJECTED = "rejected"


class RunStatus(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    COMPLETED = "completed"
    FAILED = "failed"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    STALE = "stale"


class ControlDecision(StrEnum):
    ALLOW = "allow"
    PENDING_APPROVAL = "pending_approval"
    DENY = "deny"


class DecisionSource(StrEnum):
    RULES = "rules"
    PPO = "ppo"
    MEMORY_ASSISTED = "memory_assisted"
    HUMAN = "human"
    SIMULATED_APPROVER = "simulated_approver"
    SYSTEM = "system"


class MemoryStatus(StrEnum):
    CANDIDATE = "candidate"
    VERIFIED = "verified"
    REVOKED = "revoked"
    EXPIRED = "expired"
    CONFLICTED = "conflicted"


class ModelStatus(StrEnum):
    CANDIDATE = "candidate"
    VALIDATED = "validated"
    REJECTED_VALIDATION = "rejected_validation"
    ACTIVE = "active"
    ARCHIVED = "archived"


class TrainingJobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"
