from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import ConfigKind, ConfigStatus
from app.persistence.config_service import (
    canonicalize_payload,
    sync_network_tables_from_config,
    validate_config_payload,
)
from app.persistence.models import ConfigVersion, SampleEvent
from app.settings import CONFIGS_ROOT

SAMPLE_EVENTS_DATA: list[dict[str, Any]] = [
    {
        "id": "seed-evt-001",
        "asset_id": "ws-01",
        "family": "normal_activity",
        "severity": "info",
        "is_anomalous": False,
        "summary": "Hoạt động truy cập cổng nội bộ bình thường từ trạm WS-01.",
        "features": {"event_rate": 0.15, "error_rate": 0.01, "priv_anomaly": 0.0, "anomaly_score": 0.12},
    },
    {
        "id": "seed-evt-002",
        "asset_id": "web-01",
        "family": "load_spike",
        "severity": "low",
        "is_anomalous": False,
        "summary": "Lưu lượng truy cập hợp lệ tăng đột biến trên máy chủ Web-01 trong giờ cao điểm.",
        "features": {"event_rate": 0.78, "error_rate": 0.04, "priv_anomaly": 0.02, "anomaly_score": 0.42},
    },
    {
        "id": "seed-evt-003",
        "asset_id": "api-01",
        "family": "privilege_drift",
        "severity": "high",
        "is_anomalous": True,
        "summary": "Phát hiện sai lệch quyền truy cập giả lập bất thường trên dịch vụ API-01.",
        "features": {"event_rate": 0.62, "error_rate": 0.28, "priv_anomaly": 0.85, "anomaly_score": 0.84},
    },
    {
        "id": "seed-evt-004",
        "asset_id": "db-01",
        "family": "repeated_anomaly",
        "severity": "critical",
        "is_anomalous": True,
        "summary": "Chuỗi truy vấn bất thường lặp lại nhắm vào tài sản trọng yếu DB-01.",
        "features": {"event_rate": 0.88, "error_rate": 0.45, "priv_anomaly": 0.92, "anomaly_score": 0.94},
    },
    {
        "id": "seed-evt-005",
        "asset_id": "file-01",
        "family": "service_degradation",
        "severity": "medium",
        "is_anomalous": True,
        "summary": "Độ trễ và tỷ lệ lỗi dịch vụ tệp File-01 tăng cao bất thường.",
        "features": {"event_rate": 0.55, "error_rate": 0.61, "priv_anomaly": 0.15, "anomaly_score": 0.71},
    },
    {
        "id": "seed-evt-006",
        "asset_id": "siem-01",
        "family": "normal_activity",
        "severity": "info",
        "is_anomalous": False,
        "summary": "Thu thập telemetry định kỳ ổn định trên SIEM-01.",
        "features": {"event_rate": 0.22, "error_rate": 0.01, "priv_anomaly": 0.0, "anomaly_score": 0.1},
    },
]


def _load_yaml_dict(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"YAML file {path} must be a mapping")
    return data


def _seed_config_v1(db: Session, kind: ConfigKind, yaml_path: Path) -> ConfigVersion:
    existing = db.execute(
        select(ConfigVersion).where(ConfigVersion.kind == kind.value, ConfigVersion.version == 1)
    ).scalars().first()
    if existing is not None:
        return existing

    raw = _load_yaml_dict(yaml_path)
    validated = validate_config_payload(kind, raw)
    canonical, sha256 = canonicalize_payload(validated)
    now = datetime.now(UTC)
    row = ConfigVersion(
        kind=kind.value,
        version=1,
        status=ConfigStatus.ACTIVE.value,
        payload=validated,
        canonical_json=canonical,
        sha256=sha256,
        author="system",
        approver="system",
        reason=f"Khởi tạo cấu hình mặc định v1 từ {yaml_path.name}",
        parent_version=None,
        created_at=now,
        approved_at=now,
        activated_at=now,
    )
    db.add(row)
    return row


def seed_database(db: Session) -> dict[str, int]:
    """Idempotent seed for configs v1, 4 zones, 7 assets (incl. critical), and sample events.
    NEVER seeds default passwords or user accounts with hardcoded credentials (AC02).
    """
    net_cfg = _seed_config_v1(db, ConfigKind.NETWORK, CONFIGS_ROOT / "network" / "default.yaml")
    _seed_config_v1(db, ConfigKind.SYSTEM_LAYERS, CONFIGS_ROOT / "layers" / "default.yaml")
    _seed_config_v1(db, ConfigKind.MODEL, CONFIGS_ROOT / "models" / "base.yaml")
    db.flush()

    sync_network_tables_from_config(db, net_cfg.payload)
    db.flush()

    inserted_events = 0
    for item in SAMPLE_EVENTS_DATA:
        existing = db.get(SampleEvent, item["id"])
        if existing is None:
            db.add(SampleEvent(**item))
            inserted_events += 1

    db.commit()
    return {
        "zones": len(net_cfg.payload["zones"]),
        "assets": len(net_cfg.payload["assets"]),
        "sample_events_inserted": inserted_events,
    }
