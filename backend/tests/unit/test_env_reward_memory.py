from __future__ import annotations

from dataclasses import asdict, replace

import numpy as np
import pytest
import yaml
from gymnasium.utils.env_checker import check_env as gym_check_env
from stable_baselines3.common.env_checker import check_env as sb3_check_env

from app.ai.redaction import redact_and_minimize_payload
from app.defense.rules import BlueProposal
from app.domain.enums import ActionType, DecisionSource
from app.experiments.metrics import (
    EvaluationAccumulator,
    IncidentEvalRecord,
    ProposalComparison,
    TickObservationEval,
    evaluate_policy_on_episodes,
)
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MEMORY_BLOCK_DIM, MemoryBank
from app.memory.encoder import encode_asset_vector, encode_raw_features, get_feature_schema
from app.settings import CONFIGS_ROOT
from app.simulation.catalog import RedSyntheticGenerator
from app.simulation.engine import SimulationEngine
from app.simulation.env import CyberImmuneEnv
from app.simulation.splits import build_split_manifest
from app.simulation.topology import NetworkTopologyConfig


def _load_defaults() -> tuple[NetworkTopologyConfig, SystemLayersConfig]:
    with (CONFIGS_ROOT / "network" / "default.yaml").open("r", encoding="utf-8") as fh:
        topo = NetworkTopologyConfig.model_validate(yaml.safe_load(fh))
    with (CONFIGS_ROOT / "layers" / "default.yaml").open("r", encoding="utf-8") as fh:
        layers = SystemLayersConfig.model_validate(yaml.safe_load(fh))
    return topo, layers


def test_gymnasium_and_sb3_env_checker_and_determinism() -> None:
    """AC12: Passes both Gymnasium and SB3 env_checker and is strictly deterministic."""
    topo, layers = _load_defaults()
    layers.l1_simulation.max_ticks = 12
    env = CyberImmuneEnv(topology_config=topo, layers_config=layers, split="train")
    gym_check_env(env, skip_render_check=True)
    sb3_check_env(env, warn=True)
    env.close()

    # Determinism check: identical seed + actions => identical obs, rewards, dones
    e1 = CyberImmuneEnv(topology_config=topo, layers_config=layers, split="train")
    e2 = CyberImmuneEnv(topology_config=topo, layers_config=layers, split="train")
    o1, _ = e1.reset(seed=123)
    o2, _ = e2.reset(seed=123)
    assert np.allclose(o1, o2)

    actions = [0, 5, 11, 17, 2, 12, 0, 6, 10, 4, 0, 1]
    for a in actions:
        s1 = e1.step(a)
        s2 = e2.step(a)
        assert np.allclose(s1[0], s2[0])
        assert s1[1] == pytest.approx(s2[1])
        assert s1[2] == s2[2] and s1[3] == s2[3]
        if s1[2] or s1[3]:
            break
    e1.close()
    e2.close()


def test_ground_truth_separation_and_split_manifest_zero_overlap() -> None:
    """AC13 & AC33: Ground truth never leaks into feature schema or AI prompts; zero split hash overlap."""
    schema = get_feature_schema()
    all_feat_names = set(schema["per_asset_features"]) | set(schema["global_features"])  # type: ignore[arg-type]
    for forbidden in ("malicious", "ground_truth", "compromise_level", "incident_id"):
        assert forbidden not in all_feat_names

    sanitized, _ = redact_and_minimize_payload(
        {
            "asset_id": "db-01",
            "ip": "10.10.30.11",
            "ground_truth": {"malicious": True, "incident_id": "inc-1"},
            "compromise_level": 2,
            "summary": "Event from 10.10.30.11",
        }
    )
    assert "ground_truth" not in sanitized
    assert "compromise_level" not in sanitized
    assert "10.10.30.11" not in str(sanitized)

    manifest = build_split_manifest(base_seed=42, episodes_per_split=15)
    assert manifest["overlap_check"]["passed"] is True
    assert manifest["overlap_check"]["overlapping_hashes"] == []
    assert "novel_burst" not in manifest["splits"]["train"]["families"]
    assert "novel_burst" in manifest["splits"]["test_novel"]["families"]


def test_same_state_memory_counts_and_missing_denominators() -> None:
    counts = ProposalComparison()
    assert counts.summary()["change_rate"] is None
    counts.record(changed=True, hit=False)
    assert counts.summary()["change_rate_on_hit"] is None
    counts.record(changed=False, hit=True)
    counts.record(changed=True, hit=True)
    assert counts.summary() == {
        "ticks": 3, "changed": 2, "change_rate": 0.6667,
        "hits": 2, "changed_on_hit": 1, "change_rate_on_hit": 0.5,
    }


def test_same_state_memory_only_masks_features_without_second_step() -> None:
    topo, layers = _load_defaults()
    bank = MemoryBank()
    inputs: list[np.ndarray] = []

    class FlagSensitivePolicy:
        def predict(self, obs: np.ndarray, deterministic: bool) -> tuple[int, None]:
            assert deterministic
            inputs.append(obs.copy())
            return (1 if obs[-1] else 0), None

    def run(compare: bool) -> dict:
        return evaluate_policy_on_episodes(
            topology_config=topo, layers_config=layers, split="test_known_variant",
            episode_seeds=[300101, 300102], mode="ppo", ppo_model=FlagSensitivePolicy(),
            memory_bank=bank, max_ticks_override=40, compare_memory=compare,
        )

    original = run(False)
    assert "same_state_memory" not in original
    inputs.clear()
    measured = run(True)
    assert not bank.frozen
    assert len(inputs) == 2 * original["total_ticks"]
    for seen, masked in zip(inputs[::2], inputs[1::2], strict=True):
        np.testing.assert_array_equal(seen[:-MEMORY_BLOCK_DIM], masked[:-MEMORY_BLOCK_DIM])
        assert np.all(masked[-MEMORY_BLOCK_DIM:] == 0)
    groups = measured.pop("same_state_memory")
    assert groups["all"]["changed"] == original["total_ticks"]
    assert groups["all"]["change_rate_on_hit"] is None
    assert 0 < groups["repeated_anomaly"]["ticks"] < original["total_ticks"]
    for key in original:
        if not key.startswith("inference_latency_"):
            assert measured[key] == original[key]


def test_reward_isolate_everything_scores_lower_than_rules_baseline() -> None:
    """AC16: Blindly isolating every asset scores strictly lower than reasonable rules defense."""
    topo, layers = _load_defaults()
    layers.l1_simulation.max_ticks = 25

    total_rules = 0.0
    total_isolate_all = 0.0

    for seed in (10, 20, 30):
        eng_rules = SimulationEngine(topo, layers, seed=seed, split="validation", use_simulated_approver=True)
        eng_iso = SimulationEngine(topo, layers, seed=seed, split="validation", use_simulated_approver=True)
        # Allow the "isolate everything" baseline to actually execute all isolations so we test the reward penalty
        eng_iso.sim_approver.anomaly_threshold = 0.0

        for t in range(25):
            out_r = eng_rules.step()
            total_rules += out_r.reward.clipped_total

            target_id = topo.assets[t % len(topo.assets)].id
            iso_prop = BlueProposal(target_id, ActionType.ISOLATE_LOGICAL, 1.0, DecisionSource.RULES, "isolate all")
            out_i = eng_iso.step(override_proposal=iso_prop)
            total_isolate_all += out_i.reward.clipped_total

            if out_r.terminated or out_r.truncated:
                break

    assert total_isolate_all < total_rules


def test_memory_lifecycle_dedup_conflict_expiry_revocation_and_masking() -> None:
    """AC17 & AC18: Full immune memory invariants and fixed-size feature block masking."""
    bank = MemoryBank()

    # Reject empty, zero, NaN, and unverified records
    with pytest.raises(ValueError):
        bank.add_verified_experience(
            vector=[], approved_action=ActionType.FLAG, evidence_ids=[], outcome={"verified_success": True}, provenance={}
        )
    with pytest.raises(ValueError):
        bank.add_verified_experience(
            vector=[0.0] * 8, approved_action=ActionType.FLAG, evidence_ids=[], outcome={"verified_success": True}, provenance={}
        )
    with pytest.raises(ValueError):
        bank.add_verified_experience(
            vector=[float("nan")] * 8, approved_action=ActionType.FLAG, evidence_ids=[], outcome={"verified_success": True}, provenance={}
        )
    with pytest.raises(ValueError):
        bank.add_verified_experience(
            vector=[1.0, 0.0], approved_action=ActionType.FLAG, evidence_ids=[], outcome={"verified_success": False}, provenance={}
        )

    v1 = encode_raw_features(anomaly_score=0.85, event_rate=0.6, priv_anomaly=0.8, error_rate=0.35)
    item1, res1 = bank.add_verified_experience(
        vector=v1, approved_action=ActionType.RESTRICT_TEMP, evidence_ids=["e1"],
        outcome={"verified_success": True}, provenance={"run": 1}, expires_at_tick=100,
    )
    assert res1 == "added"

    # Dedup >= 0.999 with same action increments support_count
    item_dup, res_dup = bank.add_verified_experience(
        vector=v1, approved_action=ActionType.RESTRICT_TEMP, evidence_ids=["e2"],
        outcome={"verified_success": True}, provenance={"run": 2}, expires_at_tick=120,
    )
    assert res_dup == "deduplicated"
    assert item_dup.id == item1.id
    assert item_dup.support_count == 2

    # Fixed 22-dim feature block: enabled vs disabled on same fixture
    q_on = bank.query(v1, enabled=True, top_k=3, min_similarity=0.72, current_tick=50)
    q_off = bank.query(v1, enabled=False, top_k=3, min_similarity=0.72, current_tick=50)
    assert q_on.feature_block.shape == (MEMORY_BLOCK_DIM,)
    assert q_off.feature_block.shape == (MEMORY_BLOCK_DIM,)
    assert np.all(q_off.feature_block == 0.0)
    assert q_on.feature_block[-1] == 1.0  # memory_enabled flag
    assert q_on.feature_block[18] == 1.0  # slot 0 hit_mask

    # Expiration filters out record
    q_expired = bank.query(v1, enabled=True, top_k=3, min_similarity=0.72, current_tick=250)
    assert q_expired.matches == []
    assert q_expired.message == "Không đủ tương đồng"

    # Conflict >= 0.95 with DIFFERENT action marks both conflicted and excludes from retrieval
    _, res_conflict = bank.add_verified_experience(
        vector=v1, approved_action=ActionType.ISOLATE_LOGICAL, evidence_ids=["e3"],
        outcome={"verified_success": True}, provenance={"run": 3},
    )
    assert res_conflict == "conflicted"
    q_after_conflict = bank.query(v1, enabled=True, top_k=3, min_similarity=0.72, current_tick=50)
    assert q_after_conflict.matches == []

    # Revocation and frozen check
    v2 = encode_raw_features(anomaly_score=0.4, event_rate=0.9, priv_anomaly=0.1, error_rate=0.7)
    item2, _ = bank.add_verified_experience(
        vector=v2, approved_action=ActionType.FLAG, evidence_ids=["e4"],
        outcome={"verified_success": True}, provenance={"run": 4},
    )
    assert len(bank.query(v2, enabled=True, min_similarity=0.7).matches) == 1
    bank.revoke(item2.id)
    assert bank.query(v2, enabled=True, min_similarity=0.7).matches == []

    bank.frozen = True
    with pytest.raises(RuntimeError):
        bank.add_verified_experience(
            vector=v2, approved_action=ActionType.FLAG, evidence_ids=[], outcome={"verified_success": True}, provenance={}
        )


def test_metrics_hand_computed_fixture_and_zero_denominator_na() -> None:
    """AC34: Hand-computed confusion matrix, P/R/F1/FPR, TTD/TTR, censored counts, and zero-den -> None."""
    acc = EvaluationAccumulator(episodes_completed=1, total_reward=3.5)
    assets = ["a1", "a2"]
    # Tick 0: a1 is malicious, Blue flags a1 -> TP=1, TN=1
    acc.ticks.append(TickObservationEval(0, assets, {"a1"}, "a1", ActionType.FLAG, 1.0, True, False, 0.1, 0.5))
    # Tick 1: none malicious, Blue restricts a2 -> FP=1, TN=1
    acc.ticks.append(TickObservationEval(1, assets, set(), "a2", ActionType.RESTRICT_TEMP, 0.8, False, True, 0.4, 1.5))
    # Tick 2: a1 malicious, Blue monitors -> FN=1, TN=1
    acc.ticks.append(TickObservationEval(2, assets, {"a1"}, "a1", ActionType.MONITOR, 0.9, False, False, 0.0, 1.0))

    acc.incidents.append(IncidentEvalRecord("inc1", "privilege_drift", 0, detected_tick=1, contained_tick=2, recovered_tick=4, episode_end_tick=10))
    acc.incidents.append(IncidentEvalRecord("inc2", "novel_burst", 2, detected_tick=None, contained_tick=None, recovered_tick=None, episode_end_tick=10))

    res = acc.compute(incident_window_ticks=5)
    # TP=1, FP=1, FN=1, TN=3
    assert res["confusion_matrix"] == {"tp": 1, "fp": 1, "tn": 3, "fn": 1}
    assert res["precision"] == pytest.approx(0.5)
    assert res["recall"] == pytest.approx(0.5)
    assert res["f1"] == pytest.approx(0.5)
    assert res["fpr"] == pytest.approx(1 / 4)
    assert res["mean_ttd_ticks"] == pytest.approx(1.0)
    assert res["mean_ttr_ticks"] == pytest.approx(4.0)
    assert res["undetected_incidents_censored"] == 1
    assert res["unrecovered_incidents_censored"] == 1
    assert res["miss_rate"] == pytest.approx(0.5)
    assert res["memory_hit_rate"] == pytest.approx(1 / 3, abs=1e-4)
    assert res["approval_required_rate"] == pytest.approx(1 / 3, abs=1e-4)

    # Empty accumulator: zero denominators yield None (rendered as N/A)
    empty = EvaluationAccumulator().compute()
    assert empty["precision"] is None
    assert empty["recall"] is None
    assert empty["f1"] is None
    assert empty["miss_rate"] is None


def test_observations_memory_and_ai_independent_of_hidden_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    topo, layers = _load_defaults()
    generator = RedSyntheticGenerator(123, [a.id for a in topo.assets])
    events, truths = generator.sample_tick_events(0)
    seen = []
    for malicious in (True, False):
        truth = replace(truths[0], malicious=malicious, family="secret" if malicious else "other",
                        incident_id="hidden" if malicious else None)

        def emit(self, tick, episode, events_per_tick, current=truth):
            return events, [current]

        monkeypatch.setattr(RedSyntheticGenerator, "sample_tick_events", emit)
        engine = SimulationEngine(topo, layers, seed=123, split="train")
        asset = max(engine.assets.values(), key=lambda a: a.anomaly_score)
        safe, _ = redact_and_minimize_payload({
            "event": asdict(events[0]), "ground_truth": asdict(truth), "family": truth.family,
            "features": asset.public_snapshot(0),
        })
        seen.append((engine.build_observation(), encode_asset_vector(asset, 0), safe))
    np.testing.assert_array_equal(seen[0][0], seen[1][0])
    np.testing.assert_array_equal(seen[0][1], seen[1][1])
    assert seen[0][2] == seen[1][2]
    assert "ground_truth" not in seen[0][2] and "family" not in seen[0][2]


def test_missing_f1_diagnostics() -> None:
    tick = TickObservationEval(
        0, ["a"], {"a"}, None, ActionType.MONITOR, 1.0, False, True, 0.0, proposed_action=ActionType.FLAG
    )
    acc = EvaluationAccumulator(ticks=[tick])
    result = acc.compute()
    assert result["f1"] is None
    assert result["diagnostics"] == {
        "no_predicted_positives": True,
        "no_actual_positives": False,
        "defensive_proposals": 1,
        "changed_defensive_actions": 1,
        "defensive_outcomes": {"unknown": 1},
        "proposals": {ActionType.FLAG.value: 1},
        "uncontained_incidents": 0,
    }
    tick.action = ActionType.FLAG
    tick.action_asset = "a"
    tick.active_malicious_assets.clear()
    result = acc.compute()
    assert result["f1"] is None
    assert result["diagnostics"]["no_actual_positives"]
    assert not result["diagnostics"]["no_predicted_positives"]
    assert result["diagnostics"]["changed_defensive_actions"] == 0
    tick.active_malicious_assets.add("a")
    assert acc.compute()["f1"] == 1.0


def test_delayed_actions_count_once_per_actual_asset() -> None:
    tick = TickObservationEval(
        1, ["a", "b", "c"], {"b"}, "a", ActionType.FLAG, 1.0, False, True, 0.0,
        proposed_action=ActionType.FLAG, outcome="deferred",
        executions=[("b", ActionType.FLAG), ("b", ActionType.RESTRICT_TEMP), ("c", ActionType.FLAG)],
    )
    result = EvaluationAccumulator(ticks=[tick]).compute()
    assert result["confusion_matrix"] == {"tp": 1, "fp": 1, "tn": 1, "fn": 0}
    assert result["diagnostics"]["defensive_outcomes"] == {"deferred": 1}
    assert result["diagnostics"]["changed_defensive_actions"] == 1


def test_cooldown_penalty_is_opt_in() -> None:
    from app.defense.reward import RewardWeights, compute_step_reward

    def score(weight: float, skipped: bool) -> float:
        return compute_step_reward(
            contained_incidents=0, escalations=0, actions_on_benign=0, availability=1,
            executed_actions=[], cooldown_skipped=skipped, weights=RewardWeights(cooldown_penalty=weight),
        ).clipped_total

    assert score(0, True) == score(0.15, False) == 0
    assert score(0.15, True) == -0.15
