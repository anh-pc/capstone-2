from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.errors import AppError, get_trace_id
from app.api.security import get_current_user, require_roles
from app.domain.enums import ConfigKind, Role
from app.domain.schemas import ModelCheckpointOut, TrainingJobCreate, TrainingJobOut
from app.layers.schemas import SystemLayersConfig
from app.persistence.config_service import get_active_config
from app.persistence.db import get_db
from app.persistence.models import ModelCheckpoint, TrainingJob, User
from app.policy.inspector import preview_model_architecture
from app.policy.model_config import MODEL_PRESETS, ModelLayerConfig
from app.policy.promotion import (
    DEFAULT_PROMOTION_CRITERIA,
    get_active_model,
    promote_model_checkpoint,
    rollback_model_checkpoint,
)
from app.policy.training_worker import training_manager
from app.simulation.topology import NetworkTopologyConfig

router = APIRouter(tags=["models-training"])


class ModelPreviewRequest(BaseModel):
    model: dict[str, Any]


class ModelPromoteRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=500)


@router.get("/models")
def list_models(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = db.execute(select(ModelCheckpoint).order_by(ModelCheckpoint.created_at.desc())).scalars().all()
    active = get_active_model(db)
    return {
        "active_model_id": active.id if active is not None else None,
        "status_label": f"Đã huấn luyện ({active.id})" if active is not None else "Chưa huấn luyện",
        "promotion_criteria": dict(DEFAULT_PROMOTION_CRITERIA),
        "presets": MODEL_PRESETS,
        "items": [ModelCheckpointOut.model_validate(r).model_dump(mode="json") for r in rows],
    }


@router.post("/models/preview")
def preview_model(
    body: ModelPreviewRequest,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Instantiate a real PyTorch/SB3 PPO model and return full layer shapes & parameter breakdown (AC09)."""
    try:
        parsed = ModelLayerConfig.model_validate({"model": body.model})
    except Exception as exc:
        raise AppError("MODEL_CONFIG_INVALID", str(exc), status_code=422) from exc

    active_net = get_active_config(db, ConfigKind.NETWORK)
    active_sys = get_active_config(db, ConfigKind.SYSTEM_LAYERS)
    if active_net is None or active_sys is None:
        raise AppError("CONFIG_NOT_FOUND", "Thiếu cấu hình topology hoặc system layers", status_code=404)

    topo_cfg = NetworkTopologyConfig.model_validate(active_net.payload)
    sys_cfg = SystemLayersConfig.model_validate(active_sys.payload)
    inspection = preview_model_architecture(parsed.model, topo_cfg, sys_cfg)
    active_model = get_active_model(db)
    return {
        "preview": inspection,
        "active_checkpoint_status": active_model.id if active_model else "Chưa huấn luyện",
        "requires_new_checkpoint_note": "Mọi thay đổi kiến trúc lớp ẩn/đầu ra bắt buộc tạo checkpoint PPO mới; không nạp lại trọng số cũ không khớp shape.",
    }


@router.post("/models/{model_id}/promote", response_model=ModelCheckpointOut)
def promote_model(
    model_id: str,
    body: ModelPromoteRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ModelCheckpointOut:
    try:
        row = promote_model_checkpoint(
            db, model_id=model_id, actor=user.username, reason=body.reason, trace_id=get_trace_id(request)
        )
    except LookupError as exc:
        raise AppError("MODEL_NOT_FOUND", str(exc), status_code=404) from exc
    except ValueError as exc:
        raise AppError("PROMOTION_REJECTED", str(exc), status_code=409) from exc
    return ModelCheckpointOut.model_validate(row)


@router.post("/models/{model_id}/rollback", response_model=ModelCheckpointOut)
def rollback_model(
    model_id: str,
    body: ModelPromoteRequest,
    request: Request,
    user: User = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> ModelCheckpointOut:
    try:
        row = rollback_model_checkpoint(
            db, target_model_id=model_id, actor=user.username, reason=body.reason, trace_id=get_trace_id(request)
        )
    except LookupError as exc:
        raise AppError("MODEL_NOT_FOUND", str(exc), status_code=404) from exc
    except ValueError as exc:
        raise AppError("ROLLBACK_REJECTED", str(exc), status_code=409) from exc
    return ModelCheckpointOut.model_validate(row)


@router.get("/training-jobs", response_model=list[TrainingJobOut])
def list_training_jobs(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TrainingJobOut]:
    rows = db.execute(select(TrainingJob).order_by(TrainingJob.created_at.desc()).limit(30)).scalars().all()
    return [TrainingJobOut.model_validate(r) for r in rows]


@router.post("/training-jobs", response_model=TrainingJobOut, status_code=201)
def create_training_job(
    body: TrainingJobCreate,
    user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> TrainingJobOut:
    try:
        job = training_manager.start_job(
            db,
            profile=body.profile,
            seed=body.seed,
            use_memory=body.use_memory,
            total_timesteps=body.total_timesteps,
            created_by=user.username,
            imitate_rank=body.imitate_rank,
            imitate_recover=body.imitate_recover,
            run_sync=False,
        )
    except RuntimeError as exc:
        raise AppError("TRAINING_JOB_ACTIVE", str(exc), status_code=409) from exc
    return TrainingJobOut.model_validate(job)


@router.get("/training-jobs/{job_id}", response_model=TrainingJobOut)
def get_training_job(
    job_id: str,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TrainingJobOut:
    job = db.get(TrainingJob, job_id)
    if job is None:
        raise AppError("TRAINING_JOB_NOT_FOUND", f"Không tìm thấy job huấn luyện {job_id}", status_code=404)
    return TrainingJobOut.model_validate(job)


@router.post("/training-jobs/{job_id}/cancel", response_model=TrainingJobOut)
def cancel_training_job(
    job_id: str,
    _user: User = Depends(require_roles(Role.ANALYST, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> TrainingJobOut:
    job = training_manager.cancel_job(db, job_id)
    if job is None:
        raise AppError("TRAINING_JOB_NOT_FOUND", f"Không tìm thấy job huấn luyện {job_id}", status_code=404)
    return TrainingJobOut.model_validate(job)
