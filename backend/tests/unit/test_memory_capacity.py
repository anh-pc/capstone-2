import pytest

from app.domain.enums import ActionType
from app.memory.bank import MemoryBank


def add(bank: MemoryBank, index: int, evidence: str, expires: int | None = None) -> None:
    bank.add_verified_experience(
        vector=[float(i == index) for i in range(8)], approved_action=ActionType.RESTRICT_TEMP,
        evidence_ids=[evidence], outcome={"verified_success": True}, provenance={},
        expires_at_tick=expires, memory_id=evidence,
    )


def test_capacity_prefers_live_support_then_newer_evidence() -> None:
    bank = MemoryBank(capacity=2)
    add(bank, 0, "first")
    add(bank, 0, "again")
    add(bank, 1, "second")
    add(bank, 2, "third")
    assert [it.id for it in bank.items] == ["first", "third"]
    assert bank.evictions == 1
    bank.revoke("first")
    add(bank, 3, "fourth")
    assert [it.id for it in bank.items] == ["third", "fourth"]
    with pytest.raises(ValueError):
        MemoryBank(capacity=0)


def test_low_support_candidate_cannot_displace_stronger_memory() -> None:
    bank = MemoryBank(capacity=1)
    add(bank, 0, "first")
    add(bank, 0, "again")
    _, status = bank.add_verified_experience(
        vector=[0.0, 1.0], approved_action=ActionType.RESTRICT_TEMP,
        evidence_ids=["new"], outcome={"verified_success": True}, provenance={},
    )
    assert status == "not_retained"
    assert bank.items[0].id == "first"


def test_clock_does_not_rewind_and_expired_support_loses_priority() -> None:
    bank = MemoryBank(capacity=2)
    add(bank, 0, "old", 10)
    add(bank, 0, "again", 10)
    add(bank, 1, "live")
    bank.elapsed_ticks = 11
    assert not bank.query(bank.items[0].vector, current_tick=0).matches
    add(bank, 2, "new")
    assert [it.id for it in bank.items] == ["live", "new"]
    bank.frozen = True
    with pytest.raises(RuntimeError):
        bank.load_items([])
