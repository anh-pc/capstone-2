import json
from pathlib import Path

import numpy as np
import pytest

from app.domain.enums import ActionType
from app.experiments.runner import _load_default_configs
from app.memory.bank import MemoryBank
from app.memory.snapshot import encode_bank, restore_bank
from app.policy.builder import build_ppo_model
from app.policy.checkpoint import load_verified_checkpoint, save_checkpoint
from app.simulation.env import CyberImmuneEnv


def fixture_bank() -> MemoryBank:
    bank = MemoryBank(capacity=8)
    bank.elapsed_ticks = 95
    bank.retrieval_limit = 2
    bank.add_verified_experience(
        vector=[1, 2, 0, 0, 0, 0, 0, 0], approved_action=ActionType.RESTRICT_TEMP,
        evidence_ids=["e1"], outcome={"verified_success": True}, provenance={"tick": 85},
        expires_at_tick=100, memory_id="example",
    )
    return bank


def test_snapshot_validation_is_atomic() -> None:
    bank = fixture_bank()
    data = encode_bank(bank)
    invalid = json.loads(data)
    invalid["items"][0]["evidence_ids"] = []
    with pytest.raises(ValueError):
        restore_bank(json.dumps(invalid).encode(), bank)
    assert encode_bank(bank) == data
    bank.frozen = True
    with pytest.raises(RuntimeError):
        restore_bank(data, bank)


def test_model_and_memory_roundtrip_and_tamper(tmp_path: Path) -> None:
    topo, layers, cfg = _load_default_configs()
    bank = fixture_bank()
    env = CyberImmuneEnv(topology_config=topo, layers_config=layers, memory_bank=bank, split="train")
    try:
        model = build_ppo_model(cfg, env)
        meta = save_checkpoint(
            model_id="immune-test", model=model, model_cfg=cfg, seed=cfg.seed,
            use_memory=True, memory_bank=bank, checkpoints_root=tmp_path,
        )
        loaded = MemoryBank()
        restored, _ = load_verified_checkpoint(
            "immune-test", expected_checksum=meta["checksum"], restore_memory=loaded,
            checkpoints_root=tmp_path,
        )
        assert encode_bank(loaded) == encode_bank(bank)
        assert loaded.items[0] is not bank.items[0]
        query = bank.items[0].vector
        assert loaded.query(query, current_tick=100).matches
        assert not loaded.query(query, current_tick=101).matches
        obs, _ = env.reset(seed=42)
        np.testing.assert_array_equal(
            model.predict(obs, deterministic=True)[0], restored.predict(obs, deterministic=True)[0],
        )
        sidecar = tmp_path / "immune-test" / "memory.json"
        sidecar.write_bytes(sidecar.read_bytes() + b" ")
        with pytest.raises(ValueError, match="Memory checksum"):
            load_verified_checkpoint("immune-test", checkpoints_root=tmp_path)
    finally:
        env.close()
