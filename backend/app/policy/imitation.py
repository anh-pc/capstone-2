"""Optional actor+critic initialization using observable simulated training states only."""

from collections.abc import Callable
from typing import Any

import numpy as np
import torch
from stable_baselines3 import PPO

from app.defense.rules import BlueProposal
from app.defense.signals import SignalPolicy
from app.domain.enums import DecisionSource
from app.memory.bank import MemoryBank
from app.simulation.engine import SimulationEngine
from app.simulation.env import CyberImmuneEnv
from app.simulation.splits import episode_seed


def imitate_rank(
    model: PPO,
    env: CyberImmuneEnv,
    *,
    should_stop: Callable[[], bool] | None = None,
    recover: bool = False,
) -> None:
    if env.split != "train":
        raise ValueError("Imitation requires the training split")
    teacher = SignalPolicy(ranked=True, recover=recover)
    observations: list[np.ndarray] = []
    actions: list[int] = []
    returns_list: list[float] = []
    gamma = float(getattr(model, "gamma", 0.99))
    use_mem = not env.mask_memory

    if env.manifest and env._default_seed in env.manifest.seeds:
        block = env.manifest.seeds.index(env._default_seed) % 200
    else:
        block = abs(int(env._default_seed)) % 100

    # Scratch bank calibrates actor memory slots (74..95) without mutating env.memory_bank
    scratch_bank = MemoryBank(frozen=False) if use_mem else MemoryBank(frozen=True)

    for episode in range(40):
        if should_stop is not None and should_stop():
            return
        seed = episode_seed("train", 800 + block, episode)
        engine = SimulationEngine(
            topology_config=env.topology_config,
            layers_config=env.layers_config,
            split="train",
            seed=seed,
            episode=episode + 1,
            memory_bank=scratch_bank,
            reward_weights=env.reward_weights,
            use_simulated_approver=True,
        )
        ep_rewards: list[float] = []
        while True:
            obs = engine.build_observation(mask_memory=env.mask_memory)
            index, _ = teacher.predict(obs)
            observations.append(obs)
            actions.append(index)
            asset, action = engine.decode_gym_action(index)
            if asset is None:
                raise ValueError("Teacher selected padding")

            out = engine.step(
                override_proposal=BlueProposal(asset, action, 1.0, DecisionSource.RULES, "Rank"),
                mask_memory_in_obs=env.mask_memory,
                record_verified_memory=use_mem,
            )
            ep_rewards.append(float(out.reward.clipped_total))
            if env.manifest:
                env.manifest.record(
                    "train",
                    seed,
                    env._default_seed,
                    env.condition + "-teacher",
                    out.events,
                    terminated=out.terminated,
                    truncated=out.truncated,
                )
            if out.terminated or out.truncated:
                break

        running = 0.0
        ep_returns = [0.0] * len(ep_rewards)
        for idx in range(len(ep_rewards) - 1, -1, -1):
            running = ep_rewards[idx] + gamma * running
            ep_returns[idx] = running
        returns_list.extend(ep_returns)

    if not observations:
        return

    x = torch.as_tensor(np.stack(observations), dtype=torch.float32)
    y = torch.tensor(actions, dtype=torch.long)
    returns_t = torch.tensor(returns_list, dtype=torch.float32)
    policy: Any = model.policy
    optimizer = torch.optim.Adam(policy.parameters(), lr=0.003)
    generator = torch.Generator().manual_seed(env._default_seed)
    policy.set_training_mode(True)
    try:
        for _ in range(35):
            if should_stop is not None and should_stop():
                return
            for ids in torch.randperm(len(actions), generator=generator).split(128):
                actor_loss = -policy.get_distribution(x[ids]).log_prob(y[ids]).mean()
                value_pred = policy.predict_values(x[ids]).squeeze(-1)
                critic_loss = 0.5 * torch.nn.functional.mse_loss(value_pred, returns_t[ids])
                loss = actor_loss + 0.1 * critic_loss
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
    finally:
        optimizer.zero_grad()
        policy.set_training_mode(False)
