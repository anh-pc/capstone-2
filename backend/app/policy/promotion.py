from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import DecisionSource, ModelStatus
from app.persistence.audit import record_audit
from app.persistence.models import ModelCheckpoint

# Default promotion thresholds declared before training (AC20)
DEFAULT_PROMOTION_CRITERIA = {
    "min_f1": 0.15,
    "min_availability": 0.65,
    "max_f1_drop_vs_baseline": 0.35,
}


def validation_gate(ppo: dict[str, Any], rules: dict[str, Any]) -> dict[str, Any]:
    def metric(row: dict[str, Any], key: str) -> float | None:
        value = row.get(key)
        if isinstance(value, (float, int)) and not isinstance(value, bool) and 0 <= value <= 1:
            return float(value)
        return None

    score, baseline = metric(ppo, "f1"), metric(rules, "f1")
    availability = metric(ppo, "mean_availability")
    ref = metric(rules, "mean_availability")
    delta = round(score - baseline, 10) if score is not None and baseline is not None else None
    c = DEFAULT_PROMOTION_CRITERIA
    checks = {
        "min_f1": None if score is None else score >= c["min_f1"],
        "min_availability": None if availability is None else availability >= c["min_availability"],
        "max_f1_drop_vs_baseline": None if delta is None else delta >= -c["max_f1_drop_vs_baseline"],
    }
    return {
        "criteria": dict(c), "checks": checks, "passed": all(checks.values()),
        "f1_delta_vs_baseline": None if delta is None else round(delta, 4),
        "availability_delta_vs_baseline": (
            round(availability - ref, 4) if availability is not None and ref is not None else None
        ),
    }


def has_validation_evidence(target: ModelCheckpoint) -> bool:
    metrics = target.validation_metrics or {}
    gate = validation_gate(metrics.get("ppo") or {}, metrics.get("baseline_rules") or {})
    return metrics.get("passed") is True and gate["passed"] is True


def eligible_for_simulation(target: ModelCheckpoint | None) -> bool:
    return bool(target and target.status == ModelStatus.ACTIVE.value
                and target.promoted_by and has_validation_evidence(target))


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

    if not has_validation_evidence(target):
        raise ValueError("Thiếu bằng chứng hoặc không đạt ngưỡng validation. Giữ nguyên model hiện tại.")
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
    if target.status != ModelStatus.ARCHIVED.value:
        raise ValueError("Chỉ có thể khôi phục model đã lưu trữ")
    return promote_model_checkpoint(
        db,
        model_id=target_model_id,
        actor=actor,
        reason=f"Rollback model: {reason}",
        trace_id=trace_id,
    )
