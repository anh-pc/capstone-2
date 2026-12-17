from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import AppError, get_trace_id
from app.api.security import get_current_user, require_roles
from app.domain.enums import ConfigKind, Role
from app.domain.schemas import (
    ConfigActionRequest,
    ConfigDraftCreate,
    ConfigDraftUpdate,
    ConfigImportYamlRequest,
    ConfigVersionOut,
)
from app.layers.schemas import SystemLayersConfig
from app.persistence.config_service import (
    ConfigNotFoundError,
    ConfigValidationError,
    InvalidConfigTransitionError,
    SelfApprovalNotAllowedError,
    StaleVersionError,
    activate_config_version,
    approve_config_version,
    compute_json_diff,
    create_config_draft,
    get_active_config,
    parse_safe_yaml,
    reject_config_version,
    rollback_config_to_version,
    update_config_draft,
    validate_config_version,
)
from app.persistence.db import get_db
from app.persistence.models import ConfigVersion, User
from app.policy.model_config import MODEL_PRESETS, ModelLayerConfig
from app.settings import scrub_object
from app.simulation.topology import NetworkTopologyConfig

router = APIRouter(prefix="/configurations", tags=["configurations"])


def _get_version_or_404(db: Session, config_id: str) -> ConfigVersion:
    row = db.get(ConfigVersion, config_id)
    if row is None:
        raise AppError("CONFIG_NOT_FOUND", f"Không tìm thấy cấu hình {config_id}", status_code=404)
    return row


@router.get("/schemas")
def get_config_schemas(_user: User = Depends(get_current_user)) -> dict[str, Any]:
    return {
        "system_layers": SystemLayersConfig.model_json_schema(),
        "model": ModelLayerConfig.model_json_schema(),
        "model_presets": MODEL_PRESETS,
        "network": NetworkTopologyConfig.model_json_schema(),
    }


@router.get("", response_model=list[ConfigVersionOut])
def list_configurations(
    kind: ConfigKind | None = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConfigVersionOut]:
    stmt = select(ConfigVersion).order_by(ConfigVersion.kind.asc(), ConfigVersion.version.desc())
    if kind is not None:
        stmt = stmt.where(ConfigVersion.kind == kind.value)
    rows = db.execute(stmt).scalars().all()
    return [ConfigVersionOut.model_validate(r) for r in rows]


@router.get("/active/{kind}", response_model=ConfigVersionOut)
def get_active_configuration(
    kind: ConfigKind,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConfigVersionOut:
    row = get_active_config(db, kind)
    if row is None:
        raise AppError("CONFIG_NOT_FOUND", f"Chưa có cấu hình active cho {kind.value}", status_code=404)
    return ConfigVersionOut.model_validate(row)


@router.get("/{config_id}", response_model=ConfigVersionOut)
def get_configuration(
    config_id: str,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConfigVersionOut:
    return ConfigVersionOut.model_validate(_get_version_or_404(db, config_id))


@router.get("/{config_id}/diff")
def diff_configuration_vs_active(
    config_id: str,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = _get_version_or_404(db, config_id)
    active = get_active_config(db, ConfigKind(row.kind))
    base_payload = active.payload if active is not None else {}
    diffs = compute_json_diff(base_payload, row.payload)
    return {
        "kind": row.kind,
        "target_version": row.version,
        "target_sha256": row.sha256,
        "active_version": active.version if active is not None else None,
        "active_sha256": active.sha256 if active is not None else None,
        "changes": diffs,
    }


@router.get("/{config_id}/export")
def export_configuration(
    config_id: str,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = _get_version_or_404(db, config_id)
    return dict(
        scrub_object(
            {
                "kind": row.kind,
                "version": row.version,
                "status": row.status,
                "sha256": row.sha256,
                "author": row.author,
                "approver": row.approver,
                "reason": row.reason,
                "created_at": row.created_at.isoformat(),
                "payload": row.payload,
            }
        )
    )


@router.post("/drafts", response_model=ConfigVersionOut, status_code=201)
def create_draft(
    body: ConfigDraftCreate,
    request: Request,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ConfigVersionOut:
    try:
        row = create_config_draft(
            db,
            kind=body.kind,
            payload=body.payload,
            author=user.username,
            reason=body.reason,
            base_version=body.base_version,
            trace_id=get_trace_id(request),
        )
    except StaleVersionError as exc:
        raise AppError("STALE_VERSION", str(exc), status_code=409) from exc
    except ConfigValidationError as exc:
        raise AppError("CONFIG_VALIDATION_ERROR", str(exc), status_code=422) from exc
    return ConfigVersionOut.model_validate(row)


@router.post("/import-yaml", response_model=ConfigVersionOut, status_code=201)
def import_yaml_draft(
    body: ConfigImportYamlRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ConfigVersionOut:
    try:
        parsed = parse_safe_yaml(body.yaml_content)
        row = create_config_draft(
            db,
            kind=body.kind,
            payload=parsed,
            author=user.username,
            reason=body.reason,
            base_version=body.base_version,
            trace_id=get_trace_id(request),
        )
    except StaleVersionError as exc:
        raise AppError("STALE_VERSION", str(exc), status_code=409) from exc
    except (ConfigValidationError, ValueError) as exc:
        raise AppError("CONFIG_VALIDATION_ERROR", str(exc), status_code=422) from exc
    return ConfigVersionOut.model_validate(row)


@router.put("/{config_id}", response_model=ConfigVersionOut)
def update_draft(
    config_id: str,
    body: ConfigDraftUpdate,
    request: Request,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ConfigVersionOut:
    row = _get_version_or_404(db, config_id)
    try:
        updated = update_config_draft(
            db,
            config_row=row,
            payload=body.payload,
            actor=user.username,
            reason=body.reason,
            base_version=body.base_version,
            trace_id=get_trace_id(request),
        )
    except StaleVersionError as exc:
        raise AppError("STALE_VERSION", str(exc), status_code=409) from exc
    except InvalidConfigTransitionError as exc:
        raise AppError("INVALID_TRANSITION", str(exc), status_code=409) from exc
    except ConfigValidationError as exc:
        raise AppError("CONFIG_VALIDATION_ERROR", str(exc), status_code=422) from exc
    return ConfigVersionOut.model_validate(updated)


@router.post("/{config_id}/validate", response_model=ConfigVersionOut)
def validate_draft(
    config_id: str,
    body: ConfigActionRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ConfigVersionOut:
    row = _get_version_or_404(db, config_id)
    try:
        updated = validate_config_version(
            db, config_row=row, actor=user.username, reason=body.reason, trace_id=get_trace_id(request)
        )
    except InvalidConfigTransitionError as exc:
        raise AppError("INVALID_TRANSITION", str(exc), status_code=409) from exc
    except ConfigValidationError as exc:
        raise AppError("CONFIG_VALIDATION_ERROR", str(exc), status_code=422) from exc
    return ConfigVersionOut.model_validate(updated)


@router.post("/{config_id}/approve", response_model=ConfigVersionOut)
def approve_config(
    config_id: str,
    body: ConfigActionRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ConfigVersionOut:
    row = _get_version_or_404(db, config_id)
    try:
        updated = approve_config_version(
            db, config_row=row, approver=user.username, reason=body.reason, trace_id=get_trace_id(request)
        )
    except SelfApprovalNotAllowedError as exc:
        raise AppError("SELF_APPROVAL_FORBIDDEN", str(exc), status_code=403) from exc
    except InvalidConfigTransitionError as exc:
        raise AppError("INVALID_TRANSITION", str(exc), status_code=409) from exc
    return ConfigVersionOut.model_validate(updated)


@router.post("/{config_id}/activate", response_model=ConfigVersionOut)
def activate_config(
    config_id: str,
    body: ConfigActionRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ConfigVersionOut:
    row = _get_version_or_404(db, config_id)
    try:
        updated = activate_config_version(
            db, config_row=row, actor=user.username, reason=body.reason, trace_id=get_trace_id(request)
        )
    except InvalidConfigTransitionError as exc:
        raise AppError("INVALID_TRANSITION", str(exc), status_code=409) from exc
    return ConfigVersionOut.model_validate(updated)


@router.post("/{config_id}/reject", response_model=ConfigVersionOut)
def reject_config(
    config_id: str,
    body: ConfigActionRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ConfigVersionOut:
    row = _get_version_or_404(db, config_id)
    try:
        updated = reject_config_version(
            db, config_row=row, actor=user.username, reason=body.reason, trace_id=get_trace_id(request)
        )
    except InvalidConfigTransitionError as exc:
        raise AppError("INVALID_TRANSITION", str(exc), status_code=409) from exc
    return ConfigVersionOut.model_validate(updated)


@router.post("/{kind}/rollback/{target_version}", response_model=ConfigVersionOut)
def rollback_config(
    kind: ConfigKind,
    target_version: int,
    body: ConfigActionRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ConfigVersionOut:
    try:
        new_row = rollback_config_to_version(
            db,
            kind=kind,
            target_version=target_version,
            actor=user.username,
            reason=body.reason,
            trace_id=get_trace_id(request),
        )
    except ConfigNotFoundError as exc:
        raise AppError("CONFIG_NOT_FOUND", str(exc), status_code=404) from exc
    return ConfigVersionOut.model_validate(new_row)
