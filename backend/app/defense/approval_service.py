from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.domain.enums import ApprovalStatus, DecisionSource
from app.persistence.audit import record_audit
from app.persistence.models import ApprovalRequest, Asset


class ApprovalConflictError(ValueError):
    pass


class SelfApprovalForbiddenError(PermissionError):
    pass


class ApprovalNotFoundError(LookupError):
    pass


def decide_approval_request(
    db: Session,
    *,
    approval_id: str,
    approve: bool,
    actor: str,
    reason: str,
    trace_id: str,
) -> ApprovalRequest:
    """
    Atomically approve or reject an approval request (AC25, AC26):
    - Proposer cannot self-approve.
    - Uses single conditional UPDATE WHERE id=? AND status='pending' AND expires_at > now
      so two concurrent approvals only cause ONE state transition; the second gets 409 Conflict.
    - On approve, re-checks Asset.version == asset_version_at_request; on mismatch sets status='stale'
      without mutating asset state.
    - Writes immutable AuditLog with before/after, actor, reason, decision_source='human', trace_id.
    """
    req = db.get(ApprovalRequest, approval_id)
    if req is None:
        raise ApprovalNotFoundError(f"Không tìm thấy yêu cầu phê duyệt {approval_id}")

    if approve and req.proposer_user == actor:
        raise SelfApprovalForbiddenError("Người đề xuất không được tự phê duyệt yêu cầu của chính mình")

    now = datetime.now(UTC)
    exp = req.expires_at if req.expires_at.tzinfo else req.expires_at.replace(tzinfo=UTC)
    if req.status == ApprovalStatus.PENDING.value and exp <= now:
        # Mark expired atomically
        db.execute(
            update(ApprovalRequest)
            .where(
                ApprovalRequest.id == approval_id,
                ApprovalRequest.status == ApprovalStatus.PENDING.value,
            )
            .values(
                status=ApprovalStatus.EXPIRED.value,
                decision_reason="Hết thời hạn phê duyệt (TTL)",
                decided_at=now,
            )
        )
        db.commit()
        raise ApprovalConflictError("Yêu cầu phê duyệt đã hết hạn (expired) và không thay đổi trạng thái")

    # Check asset version before approving (AC25)
    target_status = ApprovalStatus.APPROVED.value if approve else ApprovalStatus.REJECTED.value
    stale_detected = False
    asset_before: dict[str, Any] | None = None
    if approve:
        db_asset = db.get(Asset, req.asset_id)
        if db_asset is not None:
            asset_before = {
                "asset_id": db_asset.id,
                "version": db_asset.version,
                "status": db_asset.status,
                "health": db_asset.health,
            }
            if db_asset.version != req.asset_version_at_request:
                target_status = ApprovalStatus.STALE.value
                stale_detected = True

    # Atomic conditional UPDATE guarantees only ONE concurrent caller wins (AC26).
    # Use synchronize_session=False to avoid SQLite naive-vs-aware ORM evaluator mismatch.
    bind: Any = db.get_bind()
    url_str = str(bind.engine.url if hasattr(bind, "engine") else bind.url)
    now_db = now.replace(tzinfo=None) if url_str.startswith("sqlite") else now
    stmt = (
        update(ApprovalRequest)
        .where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.status == ApprovalStatus.PENDING.value,
            ApprovalRequest.expires_at > now_db,
        )
        .values(
            status=target_status,
            decided_by=actor,
            decision_reason=(
                f"Phiên bản tài sản đã thay đổi ({req.asset_version_at_request} != hiện tại): {reason}"
                if stale_detected
                else reason
            ),
            decision_source=DecisionSource.HUMAN.value,
            decided_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    result = db.execute(stmt)
    if getattr(result, "rowcount", 0) == 0:
        db.rollback()
        raise ApprovalConflictError(
            "Yêu cầu phê duyệt đã được xử lý bởi lượt khác hoặc đã hết hạn (xung đột đồng thời)"
        )
    db.expire(req)

    record_audit(
        db,
        actor=actor,
        action_type=f"approval.{target_status}",
        resource_type="approval_request",
        resource_id=approval_id,
        decision_source=DecisionSource.HUMAN.value,
        reason=reason,
        before_state={
            "status": ApprovalStatus.PENDING.value,
            "asset": asset_before,
        },
        after_state={
            "status": target_status,
            "asset_id": req.asset_id,
            "action": req.action,
            "stale_detected": stale_detected,
        },
        trace_id=trace_id,
    )
    db.commit()
    db.refresh(req)
    return req
