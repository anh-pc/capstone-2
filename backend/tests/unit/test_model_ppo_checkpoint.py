from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from app.layers.schemas import SystemLayersConfig
from app.policy.builder import build_ppo_model
from app.policy.checkpoint import load_verified_checkpoint, save_checkpoint
from app.policy.inspector import preview_model_architecture
from app.policy.model_config import MODEL_PRESETS, ModelInnerConfig
from app.policy.training_worker import verify_deterministic_reload
from app.settings import CONFIGS_ROOT
from app.simulation.env import CyberImmuneEnv
from app.simulation.topology import NetworkTopologyConfig


def _load_defaults() -> tuple[NetworkTopologyConfig, SystemLayersConfig]:
    with (CONFIGS_ROOT / "network" / "default.yaml").open("r", encoding="utf-8") as fh:
        topo = NetworkTopologyConfig.model_validate(yaml.safe_load(fh))
    with (CONFIGS_ROOT / "layers" / "default.yaml").open("r", encoding="utf-8") as fh:
        layers = SystemLayersConfig.model_validate(yaml.safe_load(fh))
    return topo, layers


def test_model_config_validation_rules() -> None:
    """AC08: Validate hidden layers 1..4, neurons 8..256, lr>0, 0<gamma<=1, batch_size>1 & divides rollout."""
    # Valid asymmetric branches
    cfg = ModelInnerConfig(actor_hidden=[128, 64, 32], critic_hidden=[64, 64], activation="ReLU")
    assert cfg.actor_hidden == [128, 64, 32]
    assert cfg.critic_hidden == [64, 64]

    # Too many layers (>4)
    with pytest.raises(ValidationError):
        ModelInnerConfig(actor_hidden=[32, 32, 32, 32, 32])

    # Neurons out of range (<8 or >256)
    with pytest.raises(ValidationError):
        ModelInnerConfig(actor_hidden=[4])
    with pytest.raises(ValidationError):
        ModelInnerConfig(critic_hidden=[512])

    # Disallowed activation (no eval / dynamic import)
    with pytest.raises(ValidationError):
        ModelInnerConfig(activation="GELU")  # type: ignore[arg-type]

    # Invalid hyperparameters
    with pytest.raises(ValidationError):
        ModelInnerConfig(learning_rate=0.0)
    with pytest.raises(ValidationError):
        ModelInnerConfig(gamma=1.2)
    with pytest.raises(ValidationError):
        ModelInnerConfig(batch_size=1)
    with pytest.raises(ValidationError):
        ModelInnerConfig(n_steps=256, batch_size=50)  # 256 % 50 != 0


def test_model_preview_small_vs_base_and_independent_actor_critic() -> None:
    """AC09: Small vs Base real PyTorch param counts match independent (in+1)*out formula; changing actor preserves critic."""
    topo, layers = _load_defaults()

    small_cfg = ModelInnerConfig(**MODEL_PRESETS["Small"])
    base_cfg = ModelInnerConfig(**MODEL_PRESETS["Base"])
    asym_cfg = ModelInnerConfig(actor_hidden=[128, 64, 32], critic_hidden=[64, 64])

    p_small = preview_model_architecture(small_cfg, topo, layers)
    p_base = preview_model_architecture(base_cfg, topo, layers)
    p_asym = preview_model_architecture(asym_cfg, topo, layers)

    assert p_small["input_dim"] == 96
    assert p_small["output_dim"] == 40
    assert p_small["device"] == "cpu"

    for p in (p_small, p_base, p_asym):
        pc = p["parameter_counts"]
        assert pc["matches_formula"] is True
        assert pc["model_parameters_trainable"] == pc["formula_total"]

        # Independently verify every Linear layer's (in_features + 1) * out_features
        manual_sum = 0
        for layer in p["actor_layers"] + p["critic_layers"]:
            if layer["type"] == "Linear":
                expected = (layer["in_features"] + 1) * layer["out_features"]
                assert layer["trainable_params"] == expected
                manual_sum += expected
        assert manual_sum == pc["model_parameters_trainable"]

    # Small [32,32] has strictly fewer trainable parameters than Base [64,64]
    assert p_small["parameter_counts"]["model_parameters_trainable"] < p_base["parameter_counts"]["model_parameters_trainable"]

    # Changing ONLY actor ([64,64] -> [128,64,32]) leaves critic shapes & param count identical!
    base_critic_shapes = [r["shape"] for r in p_base["critic_layers"]]
    asym_critic_shapes = [r["shape"] for r in p_asym["critic_layers"]]
    assert base_critic_shapes == asym_critic_shapes
    assert p_base["parameter_counts"]["critic_total"] == p_asym["parameter_counts"]["critic_total"]
    assert p_base["parameter_counts"]["actor_total"] != p_asym["parameter_counts"]["actor_total"]


def test_checkpoint_save_reload_determinism_and_security(tmp_path: Path) -> None:
    """AC10: Save with metadata+checksum, deterministic reload, reject path traversal & tampering."""
    topo, layers = _load_defaults()
    layers.l1_simulation.max_ticks = 10
    env = CyberImmuneEnv(topology_config=topo, layers_config=layers, split="train")
    cfg = ModelInnerConfig(actor_hidden=[32, 32], critic_hidden=[32, 32], n_steps=64, batch_size=32, n_epochs=2, total_timesteps=256)
    model = build_ppo_model(cfg, env)
    model.learn(total_timesteps=64, progress_bar=False)
    env.close()

    ckpt_root = tmp_path / "checkpoints"
    meta = save_checkpoint(
        model_id="test-ppo-smoke-01",
        model=model,
        model_cfg=cfg,
        seed=42,
        use_memory=True,
        checkpoints_root=ckpt_root,
    )
    assert meta["checksum"]
    assert meta["feature_schema_hash"]
    assert "torch" in meta["library_versions"]

    # Reload produces identical deterministic predictions on fixture
    identical, before_preds, after_preds = verify_deterministic_reload(
        "test-ppo-smoke-01", model, topo, layers, checkpoints_root=ckpt_root
    )
    assert identical is True
    assert before_preds == after_preds

    # Reject path traversal / arbitrary path
    with pytest.raises(ValueError):
        load_verified_checkpoint("../outside-evil", checkpoints_root=ckpt_root)
    with pytest.raises(ValueError):
        load_verified_checkpoint("C:/Windows/System32", checkpoints_root=ckpt_root)

    # Reject incompatible feature_schema_hash
    meta_path = ckpt_root / "test-ppo-smoke-01" / "metadata.json"
    bad_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    bad_meta["feature_schema_hash"] = "0000000000000000"
    meta_path.write_text(json.dumps(bad_meta), encoding="utf-8")
    with pytest.raises(ValueError, match="feature_schema_hash"):
        load_verified_checkpoint("test-ppo-smoke-01", checkpoints_root=ckpt_root)
