from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from sqlalchemy.orm import Session

from app.domain.enums import ActionType, MemoryStatus
from app.memory.bank import MemoryBank, validate_and_normalize_vector
from app.memory.store import load_memory_bank_from_db, persist_verified_memory


def test_large_finite_vector_keeps_cosine_direction() -> None:
    vec = validate_and_normalize_vector([3e30, 4e30])
    np.testing.assert_allclose(vec, [0.6, 0.8])


def test_expiration_respects_freeze_and_conflicted_ttl() -> None:
    bank = MemoryBank()
    for action in (ActionType.RESTRICT_TEMP, ActionType.ISOLATE_LOGICAL):
        bank.add_verified_experience(
            vector=[1, 0], approved_action=action, evidence_ids=[action.value],
            outcome={"verified_success": True}, provenance={}, expires_at_tick=4,
        )
    bank.frozen = True
    with pytest.raises(RuntimeError, match="Frozen"):
        bank.expire_at(5)
    assert all(item.status == MemoryStatus.CONFLICTED for item in bank.items)
    bank.frozen = False
    assert bank.expire_at(4) == 0
    assert bank.expire_at(5) == 2


def test_expired_conflicts_cannot_quarantine_new_db_evidence(db_session: Session) -> None:
    rows = []
    for action in (ActionType.RESTRICT_TEMP, ActionType.ISOLATE_LOGICAL):
        row, _ = persist_verified_memory(
            db_session, vector=[1, 0], approved_action=action, evidence_ids=[action.value],
            outcome={"verified_success": True}, provenance={},
        )
        rows.append(row)
    for row in rows:
        row.expires_at = datetime.now(UTC) - timedelta(hours=1)
    db_session.commit()
    assert all(it.status == MemoryStatus.EXPIRED for it in load_memory_bank_from_db(db_session).items)
    fresh, resolution = persist_verified_memory(
        db_session, vector=[1, 0], approved_action=ActionType.RESTRICT_TEMP,
        evidence_ids=["new"], outcome={"verified_success": True}, provenance={},
    )
    assert resolution == "added" and fresh.status == MemoryStatus.VERIFIED.value
