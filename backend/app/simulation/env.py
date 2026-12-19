from __future__ import annotations

from typing import Any

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from app.defense.reward import RewardWeights
from app.defense.rules import BlueProposal
from app.domain.enums import ACTION_ORDER, DecisionSource
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MEMORY_BLOCK_DIM, MemoryBank
from app.simulation.engine import SimulationEngine
from app.simulation.splits import EpisodeManifest, episode_seed
from app.simulation.state import MAX_ASSET_SLOTS
from app.simulation.topology import NetworkTopologyConfig


class CyberImmuneEnv(gym.Env[np.ndarray, Any]):
    """
    Gymnasium-compliant RL environment for Blue defense policy training & evaluation (AC12).
    - Deterministic given seed, config, and action sequence.
    - Never reads wall-clock time.
    - Observation space: Box(0.0, 1.0, shape=(96,), dtype=float32)
    - Action space: Discrete(MAX_ASSET_SLOTS * 5 = 40)
    """

    metadata = {"render_modes": []}

    def __init__(
        self,
        topology_config: NetworkTopologyConfig,
        layers_config: SystemLayersConfig,
        *,
        split: str = "train",
        memory_bank: MemoryBank | None = None,
        mask_memory: bool = False,
        reward_weights: RewardWeights | None = None,
        record_verified_memory: bool = True,
        default_seed: int = 42,
        manifest: EpisodeManifest | None = None,
        condition: str = "",
        scenario_block: int | None = None,
    ) -> None:
        super().__init__()
        self.topology_config = topology_config
        self.layers_config = layers_config
        self.split = split
        self.mask_memory = mask_memory
        self.reward_weights = reward_weights or RewardWeights()
        self.record_verified_memory = record_verified_memory
        self.memory_bank = memory_bank if memory_bank is not None else MemoryBank(frozen=False)
        self.manifest = manifest
        self.condition = condition
        self.scenario_block = scenario_block
        self._default_seed = default_seed
        self._episode_num = 0

        obs_dim = MAX_ASSET_SLOTS * 9 + 2 + MEMORY_BLOCK_DIM
        self.observation_space = spaces.Box(
            low=0.0,
            high=1.0,
            shape=(obs_dim,),
            dtype=np.float32,
        )
        self.action_space = spaces.Discrete(MAX_ASSET_SLOTS * len(ACTION_ORDER))

        self.engine = SimulationEngine(
            topology_config=topology_config,
            layers_config=layers_config,
            seed=default_seed,
            split=split,
            memory_bank=self.memory_bank,
            reward_weights=self.reward_weights,
            use_simulated_approver=True,
            episode=1,
        )

    def reset(
        self,
        *,
        seed: int | None = None,
        options: dict[str, Any] | None = None,
    ) -> tuple[np.ndarray, dict[str, Any]]:
        super().reset(seed=seed)
        if seed is not None:
            self._episode_num = 1
            ep_seed = int(seed)
        else:
            self._episode_num += 1
            ep_seed = self._default_seed + self._episode_num
        if self.manifest is not None:
            block = self.scenario_block if self.scenario_block is not None else self.manifest.seeds.index(self._default_seed)
            ep_seed = episode_seed(self.split, block, self._episode_num - 1)
        obs = self.engine.reset(seed=ep_seed, episode=self._episode_num)
        if self.mask_memory:
            obs = self.engine.build_observation(mask_memory=True)
        obs = np.clip(obs, 0.0, 1.0).astype(np.float32)
        info = {
            "seed": ep_seed,
            "episode_index": self._episode_num,
            "availability": self.engine.current_availability()["availability"],
            "memory_masked": self.mask_memory,
        }
        return obs, info

    def step(self, action: Any) -> tuple[np.ndarray, float, bool, bool, dict[str, Any]]:
        act_int = int(action)
        asset_id, act_enum = self.engine.decode_gym_action(act_int)
        invalid_penalty = 0.0
        if asset_id is None:
            # Padding asset slot -> safe no-op with small penalty
            asset_id = self.engine.topology.asset_ids[0]
            act_enum = ACTION_ORDER[0]  # MONITOR
            invalid_penalty = 0.15

        proposal = BlueProposal(
            asset_id=asset_id,
            action=act_enum,
            confidence=1.0,
            source=DecisionSource.PPO,
            reason=f"Chính sách RL đề xuất {act_enum.value} trên {asset_id}",
        )
        out = self.engine.step(
            override_proposal=proposal,
            invalid_slot_penalty=invalid_penalty,
            mask_memory_in_obs=self.mask_memory,
            record_verified_memory=self.record_verified_memory and (not self.mask_memory),
        )
        if self.manifest is not None:
            self.manifest.record(
                self.split, self.engine.seed, self._default_seed, self.condition, out.events,
                terminated=out.terminated, truncated=out.truncated,
            )
        obs = np.clip(out.observation, 0.0, 1.0).astype(np.float32)
        info: dict[str, Any] = {
            "tick": out.tick,
            "episode_index": out.episode,
            "reward_breakdown": out.reward.to_dict(),
            "availability": out.availability_info["availability"],
            "tick_metrics": out.incident_metrics_tick,
            "terminated_reason": "critical_asset_breach" if out.terminated else None,
        }
        return obs, float(out.reward.clipped_total), out.terminated, out.truncated, info
