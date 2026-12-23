import numpy as np
import pytest
from pydantic import ValidationError

from app.defense.signals import SignalPolicy
from app.domain.enums import ACTION_ORDER, ActionType
from app.domain.schemas import RunCreateRequest
from app.memory.bank import MemoryBank
from app.policy.model_config import ModelInnerConfig


def test_selective_needs_agreement_and_respects_mask():
    obs = np.zeros(96)
    obs[8] = 1
    obs[0] = obs[2] = 0.35
    policy = SignalPolicy(ranked=True, selective=True)
    monitor = ACTION_ORDER.index(ActionType.MONITOR)
    restrict = ACTION_ORDER.index(ActionType.RESTRICT_TEMP)
    obs[95] = obs[92] = obs[74] = obs[75 + restrict] = 1
    assert policy.predict(obs)[0] == monitor
    obs[93] = obs[80] = obs[81 + restrict] = 1
    assert policy.predict(obs)[0] == restrict
    obs[81 + restrict] = 0
    obs[81 + monitor] = 1
    assert policy.predict(obs)[0] == monitor
    obs[74:] = 0
    assert policy.predict(obs)[0] == monitor


@pytest.mark.parametrize("availability", [None, 0.74, True, float("nan"), 1.1, "0.9"])
def test_memory_filter_does_not_destroy_evidence(availability):
    bank = MemoryBank()
    vector = np.ones(8)
    item, _ = bank.add_verified_experience(
        vector=vector,
        approved_action=ActionType.RESTRICT_TEMP,
        evidence_ids=["event"],
        outcome={"verified_success": True, "contained": True, "availability": availability},
        provenance={},
    )
    assert bank.query(vector).matches
    bank.selective = True
    assert not bank.query(vector).matches
    assert len(bank.items) == 1
    item.outcome["availability"] = 0.75
    assert bank.query(vector).matches
    item.outcome["contained"] = False
    assert not bank.query(vector).matches


def test_strategy_and_imitation_config():
    assert RunCreateRequest().strategy == "active"
    with pytest.raises(ValidationError):
        RunCreateRequest.model_validate({"strategy": "arbitrary"})
    assert not ModelInnerConfig().imitate_rank
    assert ModelInnerConfig(imitate_rank=True).for_job(seed=42, total_timesteps=1024).imitate_rank
