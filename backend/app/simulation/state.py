from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.domain.enums import Criticality, Severity

MAX_ASSET_SLOTS = 8


@dataclass
class AssetRuntimeState:
    asset_id: str
    zone_id: str
    criticality: Criticality
    version: int = 1
    health: float = 1.0
    error_rate: float = 0.01
    event_rate: float = 0.1
    priv_anomaly: float = 0.0
    anomaly_score: float = 0.0
    flagged: bool = False
    monitored: bool = True
    restricted_until: int = -1
    isolated_until: int = -1
    cooldown_until: int = -1
    compromise_level: int = 0  # Hidden ground-truth state (0..3)

    def is_restricted(self, tick: int) -> bool:
        return tick <= self.restricted_until

    def is_isolated(self, tick: int) -> bool:
        return tick <= self.isolated_until

    def in_cooldown(self, tick: int) -> bool:
        return tick <= self.cooldown_until

    def public_snapshot(self, tick: int) -> dict[str, Any]:
        """Observable asset state WITHOUT hidden compromise_level."""
        status = "healthy"
        if self.is_isolated(tick):
            status = "isolated"
        elif self.is_restricted(tick):
            status = "restricted"
        elif self.health < 0.5:
            status = "degraded"
        elif self.flagged:
            status = "flagged"
        return {
            "asset_id": self.asset_id,
            "zone_id": self.zone_id,
            "criticality": self.criticality.value,
            "version": self.version,
            "health": round(self.health, 4),
            "error_rate": round(self.error_rate, 4),
            "event_rate": round(self.event_rate, 4),
            "priv_anomaly": round(self.priv_anomaly, 4),
            "anomaly_score": round(self.anomaly_score, 4),
            "is_restricted": self.is_restricted(tick),
            "is_isolated": self.is_isolated(tick),
            "flagged": self.flagged,
            "status": status,
        }


@dataclass
class IncidentState:
    """Hidden ground-truth incident tracker (never exposed to Blue obs or AI prompts)."""

    incident_id: str
    asset_id: str
    family: str
    start_tick: int
    escalate_after_ticks: int = 3
    detected_tick: int | None = None
    contained_tick: int | None = None
    recovered_tick: int | None = None
    escalated_count: int = 0
    active: bool = True


@dataclass
class SyntheticEvent:
    """Observable event emitted by L1 Simulation (no ground-truth labels)."""

    event_id: str
    tick: int
    asset_id: str
    family_hint: str
    severity: Severity
    event_rate: float
    error_rate: float
    priv_anomaly: float
    health_delta: float
    summary: str
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class GroundTruthRecord:
    """Hidden ground truth strictly separated from Blue inputs and AI prompts (AC13)."""

    event_id: str
    tick: int
    asset_id: str
    family: str
    malicious: bool
    incident_id: str | None = None
