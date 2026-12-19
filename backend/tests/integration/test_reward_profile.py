from pathlib import Path
from typing import Any

import pytest

from app.defense.reward import RewardBreakdown, compute_step_reward
from app.experiments import runner
from app.simulation import engine


def test_profile_reward_reaches_every_train_and_evaluation_tick(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile = runner._load_profile("smoke")
    profile["reward_weights"]["w_fp"] = 1.37
    monkeypatch.setattr(runner, "_load_profile", lambda _: profile)
    calls = 0

    def checked(**kwargs: Any) -> RewardBreakdown:
        nonlocal calls
        calls += 1
        assert kwargs["weights"].w_fp == 1.37
        return compute_step_reward(**kwargs)

    monkeypatch.setattr(engine, "compute_step_reward", checked)
    result = runner.run_abc_suite(
        output_root=tmp_path, train_timesteps_override=256, eval_episodes_override=1,
    )
    assert calls > 2 * 256
    assert result["reward_weights"]["w_fp"] == 1.37
