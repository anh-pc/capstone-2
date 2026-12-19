import pytest

from app.policy.model_config import ModelInnerConfig


@pytest.mark.parametrize(("budget", "steps", "batch"), [
    (257, 272, 16), (300, 304, 16), (320, 320, 64), (336, 336, 16), (512, 512, 64),
])
def test_job_seed_and_short_rollout(budget: int, steps: int, batch: int) -> None:
    cfg = ModelInnerConfig(n_steps=512, batch_size=64, seed=42)
    actual = cfg.for_job(seed=17, total_timesteps=budget)
    assert (actual.n_steps, actual.batch_size) == (steps, batch)
    assert actual.seed == 17 and actual.total_timesteps == budget
    assert cfg.seed == 42 and cfg.n_steps == 512
