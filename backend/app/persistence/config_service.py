from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

import yaml
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.enums import ConfigKind, ConfigStatus, DecisionSource
from app.layers.schemas import SystemLayersConfig
from app.persistence.audit import record_audit
from app.persistence.models import Asset, ConfigVersion, Zone
from app.policy.model_config import ModelLayerConfig
from app.settings import scrub_object
from app.simulation.topology import NetworkTopologyConfig


def canonicalize_payload(payload: dict[str, Any]) -> tuple[str, str]:
    """Return canonical sorted compact JSON string and its SHA-256 hex digest."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return canonical, digest


def validate_config_payload(kind: ConfigKind, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate payload strictly against the schema for the given ConfigKind."""
    if not isinstance(payload, dict):
        raise ValueError("Cấu hình phải là đối tượng JSON/YAML hợp lệ")
    if kind == ConfigKind.SYSTEM_LAYERS:
        model = SystemLayersConfig.model_validate(payload)
        return model.model_dump(mode="json")
    if kind == ConfigKind.MODEL:
        model_cfg = ModelLayerConfig.model_validate(payload)
        return model_cfg.model_dump(mode="json")
    if kind == ConfigKind.NETWORK:
        net_cfg = NetworkTopologyConfig.model_validate(payload)
        return net_cfg.model_dump(mode="json")
    raise ValueError(f"Loại cấu hình không hỗ trợ: {kind}")


def parse_safe_yaml(yaml_content: str) -> dict[str, Any]:
    """Safely parse YAML using yaml.safe_load and reject non-mapping roots."""
    try:
        parsed = yaml.safe_load(yaml_content)
    except yaml.YAMLError as exc:
        raise ValueError(f"YAML không hợp lệ hoặc chứa thẻ không an toàn: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Nội dung YAML gốc phải là ánh xạ (key-value mapping)")
    return parsed


def compute_json_diff(before: Any, after: Any, prefix: str = "") -> list[dict[str, Any]]:
    """Compute structured JSON path diff between two payloads."""
    diffs: list[dict[str, Any]] = []
    if type(before) is not type(after):
        diffs.append({"path": prefix or "$", "before": before, "after": after, "change": "replaced"})
        return diffs
    if isinstance(before, dict):
        all_keys = sorted(set(before.keys()) | set(after.keys()))
        for k in all_keys:
            path = f"{prefix}.{k}" if prefix else str(k)
            if k not in before:
                diffs.append({"path": path, "before": None, "after": after[k], "change": "added"})
            elif k not in after:
                diffs.append({"path": path, "before": before[k], "after": None, "change": "removed"})
            else:
                diffs.extend(compute_json_diff(before[k], after[k], path))
        return diffs
    if isinstance(before, list):
        if before != after:
            diffs.append({"path": prefix or "$", "before": before, "after": after, "change": "modified"})
        return diffs
    if before != after:
        diffs.append({"path": prefix or "$", "before": before, "after": after, "change": "modified"})
    return diffs


def get_active_config(db: Session, kind: ConfigKind) -> ConfigVersion | None:
    return db.execute(
        select(ConfigVersion)
        .where(ConfigVersion.kind == kind.value, ConfigVersion.status == ConfigStatus.ACTIVE.value)
        .order_by(ConfigVersion.version.desc())
    ).scalars().first()


def get_latest_version_number(db: Session, kind: ConfigKind) -> int:
    val = db.execute(
        select(func.max(ConfigVersion.version)).where(ConfigVersion.kind == kind.value)
    ).scalar_one_or_none()
    return int(val or 0)


def sync_network_tables_from_config(db: Session, net_payload: dict[str, Any]) -> None:
    """Upsert zones and assets tables to reflect the active network topology."""
    topo = NetworkTopologyConfig.model_validate(net_payload)
    for z in topo.zones:
        existing_z = db.get(Zone, z.id)
        if existing_z is None:
            db.add(
                Zone(
                    id=z.id,
                    name=z.name,
                    vlan_id=z.vlan_id,
                    cidr=z.cidr,
                    description=z.description,
                )
            )
        else:
            existing_z.name = z.name
            existing_z.vlan_id = z.vlan_id
            existing_z.cidr = z.cidr
            existing_z.description = z.description

    db.flush()
    for a in topo.assets:
        existing_a = db.get(Asset, a.id)
        if existing_a is None:
            db.add(
                Asset(
                    id=a.id,
                    name=a.name,
                    zone_id=a.zone_id,
                    ip=a.ip,
                    asset_type=a.asset_type,
                    criticality=a.criticality.value,
                    version=a.version,
                    health=1.0,
                    status="healthy",
                )
            )
        else:
            existing_a.name = a.name
            existing_a.zone_id = a.zone_id
            existing_a.ip = a.ip
            existing_a.asset_type = a.asset_type
            existing_a.criticality = a.criticality.value


def create_config_draft(
    db: Session,
    *,
    kind: ConfigKind,
    payload: dict[str, Any],
    author: str,
    reason: str,
    base_version: int | None,
    trace_id: str,
) -> ConfigVersion:
    latest_v = get_latest_version_number(db, kind)
    if base_version is not None and base_version != latest_v:
        raise StaleVersionError(
            f"Phiên bản nền ({base_version}) đã cũ; phiên bản mới nhất hiện tại là {latest_v}"
        )
    try:
        validated = validate_config_payload(kind, payload)
    except (ValidationError, ValueError) as exc:
        raise ConfigValidationError(str(exc)) from exc

    canonical, sha256 = canonicalize_payload(validated)
    new_ver = ConfigVersion(
        kind=kind.value,
        version=latest_v + 1,
        status=ConfigStatus.DRAFT.value,
        payload=validated,
        canonical_json=canonical,
        sha256=sha256,
        author=author,
        reason=reason,
        parent_version=latest_v if latest_v > 0 else None,
    )
    db.add(new_ver)
    db.flush()
    record_audit(
        db,
        actor=author,
        action_type="config.draft.create",
        resource_type=f"config:{kind.value}",
        resource_id=f"v{new_ver.version}",
        decision_source=DecisionSource.HUMAN.value,
        reason=reason,
        before_state=None,
        after_state={"version": new_ver.version, "sha256": sha256, "status": new_ver.status},
        trace_id=trace_id,
    )
    db.commit()
    db.refresh(new_ver)
    return new_ver


def update_config_draft(
    db: Session,
    *,
    config_row: ConfigVersion,
    payload: dict[str, Any],
    actor: str,
    reason: str,
    base_version: int,
    trace_id: str,
) -> ConfigVersion:
    if config_row.status not in (ConfigStatus.DRAFT.value, ConfigStatus.VALIDATED.value):
        raise InvalidConfigTransitionError("Chỉ có thể chỉnh sửa cấu hình ở trạng thái draft hoặc validated")
    latest_v = get_latest_version_number(db, ConfigKind(config_row.kind))
    if base_version != latest_v or config_row.version != latest_v:
        raise StaleVersionError(
            f"Không thể cập nhật bằng phiên bản cũ ({base_version}); phiên bản mới nhất là {latest_v}"
        )
    try:
        validated = validate_config_payload(ConfigKind(config_row.kind), payload)
    except (ValidationError, ValueError) as exc:
        raise ConfigValidationError(str(exc)) from exc

    before_sha = config_row.sha256
    canonical, sha256 = canonicalize_payload(validated)
    config_row.payload = validated
    config_row.canonical_json = canonical
    config_row.sha256 = sha256
    config_row.reason = reason
    config_row.status = ConfigStatus.DRAFT.value
    record_audit(
        db,
        actor=actor,
        action_type="config.draft.update",
        resource_type=f"config:{config_row.kind}",
        resource_id=f"v{config_row.version}",
        decision_source=DecisionSource.HUMAN.value,
        reason=reason,
        before_state={"sha256": before_sha},
        after_state={"sha256": sha256, "status": config_row.status},
        trace_id=trace_id,
    )
    db.commit()
    db.refresh(config_row)
    return config_row


def validate_config_version(
    db: Session,
    *,
    config_row: ConfigVersion,
    actor: str,
    reason: str,
    trace_id: str,
) -> ConfigVersion:
    if config_row.status != ConfigStatus.DRAFT.value:
        raise InvalidConfigTransitionError("Chỉ cấu hình trạng thái draft mới được chuyển sang validated")
    try:
        validated = validate_config_payload(ConfigKind(config_row.kind), config_row.payload)
    except (ValidationError, ValueError) as exc:
        raise ConfigValidationError(str(exc)) from exc

    canonical, sha256 = canonicalize_payload(validated)
    config_row.payload = validated
    config_row.canonical_json = canonical
    config_row.sha256 = sha256
    config_row.status = ConfigStatus.VALIDATED.value
    record_audit(
        db,
        actor=actor,
        action_type="config.validate",
        resource_type=f"config:{config_row.kind}",
        resource_id=f"v{config_row.version}",
        decision_source=DecisionSource.HUMAN.value,
        reason=reason,
        before_state={"status": "draft"},
        after_state={"status": "validated", "sha256": sha256},
        trace_id=trace_id,
    )
    db.commit()
    db.refresh(config_row)
    return config_row


def approve_config_version(
    db: Session,
    *,
    config_row: ConfigVersion,
    approver: str,
    reason: str,
    trace_id: str,
) -> ConfigVersion:
    if config_row.status != ConfigStatus.VALIDATED.value:
        raise InvalidConfigTransitionError("Cấu hình phải ở trạng thái validated trước khi phê duyệt")
    if config_row.author == approver:
        raise SelfApprovalNotAllowedError("Người đề xuất cấu hình không được tự phê duyệt")
    config_row.status = ConfigStatus.APPROVED.value
    config_row.approver = approver
    config_row.approved_at = datetime.now(UTC)
    record_audit(
        db,
        actor=approver,
        action_type="config.approve",
        resource_type=f"config:{config_row.kind}",
        resource_id=f"v{config_row.version}",
        decision_source=DecisionSource.HUMAN.value,
        reason=reason,
        before_state={"status": "validated"},
        after_state={"status": "approved", "approver": approver},
        trace_id=trace_id,
    )
    db.commit()
    db.refresh(config_row)
    return config_row


def activate_config_version(
    db: Session,
    *,
    config_row: ConfigVersion,
    actor: str,
    reason: str,
    trace_id: str,
) -> ConfigVersion:
    if config_row.status != ConfigStatus.APPROVED.value:
        raise InvalidConfigTransitionError("Cấu hình phải ở trạng thái approved trước khi kích hoạt")
    kind = ConfigKind(config_row.kind)
    prev_active = get_active_config(db, kind)
    before_state: dict[str, Any] | None = None
    if prev_active is not None:
        before_state = {"active_version": prev_active.version, "sha256": prev_active.sha256}
        prev_active.status = ConfigStatus.SUPERSEDED.value

    config_row.status = ConfigStatus.ACTIVE.value
    config_row.activated_at = datetime.now(UTC)

    if kind == ConfigKind.NETWORK:
        sync_network_tables_from_config(db, config_row.payload)

    record_audit(
        db,
        actor=actor,
        action_type="config.activate",
        resource_type=f"config:{config_row.kind}",
        resource_id=f"v{config_row.version}",
        decision_source=DecisionSource.HUMAN.value,
        reason=reason,
        before_state=before_state,
        after_state={"active_version": config_row.version, "sha256": config_row.sha256},
        trace_id=trace_id,
    )
    db.commit()
    db.refresh(config_row)
    return config_row


def reject_config_version(
    db: Session,
    *,
    config_row: ConfigVersion,
    actor: str,
    reason: str,
    trace_id: str,
) -> ConfigVersion:
    if config_row.status not in (ConfigStatus.DRAFT.value, ConfigStatus.VALIDATED.value, ConfigStatus.APPROVED.value):
        raise InvalidConfigTransitionError("Không thể từ chối cấu hình đã kích hoạt hoặc đã bị thay thế")
    prev = config_row.status
    config_row.status = ConfigStatus.REJECTED.value
    record_audit(
        db,
        actor=actor,
        action_type="config.reject",
        resource_type=f"config:{config_row.kind}",
        resource_id=f"v{config_row.version}",
        decision_source=DecisionSource.HUMAN.value,
        reason=reason,
        before_state={"status": prev},
        after_state={"status": "rejected"},
        trace_id=trace_id,
    )
    db.commit()
    db.refresh(config_row)
    return config_row


def rollback_config_to_version(
    db: Session,
    *,
    kind: ConfigKind,
    target_version: int,
    actor: str,
    reason: str,
    trace_id: str,
) -> ConfigVersion:
    """Create a NEW active version copying payload from target_version (never mutating history)."""
    target = db.execute(
        select(ConfigVersion).where(
            ConfigVersion.kind == kind.value,
            ConfigVersion.version == target_version,
        )
    ).scalars().first()
    if target is None:
        raise ConfigNotFoundError(f"Không tìm thấy cấu hình {kind.value} phiên bản v{target_version}")

    validated = validate_config_payload(kind, target.payload)
    canonical, sha256 = canonicalize_payload(validated)
    latest_v = get_latest_version_number(db, kind)
    prev_active = get_active_config(db, kind)
    before_state = (
        {"active_version": prev_active.version, "sha256": prev_active.sha256}
        if prev_active is not None
        else None
    )
    if prev_active is not None:
        prev_active.status = ConfigStatus.SUPERSEDED.value

    now = datetime.now(UTC)
    new_ver = ConfigVersion(
        kind=kind.value,
        version=latest_v + 1,
        status=ConfigStatus.ACTIVE.value,
        payload=validated,
        canonical_json=canonical,
        sha256=sha256,
        author=actor,
        approver=actor,
        reason=f"Khôi phục về v{target_version}: {reason}",
        parent_version=target_version,
        created_at=now,
        approved_at=now,
        activated_at=now,
    )
    db.add(new_ver)
    if kind == ConfigKind.NETWORK:
        sync_network_tables_from_config(db, validated)
    db.flush()
    record_audit(
        db,
        actor=actor,
        action_type="config.rollback",
        resource_type=f"config:{kind.value}",
        resource_id=f"v{new_ver.version}",
        decision_source=DecisionSource.HUMAN.value,
        reason=new_ver.reason,
        before_state=before_state,
        after_state={
            "active_version": new_ver.version,
            "restored_from": target_version,
            "sha256": sha256,
        },
        trace_id=trace_id,
    )
    db.commit()
    db.refresh(new_ver)
    return new_ver


def snapshot_active_configs(db: Session) -> dict[str, Any]:
    """Capture immutable snapshot of active system_layers, model, and network configs."""
    snap: dict[str, Any] = {}
    for kind in (ConfigKind.SYSTEM_LAYERS, ConfigKind.MODEL, ConfigKind.NETWORK):
        active = get_active_config(db, kind)
        if active is not None:
            snap[kind.value] = {
                "version": active.version,
                "sha256": active.sha256,
                "payload": scrub_object(active.payload),
            }
    return snap


class ConfigValidationError(ValueError):
    pass


class StaleVersionError(ValueError):
    pass


class InvalidConfigTransitionError(ValueError):
    pass


class SelfApprovalNotAllowedError(ValueError):
    pass


class ConfigNotFoundError(LookupError):
    pass
