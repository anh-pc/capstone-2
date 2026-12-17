from __future__ import annotations

from typing import Any

import torch.nn as nn
from stable_baselines3 import PPO

from app.layers.schemas import SystemLayersConfig
from app.policy.builder import build_ppo_model
from app.policy.model_config import ModelInnerConfig
from app.simulation.env import CyberImmuneEnv
from app.simulation.topology import NetworkTopologyConfig


def _inspect_sequential(
    seq: nn.Module,
    branch: str,
    role: str,
) -> tuple[list[dict[str, Any]], int, int]:
    """
    Inspect layers of a Sequential or single Module.
    Returns (layer_rows, trainable_params, independent_formula_params).
    """
    rows: list[dict[str, Any]] = []
    trainable_sum = 0
    formula_sum = 0

    modules: list[tuple[str, nn.Module]] = (
        list(seq.named_children()) if isinstance(seq, nn.Sequential) else [("head", seq)]
    )

    for idx, (name, mod) in enumerate(modules):
        if isinstance(mod, nn.Linear):
            in_f = int(mod.in_features)
            out_f = int(mod.out_features)
            bias_terms = 1 if mod.bias is not None else 0
            formula_params = (in_f + bias_terms) * out_f
            actual_params = sum(p.numel() for p in mod.parameters() if p.requires_grad)
            trainable_sum += actual_params
            formula_sum += formula_params
            rows.append(
                {
                    "branch": branch,
                    "role": role,
                    "index": idx,
                    "name": name,
                    "type": "Linear",
                    "in_features": in_f,
                    "out_features": out_f,
                    "shape": f"{in_f} -> {out_f}",
                    "trainable_params": actual_params,
                    "formula_params": formula_params,
                    "formula_expr": f"({in_f} + {bias_terms}) * {out_f}",
                }
            )
        else:
            rows.append(
                {
                    "branch": branch,
                    "role": role,
                    "index": idx,
                    "name": name,
                    "type": mod.__class__.__name__,
                    "in_features": None,
                    "out_features": None,
                    "shape": "activation",
                    "trainable_params": 0,
                    "formula_params": 0,
                    "formula_expr": "0",
                }
            )
    return rows, trainable_sum, formula_sum


def inspect_ppo_model(model: PPO, model_cfg: ModelInnerConfig) -> dict[str, Any]:
    """
    Inspect a real instantiated SB3 PPO model using PyTorch modules and model.parameters() (AC09).
    Distinguishes hidden layers from output heads, computes independent formula per Linear layer,
    and verifies sum against torch model.parameters().
    """
    policy = model.policy
    obs_shape = list(model.observation_space.shape or [])
    input_dim = int(obs_shape[0]) if obs_shape else 0
    output_dim = int(getattr(model.action_space, "n", 0))

    actor_hidden_rows, actor_h_params, actor_h_formula = _inspect_sequential(
        policy.mlp_extractor.policy_net, branch="actor", role="hidden"
    )
    actor_out_rows, actor_o_params, actor_o_formula = _inspect_sequential(
        policy.action_net, branch="actor", role="output"
    )
    critic_hidden_rows, critic_h_params, critic_h_formula = _inspect_sequential(
        policy.mlp_extractor.value_net, branch="critic", role="hidden"
    )
    critic_out_rows, critic_o_params, critic_o_formula = _inspect_sequential(
        policy.value_net, branch="critic", role="output"
    )

    actor_total = actor_h_params + actor_o_params
    critic_total = critic_h_params + critic_o_params
    formula_total = actor_h_formula + actor_o_formula + critic_h_formula + critic_o_formula
    actual_total_params = sum(p.numel() for p in policy.parameters())
    actual_trainable_params = sum(p.numel() for p in policy.parameters() if p.requires_grad)

    first_param = next(policy.parameters(), None)
    actual_device = str(first_param.device) if first_param is not None else str(model.device)

    return {
        "algorithm": model_cfg.algorithm,
        "policy": model_cfg.policy,
        "device": actual_device,
        "activation": model_cfg.activation,
        "input_dim": input_dim,
        "output_dim": output_dim,
        "observation_space": {
            "type": model.observation_space.__class__.__name__,
            "shape": obs_shape,
            "dtype": str(model.observation_space.dtype),
        },
        "action_space": {
            "type": model.action_space.__class__.__name__,
            "n": output_dim,
        },
        "actor_hidden_config": list(model_cfg.actor_hidden),
        "critic_hidden_config": list(model_cfg.critic_hidden),
        "actor_layers": actor_hidden_rows + actor_out_rows,
        "critic_layers": critic_hidden_rows + critic_out_rows,
        "parameter_counts": {
            "actor_hidden": actor_h_params,
            "actor_output": actor_o_params,
            "actor_total": actor_total,
            "critic_hidden": critic_h_params,
            "critic_output": critic_o_params,
            "critic_total": critic_total,
            "formula_total": formula_total,
            "model_parameters_total": actual_total_params,
            "model_parameters_trainable": actual_trainable_params,
            "matches_formula": actual_trainable_params == formula_total,
        },
        "optimizer_config": {
            "learning_rate": model_cfg.learning_rate,
            "gamma": model_cfg.gamma,
            "n_steps": model_cfg.n_steps,
            "batch_size": model_cfg.batch_size,
            "n_epochs": model_cfg.n_epochs,
            "n_envs": model_cfg.n_envs,
            "total_timesteps": model_cfg.total_timesteps,
            "torch_threads": model_cfg.torch_threads,
            "seed": model_cfg.seed,
        },
    }


def preview_model_architecture(
    model_cfg: ModelInnerConfig,
    topology_cfg: NetworkTopologyConfig,
    layers_cfg: SystemLayersConfig,
) -> dict[str, Any]:
    """Instantiate a real untrained PPO model on CyberImmuneEnv and return full PyTorch inspection."""
    env = CyberImmuneEnv(topology_config=topology_cfg, layers_config=layers_cfg, split="train")
    try:
        model = build_ppo_model(model_cfg, env, verbose=0)
        return inspect_ppo_model(model, model_cfg)
    finally:
        env.close()
