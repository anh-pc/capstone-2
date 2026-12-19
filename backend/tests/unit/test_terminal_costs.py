from dataclasses import replace
from pathlib import Path

import pytest

from app.defense.reward import RewardWeights, compute_step_reward
from app.domain.enums import ActionType
from app.experiments.reward_memory import run_experiment
from app.experiments.runner import _load_default_configs
from app.simulation.env import CyberImmuneEnv
from app.simulation.state import IncidentState


@pytest.mark.parametrize("breach", [True, False])
def test_charge_only_at_end_and_only_open_incidents(breach: bool) -> None:
    topo, layers, _ = _load_default_configs()
    env = CyberImmuneEnv(
        topology_config=topo, layers_config=layers, split="train",
        reward_weights=RewardWeights(w_unresolved=0.5, w_early_loss=3.0),
    )
    try:
        env.reset(seed=42)
        eng = env.engine
        asset = next(a for a in eng.assets.values() if a.criticality.value == "critical")
        monitor = eng.encode_gym_action(asset.asset_id, ActionType.MONITOR)
        eng.incidents["open"] = IncidentState("open", asset.asset_id, "test", 0)
        eng.incidents["done"] = IncidentState("done", asset.asset_id, "test", 0, active=False)
        _, _, _, _, info = env.step(monitor)
        assert info["reward_breakdown"]["unresolved"] == 0
        assert info["reward_breakdown"]["early_loss"] == 0
        if breach:
            asset.compromise_level = 3
        else:
            eng.tick = layers.l1_simulation.max_ticks - 1
        _, _, terminated, truncated, info = env.step(monitor)
        assert (terminated, truncated) == (breach, not breach)
        parts = info["reward_breakdown"]
        assert parts["unresolved"] == -0.5 * sum(i.active for i in eng.incidents.values())
        expected = -3 * (1 - 2 / layers.l1_simulation.max_ticks) if breach else 0
        assert parts["early_loss"] == pytest.approx(expected, abs=0.0001)
    finally:
        env.close()


def test_terminal_penalty_clips_and_defaults_remain_compatible() -> None:
    def score(weights: RewardWeights) -> float:
        return compute_step_reward(
            contained_incidents=0, escalations=0, actions_on_benign=0, availability=1,
            executed_actions=[], unresolved_at_end=30, lost_horizon_fraction=0.5, weights=weights,
        ).clipped_total

    assert score(RewardWeights()) == 0
    assert score(replace(RewardWeights(), w_unresolved=0.5)) == -10


def test_terminal_experiment_scores_both_arms_identically(tmp_path: Path) -> None:
    report = run_experiment(tmp_path / "terminal", [42], 256, 2, variant="terminal")
    assert report["training"]["old"] == report["scoring"]
    assert report["training"]["new"]["w_unresolved"] == 0.5
    for rows in report["rows"].values():
        assert sum(g["ticks"] for g in rows[0]["by_end"].values()) == rows[0]["total_ticks"]
        assert rows[0]["reward_per_tick"]["unresolved"] == 0
