from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.layers.schemas import L2TelemetryConfig
from app.simulation.state import SyntheticEvent


@dataclass
class NormalizedRecord:
    event_id: str
    tick: int
    asset_id: str
    severity: str
    event_rate: float
    error_rate: float
    priv_anomaly: float
    summary: str
    deduplicated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "tick": self.tick,
            "asset_id": self.asset_id,
            "severity": self.severity,
            "event_rate": self.event_rate,
            "error_rate": self.error_rate,
            "priv_anomaly": self.priv_anomaly,
            "summary": self.summary,
            "deduplicated": self.deduplicated,
        }


class TelemetryCollector:
    """L2: Normalizes events, respects batch_size and dedup_window_ticks."""

    def __init__(self, config: L2TelemetryConfig) -> None:
        self.config = config
        self._last_seen: dict[tuple[str, str], int] = {}
        self.dropped_duplicates: int = 0

    def reset(self) -> None:
        self._last_seen.clear()
        self.dropped_duplicates = 0

    def process(self, events: list[SyntheticEvent]) -> list[NormalizedRecord]:
        if not self.config.enabled:
            return [
                NormalizedRecord(
                    event_id=e.event_id,
                    tick=e.tick,
                    asset_id=e.asset_id,
                    severity=e.severity.value,
                    event_rate=e.event_rate,
                    error_rate=e.error_rate,
                    priv_anomaly=e.priv_anomaly,
                    summary=e.summary,
                )
                for e in events
            ]

        accepted: list[NormalizedRecord] = []
        for ev in events:
            key = (ev.asset_id, ev.severity.value)
            prev_tick = self._last_seen.get(key)
            if (
                self.config.dedup_window_ticks > 0
                and prev_tick is not None
                and (ev.tick - prev_tick) <= self.config.dedup_window_ticks
            ):
                self.dropped_duplicates += 1
                continue
            self._last_seen[key] = ev.tick
            accepted.append(
                NormalizedRecord(
                    event_id=ev.event_id,
                    tick=ev.tick,
                    asset_id=ev.asset_id,
                    severity=ev.severity.value,
                    event_rate=ev.event_rate,
                    error_rate=ev.error_rate,
                    priv_anomaly=ev.priv_anomaly,
                    summary=ev.summary,
                )
            )
            if len(accepted) >= self.config.batch_size:
                break
        return accepted
