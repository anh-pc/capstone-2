from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx


@dataclass
class LabServiceObservation:
    asset_id: str
    lab_service_id: str
    status: str
    health: float
    timestamp_utc: str
    freshness_seconds: float
    stale: bool
    drift_delta: float


class LabHealthSnapshotAdapter:
    """
    Read-only health snapshot adapter for team-owned lab services (AC41).
    - NEVER sends control commands or mutates any host/service.
    - Fetches ONLY from an explicit allowlisted URL and maps ONLY configured service IDs.
    - Computes timestamp, freshness_seconds, stale flag, and drift vs simulation health.
    """

    def __init__(
        self,
        *,
        endpoint_url: str,
        allowed_hosts: set[str],
        service_mapping: dict[str, str],  # lab_service_id -> asset_id
        stale_after_seconds: float = 30.0,
        timeout_seconds: float = 5.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        parsed = urlparse(endpoint_url)
        if parsed.scheme not in ("http", "https") or (parsed.hostname or "") not in allowed_hosts:
            raise ValueError(f"Endpoint lab không nằm trong danh sách cho phép: {endpoint_url}")
        self.endpoint_url = endpoint_url
        self.service_mapping = dict(service_mapping)
        self.stale_after_seconds = stale_after_seconds
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    def fetch_snapshot(
        self,
        *,
        simulated_health_map: dict[str, float],
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        now = now_utc or datetime.now(UTC)
        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self._transport) as client:
                resp = client.get(self.endpoint_url)
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            return {
                "connected": False,
                "stale": True,
                "error": f"Mất kết nối tới dịch vụ lab chỉ đọc: {exc}",
                "observations": [],
            }

        ts_raw = str(data.get("timestamp_utc") or "")
        try:
            snap_ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
            if snap_ts.tzinfo is None:
                snap_ts = snap_ts.replace(tzinfo=UTC)
            freshness = max(0.0, (now - snap_ts).total_seconds())
        except ValueError:
            freshness = self.stale_after_seconds + 1.0

        is_stale = freshness > self.stale_after_seconds
        observations: list[dict[str, Any]] = []

        for svc in data.get("services") or []:
            lab_id = str(svc.get("lab_service_id", ""))
            if lab_id not in self.service_mapping:
                continue
            asset_id = self.service_mapping[lab_id]
            lab_health = float(svc.get("health", 0.0))
            sim_health = float(simulated_health_map.get(asset_id, 1.0))
            obs = LabServiceObservation(
                asset_id=asset_id,
                lab_service_id=lab_id,
                status=str(svc.get("status", "unknown")),
                health=lab_health,
                timestamp_utc=ts_raw,
                freshness_seconds=round(freshness, 3),
                stale=is_stale,
                drift_delta=round(lab_health - sim_health, 4),
            )
            observations.append(obs.__dict__)

        return {
            "connected": True,
            "stale": is_stale,
            "freshness_seconds": round(freshness, 3),
            "timestamp_utc": ts_raw,
            "observations": observations,
        }
