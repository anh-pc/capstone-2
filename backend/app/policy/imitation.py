"""Optional actor initialization using observable simulated training states only."""

from typing import Any

import numpy as np
import torch
from stable_baselines3 import PPO

from app.defense.signals import SignalPolicy
from app.simulation.engine import SimulationEngine
from app.simulation.env import CyberImmuneEnv
from app.simulation.splits import episode_seed


def imitate_rank(model: PPO, env: CyberImmuneEnv) -> None:
    if env.split != "train":
        raise ValueError("Imitation requires the training split")
    teacher = SignalPolicy(ranked=True)
    observations, actions = [], []
    block = env.manifest.seeds.index(env._default_seed) if env.manifest else env._default_seed % 100
    for episode in range(40):
        seed = episode_seed("train", 800 + block, episode)
        engine = SimulationEngine(
            topology_config=env.topology_config,
            layers_config=env.layers_config,
            split="train",
            seed=seed,
            episode=episode + 1,
            use_simulated_approver=True,
        )
        while True:
            obs = engine.build_observation(mask_memory=True)
            index, _ = teacher.predict(obs)
            observations.append(obs)
            actions.append(index)
            asset, action = engine.decode_gym_action(index)
            if asset is None:
                raise ValueError("Teacher selected padding")
            from app.defense.rules import BlueProposal
            from app.domain.enums import DecisionSource

            out = engine.step(
                override_proposal=BlueProposal(asset, action, 1.0, DecisionSource.RULES, "Rank"),
                record_verified_memory=False,
            )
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
    x = torch.as_tensor(np.stack(observations), dtype=torch.float32)
    y = torch.tensor(actions, dtype=torch.long)
    policy: Any = model.policy
    optimizer = torch.optim.Adam(policy.parameters(), lr=0.003)
    generator = torch.Generator().manual_seed(env._default_seed)
    for _ in range(35):
        for ids in torch.randperm(len(actions), generator=generator).split(128):
            loss = -policy.get_distribution(x[ids]).log_prob(y[ids]).mean()
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
    optimizer.zero_grad()
