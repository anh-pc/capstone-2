from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.persistence.models import AuditLog
from app.settings import scrub_object, scrub_secrets


def record_audit(
    db: Session,
    *,
    actor: str,
    action_type: str,
    resource_type: str,
    resource_id: str,
    decision_source: str,
    reason: str,
    before_state: dict[str, Any] | None,
    after_state: dict[str, Any] | None,
    trace_id: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor=actor,
        action_type=action_type,
        resource_type=resource_type,
        resource_id=resource_id,
        decision_source=decision_source,
        reason=scrub_secrets(reason),
        before_state=scrub_object(before_state) if before_state is not None else None,
        after_state=scrub_object(after_state) if after_state is not None else None,
        trace_id=trace_id or str(uuid.uuid4()),
    )
    db.add(entry)
    return entry
