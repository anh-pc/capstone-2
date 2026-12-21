from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import ActionType, MemoryStatus
from app.memory.bank import DEFAULT_CAPACITY, MemoryBank, MemoryItem, validate_and_normalize_vector
from app.memory.encoder import ENCODER_VERSION
from app.persistence.models import MemoryRecord


def load_memory_bank_from_db(
    db: Session, frozen: bool = False, *, capacity: int | None = DEFAULT_CAPACITY,
) -> MemoryBank:
    bank = MemoryBank(capacity=capacity)
    now = datetime.now(UTC)
    rows = db.execute(
        select(MemoryRecord).order_by(MemoryRecord.created_at, MemoryRecord.id)
    ).scalars()
    items: list[MemoryItem] = []
    for r in rows:
        status = MemoryStatus(r.status)
        if status in (MemoryStatus.VERIFIED, MemoryStatus.CONFLICTED) and r.expires_at is not None:
            exp = r.expires_at if r.expires_at.tzinfo else r.expires_at.replace(tzinfo=UTC)
            if exp < now:
                status = MemoryStatus.EXPIRED
        try:
            vec = validate_and_normalize_vector(r.vector)
        except ValueError:
            continue
        items.append(
            MemoryItem(
                id=r.id,
                vector=vec,
                encoder_version=r.encoder_version,
                evidence_ids=list(r.evidence_ids or []),
                approved_action=ActionType(r.approved_action),
                outcome=dict(r.outcome or {}),
                status=status,
                support_count=r.support_count,
                provenance=dict(r.provenance or {}),
                expires_at_tick=r.expires_at_tick,
            )
        )
    bank.load_items(items)
    bank.frozen = frozen
    return bank


def persist_verified_memory(
    db: Session,
    *,
    vector: list[float] | np.ndarray,
    approved_action: ActionType,
    evidence_ids: list[str],
    outcome: dict[str, Any],
    provenance: dict[str, Any],
    ttl_ticks: int = 200,
    ttl_hours: int = 72,
    encoder_version: str = ENCODER_VERSION,
) -> tuple[MemoryRecord, str]:
    """Persist a verified experience into DB with dedup & conflict detection."""
    # Deduplication and quarantine must see the entire persistent archive.
    bank = load_memory_bank_from_db(db, frozen=False, capacity=None)
    raw_tick = provenance.get("tick")
    origin_tick = (
        int(raw_tick)
        if isinstance(raw_tick, int) and not isinstance(raw_tick, bool) and raw_tick >= 0
        else 0
    )
    item, resolution = bank.add_verified_experience(
        vector=vector,
        approved_action=approved_action,
        evidence_ids=evidence_ids,
        outcome=outcome,
        provenance=provenance,
        encoder_version=encoder_version,
        current_tick=origin_tick,
        expires_at_tick=origin_tick + ttl_ticks,
    )
    if resolution == "deduplicated":
        row = db.get(MemoryRecord, item.id)
        assert row is not None
        if item.support_count > row.support_count:
            row.expires_at = datetime.now(UTC) + timedelta(hours=ttl_hours)
            row.expires_at_tick = item.expires_at_tick
            row.evidence_ids = item.evidence_ids
        row.support_count = item.support_count
        db.commit()
        db.refresh(row)
        return row, resolution

    if resolution == "conflicted":
        # Update previously verified conflicting items in DB
        for it in bank.items:
            if it.status == MemoryStatus.CONFLICTED and it.id != item.id:
                existing_row = db.get(MemoryRecord, it.id)
                if existing_row is not None:
                    existing_row.status = MemoryStatus.CONFLICTED.value

    now = datetime.now(UTC)
    row = MemoryRecord(
        id=item.id,
        vector=[round(float(x), 6) for x in item.vector.tolist()],
        encoder_version=item.encoder_version,
        evidence_ids=item.evidence_ids,
        approved_action=item.approved_action.value,
        outcome=item.outcome,
        status=item.status.value,
        support_count=item.support_count,
        provenance=item.provenance,
        expires_at_tick=item.expires_at_tick,
        expires_at=now + timedelta(hours=ttl_hours),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, resolution
