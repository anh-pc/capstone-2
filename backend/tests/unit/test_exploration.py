from pathlib import Path

import pytest

from app.experiments.reward_memory import run_experiment
from app.policy.model_config import ModelInnerConfig


@pytest.mark.parametrize("invalid", [-0.1, float("nan"), float("inf"), 1.1])
def test_invalid_entropy(invalid: float) -> None:
    with pytest.raises(ValueError):
        ModelInnerConfig(ent_coef=invalid)


def test_entropy_reaches_ppo_and_repeat_metric_resets_between_episodes(tmp_path: Path) -> None:
    result = run_experiment(tmp_path / "entropy", [42], 256, 3, variant="entropy", entropy=0.02)
    assert result["training"]["new"] == result["training"]["old"]
    assert result["model_configs"]["new"] == {**result["model_configs"]["old"], "ent_coef": 0.02}
    for name, rows in result["rows"].items():
        row = rows[0]
        if name != "A":
            assert row["ent_coef"] == (0.02 if name.startswith("new") else 0.0)
        counts = row["diagnostics"]
        assert counts["proposal_transitions"] == row["total_ticks"] - 3
        assert row["repeat_rate"] == pytest.approx(
            counts["repeated_proposals"] / counts["proposal_transitions"], abs=0.0001,
        )
