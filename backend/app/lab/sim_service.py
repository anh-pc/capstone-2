from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI

app = FastAPI(title="CyberImmune Team-Owned Synthetic Lab Service (AC41)")


@app.get("/health-snapshot")
def health_snapshot() -> dict[str, Any]:
    """Read-only synthetic health snapshot for optional Docker Compose lab profile."""
    now = datetime.now(UTC).isoformat()
    return {
        "source": "cyberimmune-lab-sim",
        "timestamp_utc": now,
        "services": [
            {"lab_service_id": "lab-web", "status": "up", "health": 0.98, "latency_ms": 12.4},
            {"lab_service_id": "lab-api", "status": "up", "health": 0.95, "latency_ms": 18.1},
            {"lab_service_id": "lab-db", "status": "up", "health": 0.99, "latency_ms": 4.2},
        ],
    }
