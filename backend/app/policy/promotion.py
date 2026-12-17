from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import DecisionSource, ModelStatus
from app.persistence.audit import record_audit
from app.persistence.models import ModelCheckpoint


def get_active_model(db: Session) -> ModelCheckpoint | None:
    return db.execute(
        select(ModelCheckpoint)
        .where(ModelCheckpoint.status == ModelStatus.ACTIVE.value)
        .order_by(ModelCheckpoint.created_at.desc())
    ).scalars().first()


def promote_model_checkpoint(
    db: Session,
    *,
    model_id: str,
    actor: str,
    reason: str,
    trace_id: str,
) -> ModelCheckpoint:
    """
    Promote a VALIDATED model checkpoint to ACTIVE (AC20).
    Refuses if model failed validation; archives previous ACTIVE model for rollback.
    """
    target = db.get(ModelCheckpoint, model_id)
    if target is None:
        raise LookupError(f"Không tìm thấy checkpoint {model_id}")
    if target.status == ModelStatus.REJECTED_VALIDATION.value:
        raise ValueError(
            "Không thể đưa policy suy giảm/không đạt tiêu chí validation vào sử dụng; giữ nguyên policy hiện tại"
        )
    if target.status not in (ModelStatus.VALIDATED.value, ModelStatus.ARCHIVED.value):
        raise ValueError(f"Checkpoint trạng thái '{target.status}' chưa sẵn sàng để kích hoạt")

    prev = get_active_model(db)
    before_state = {"active_model_id": prev.id, "status": prev.status} if prev is not None else None
    if prev is not None and prev.id != target.id:
        prev.status = ModelStatus.ARCHIVED.value

    target.status = ModelStatus.ACTIVE.value
    target.promoted_by = actor
    target.promotion_reason = reason

    record_audit(
        db,
        actor=actor,
        action_type="model.promote",
        resource_type="model_checkpoint",
        resource_id=target.id,
        decision_source=DecisionSource.HUMAN.value,
        reason=reason,
        before_state=before_state,
        after_state={"active_model_id": target.id, "checksum": target.checksum},
        trace_id=trace_id,
    )
    db.commit()
    db.refresh(target)
    return target


def rollback_model_checkpoint(
    db: Session,
    *,
    target_model_id: str,
    actor: str,
    reason: str,
    trace_id: str,
) -> ModelCheckpoint:
    target = db.get(ModelCheckpoint, target_model_id)
    if target is None:
        raise LookupError(f"Không tìm thấy checkpoint {target_model_id}")
    if target.status == ModelStatus.REJECTED_VALIDATION.value:
        raise ValueError("Không thể rollback sang checkpoint đã bị từ chối validation")
    return promote_model_checkpoint(
        db,
        model_id=target_model_id,
        actor=actor,
        reason=f"Rollback model: {reason}",
        trace_id=trace_id,
    )
