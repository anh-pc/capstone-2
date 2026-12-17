from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.lab.adapter import LabHealthSnapshotAdapter


def test_lab_adapter_fresh_stale_and_disconnected() -> None:
    """AC41: Verify read-only lab health adapter mapping, freshness, drift, stale, and disconnect handling."""
    now = datetime(2026, 12, 17, 12, 0, 0, tzinfo=UTC)
    mapping = {"lab-web": "web-01", "lab-db": "db-01"}

    # Reject non-allowlisted host
    with pytest.raises(ValueError):
        LabHealthSnapshotAdapter(
            endpoint_url="http://evil.external/health-snapshot",
            allowed_hosts={"127.0.0.1", "lab-sim"},
            service_mapping=mapping,
        )

    # 1. Fresh snapshot with drift calculation (unmapped service ignored)
    def fresh_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "timestamp_utc": (now - timedelta(seconds=5)).isoformat(),
                "services": [
                    {"lab_service_id": "lab-web", "status": "up", "health": 0.90},
                    {"lab_service_id": "lab-db", "status": "up", "health": 1.00},
                    {"lab_service_id": "unconfigured-svc", "status": "up", "health": 0.1},
                ],
            },
        )

    adapter_fresh = LabHealthSnapshotAdapter(
        endpoint_url="http://127.0.0.1:8099/health-snapshot",
        allowed_hosts={"127.0.0.1"},
        service_mapping=mapping,
        stale_after_seconds=30.0,
        transport=httpx.MockTransport(fresh_handler),
    )
    res_fresh = adapter_fresh.fetch_snapshot(simulated_health_map={"web-01": 1.0, "db-01": 1.0}, now_utc=now)
    assert res_fresh["connected"] is True
    assert res_fresh["stale"] is False
    assert res_fresh["freshness_seconds"] == pytest.approx(5.0)
    assert len(res_fresh["observations"]) == 2
    assert res_fresh["observations"][0]["asset_id"] == "web-01"
    assert res_fresh["observations"][0]["drift_delta"] == pytest.approx(-0.1)

    # 2. Stale snapshot (>30s old)
    def stale_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "timestamp_utc": (now - timedelta(seconds=120)).isoformat(),
                "services": [{"lab_service_id": "lab-web", "status": "up", "health": 0.95}],
            },
        )

    adapter_stale = LabHealthSnapshotAdapter(
        endpoint_url="http://127.0.0.1:8099/health-snapshot",
        allowed_hosts={"127.0.0.1"},
        service_mapping=mapping,
        stale_after_seconds=30.0,
        transport=httpx.MockTransport(stale_handler),
    )
    res_stale = adapter_stale.fetch_snapshot(simulated_health_map={"web-01": 1.0}, now_utc=now)
    assert res_stale["connected"] is True
    assert res_stale["stale"] is True

    # 3. Disconnected lab service
    def disconnect_handler(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    adapter_disc = LabHealthSnapshotAdapter(
        endpoint_url="http://127.0.0.1:8099/health-snapshot",
        allowed_hosts={"127.0.0.1"},
        service_mapping=mapping,
        transport=httpx.MockTransport(disconnect_handler),
    )
    res_disc = adapter_disc.fetch_snapshot(simulated_health_map={"web-01": 1.0}, now_utc=now)
    assert res_disc["connected"] is False
    assert res_disc["stale"] is True
    assert res_disc["observations"] == []
