from __future__ import annotations

import gymnasium as gym
import torch
import torch.nn as nn
from stable_baselines3 import PPO

from app.policy.model_config import ModelInnerConfig

ACTIVATION_MAP: dict[str, type[nn.Module]] = {
    "Tanh": nn.Tanh,
    "ReLU": nn.ReLU,
}


def resolve_activation(name: str) -> type[nn.Module]:
    if name not in ACTIVATION_MAP:
        raise ValueError(f"Hàm kích hoạt không nằm trong danh sách cho phép: {name}")
    return ACTIVATION_MAP[name]


def build_ppo_model(
    model_cfg: ModelInnerConfig,
    env: gym.Env,
    *,
    verbose: int = 0,
) -> PPO:
    """
    Build a real Stable-Baselines3 PPO model on CPU using allowlisted activation
    and separate pi/vf net_arch branches (AC08, AC09).
    """
    torch.set_num_threads(model_cfg.torch_threads)
    activation_cls = resolve_activation(model_cfg.activation)

    policy_kwargs = {
        "net_arch": {
            "pi": list(model_cfg.actor_hidden),
            "vf": list(model_cfg.critic_hidden),
        },
        "activation_fn": activation_cls,
    }

    return PPO(
        policy=model_cfg.policy,
        env=env,
        learning_rate=model_cfg.learning_rate,
        n_steps=model_cfg.n_steps,
        batch_size=model_cfg.batch_size,
        n_epochs=model_cfg.n_epochs,
        gamma=model_cfg.gamma,
        ent_coef=model_cfg.ent_coef,
        seed=model_cfg.seed,
        device="cpu",
        policy_kwargs=policy_kwargs,
        verbose=verbose,
    )
