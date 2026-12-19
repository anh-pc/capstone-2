"""Versioned JSON snapshots of the simulation's immune memory."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import ActionType, MemoryStatus
from app.memory.bank import MemoryBank, MemoryItem
from app.memory.encoder import ENCODER_VERSION


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str = Field(min_length=1)
    vector: list[float] = Field(min_length=1)
    encoder_version: str
    evidence_ids: list[str]
    approved_action: ActionType
    outcome: dict[str, Any]
    status: MemoryStatus
    support_count: int = Field(ge=1)
    provenance: dict[str, Any]
    expires_at_tick: int | None = Field(ge=0)


class _Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1]
    encoder: str
    elapsed_ticks: int = Field(ge=0)
    capacity: int = Field(ge=1)
    evictions: int = Field(ge=0)
    retrieval_limit: int | None = Field(ge=1)
    items: list[_Record]


def encode_bank(bank: MemoryBank) -> bytes:
    if bank.capacity is None:
        raise ValueError("Cannot checkpoint an unbounded DB archive")
    return json.dumps({
        "version": 1, "encoder": ENCODER_VERSION, "elapsed_ticks": bank.elapsed_ticks,
        "capacity": bank.capacity, "evictions": bank.evictions,
        "retrieval_limit": bank.retrieval_limit,
        "items": [{**asdict(it), "vector": it.vector.tolist()} for it in bank.items],
    }, sort_keys=True, allow_nan=False).encode()


def restore_bank(data: bytes, target: MemoryBank) -> None:
    """Validate the entire snapshot before mutating the caller's bank."""
    if target.frozen:
        raise RuntimeError("Frozen memory")
    snap = _Snapshot.model_validate_json(data)
    if snap.encoder != ENCODER_VERSION or len(snap.items) > snap.capacity:
        raise ValueError("Incompatible memory snapshot")
    items = []
    for row in snap.items:
        vector = np.asarray(row.vector, dtype=np.float32)
        if not np.isclose(np.linalg.norm(vector.astype(np.float64)), 1.0, atol=1e-6):
            raise ValueError("Invalid memory norm")
        if row.status == MemoryStatus.VERIFIED and (
            not row.evidence_ids or row.outcome.get("verified_success") is not True
        ):
            raise ValueError("Missing verified evidence")
        items.append(MemoryItem(**row.model_dump(exclude={"vector"}), vector=vector))
    if len({it.id for it in items}) != len(items):
        raise ValueError("Duplicate memory ID")
    target.capacity = snap.capacity
    target.elapsed_ticks = snap.elapsed_ticks
    target.retrieval_limit = snap.retrieval_limit
    target.evictions = snap.evictions
    target.load_items(items)
