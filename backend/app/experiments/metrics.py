from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.defense.reward import RewardWeights
from app.defense.rules import BlueProposal, propose_rules_action
from app.domain.enums import ActionType, DecisionSource
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MemoryBank
from app.simulation.engine import SimulationEngine
from app.simulation.topology import NetworkTopologyConfig


def _safe_div(num: float, den: float) -> float | None:
    if den == 0:
        return None
    return round(num / den, 4)


@dataclass
class TickObservationEval:
    tick: int
    asset_ids: list[str]
    active_malicious_assets: set[str]
    action_asset: str | None
    action: ActionType
    availability: float
    memory_hit: bool
    requires_approval: bool
    action_cost: float
    inference_ms: float = 0.0


@dataclass
class IncidentEvalRecord:
    incident_id: str
    family: str
    start_tick: int
    detected_tick: int | None
    contained_tick: int | None
    recovered_tick: int | None
    episode_end_tick: int


@dataclass
class EvaluationAccumulator:
    ticks: list[TickObservationEval] = field(default_factory=list)
    incidents: list[IncidentEvalRecord] = field(default_factory=list)
    episodes_completed: int = 0
    total_reward: float = 0.0

    def compute(self, incident_window_ticks: int = 10) -> dict[str, Any]:
        """
        Compute thesis-grade evaluation metrics (AC34).
        Unit: (asset, tick).
          - Predicted positive: asset received non-MONITOR action (FLAG/RESTRICT_TEMP/ISOLATE_LOGICAL) at tick.
          - Actual positive: asset had an active malicious incident at tick.
        Zero denominators return None (displayed as 'N/A').
        Simulation ticks (TTD/TTR) are strictly separated from wall-clock inference latency (ms).
        """
        tp = fp = tn = fn = 0
        availabilities: list[float] = []
        mem_hits = 0
        approvals = 0
        total_cost = 0.0
        latencies_ms: list[float] = []

        for t in self.ticks:
            availabilities.append(t.availability)
            if t.memory_hit:
                mem_hits += 1
            if t.requires_approval:
                approvals += 1
            total_cost += t.action_cost
            latencies_ms.append(t.inference_ms)

            is_defensive_act = t.action in (
                ActionType.FLAG,
                ActionType.RESTRICT_TEMP,
                ActionType.ISOLATE_LOGICAL,
            )
            for aid in t.asset_ids:
                pred_pos = is_defensive_act and (t.action_asset == aid)
                act_pos = aid in t.active_malicious_assets
                if pred_pos and act_pos:
                    tp += 1
                elif pred_pos and not act_pos:
                    fp += 1
                elif not pred_pos and act_pos:
                    fn += 1
                else:
                    tn += 1

        precision = _safe_div(tp, tp + fp)
        recall = _safe_div(tp, tp + fn)
        f1 = (
            _safe_div(2.0 * precision * recall, precision + recall)
            if precision is not None and recall is not None and (precision + recall) > 0
            else (0.0 if (precision is not None and recall is not None) else None)
        )
        fpr = _safe_div(fp, fp + tn)

        ttd_values: list[int] = []
        ttr_values: list[int] = []
        undetected = 0
        unrecovered = 0
        missed = 0

        for inc in self.incidents:
            if inc.detected_tick is not None and (inc.detected_tick - inc.start_tick) <= incident_window_ticks:
                ttd_values.append(max(0, inc.detected_tick - inc.start_tick))
            else:
                undetected += 1
            if inc.contained_tick is None:
                missed += 1
            if inc.recovered_tick is not None:
                ttr_values.append(max(0, inc.recovered_tick - inc.start_tick))
            else:
                unrecovered += 1

        total_inc = len(self.incidents)
        total_ticks = len(self.ticks)

        p50_ms = round(float(np.percentile(latencies_ms, 50)), 4) if latencies_ms else None
        p95_ms = round(float(np.percentile(latencies_ms, 95)), 4) if latencies_ms else None

        return {
            "evaluation_unit": "(asset, tick)",
            "incident_window_ticks": incident_window_ticks,
            "episodes_completed": self.episodes_completed,
            "total_ticks": total_ticks,
            "total_incidents": total_inc,
            "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "fpr": fpr,
            "mean_ttd_ticks": round(float(np.mean(ttd_values)), 4) if ttd_values else None,
            "mean_ttr_ticks": round(float(np.mean(ttr_values)), 4) if ttr_values else None,
            "undetected_incidents_censored": undetected,
            "unrecovered_incidents_censored": unrecovered,
            "miss_rate": _safe_div(missed, total_inc),
            "mean_availability": round(float(np.mean(availabilities)), 4) if availabilities else 0.0,
            "memory_hit_rate": _safe_div(mem_hits, total_ticks),
            "approval_required_rate": _safe_div(approvals, total_ticks),
            "resource_cost": round(total_cost, 4),
            "mean_episode_reward": _safe_div(self.total_reward, self.episodes_completed),
            "inference_latency_p50_ms": p50_ms,
            "inference_latency_p95_ms": p95_ms,
        }


def evaluate_policy_on_episodes(
    *,
    topology_config: NetworkTopologyConfig,
    layers_config: SystemLayersConfig,
    split: str,
    episode_seeds: list[int],
    mode: str,  # "rules" | "ppo"
    ppo_model: Any | None = None,
    memory_bank: MemoryBank | None = None,
    mask_memory: bool = False,
    reward_weights: RewardWeights | None = None,
    max_ticks_override: int | None = None,
) -> dict[str, Any]:
    """
    Evaluate a frozen policy + frozen memory bank over a fixed list of episode seeds (AC32, AC33, AC34).
    Never writes back into memory_bank during evaluation.
    """
    eff_layers = layers_config.model_copy(deep=True)
    if max_ticks_override is not None:
        eff_layers.l1_simulation.max_ticks = max_ticks_override
    if mask_memory:
        eff_layers.l4_memory.enabled = False

    bank = memory_bank if memory_bank is not None else MemoryBank(frozen=True)
    prev_frozen = bank.frozen
    bank.frozen = True  # Strictly freeze memory during evaluation (AC33)

    acc = EvaluationAccumulator()
    per_family_counts: dict[str, dict[str, int]] = {}

    try:
        for ep_idx, ep_seed in enumerate(episode_seeds, start=1):
            engine = SimulationEngine(
                topology_config=topology_config,
                layers_config=eff_layers,
                seed=int(ep_seed),
                split=split,
                memory_bank=bank,
                reward_weights=reward_weights or RewardWeights(),
                use_simulated_approver=True,
                episode=ep_idx,
            )
            obs = engine.build_observation(mask_memory=mask_memory)
            ep_reward = 0.0

            while True:
                t0 = time.perf_counter()
                if mode == "ppo" and ppo_model is not None:
                    action_int, _ = ppo_model.predict(obs, deterministic=True)
                    asset_id, act_enum = engine.decode_gym_action(int(action_int))
                    invalid_pen = 0.0
                    if asset_id is None:
                        asset_id = engine.topology.asset_ids[0]
                        act_enum = ActionType.MONITOR
                        invalid_pen = 0.15
                    proposal = BlueProposal(
                        asset_id=asset_id,
                        action=act_enum,
                        confidence=1.0,
                        source=DecisionSource.PPO,
                        reason=f"PPO đề xuất {act_enum.value} trên {asset_id}",
                    )
                else:
                    invalid_pen = 0.0
                    proposal = propose_rules_action(
                        assets=engine.assets,
                        tick=engine.tick,
                        detection_threshold=eff_layers.l3_detection.threshold,
                        memory_result=None if mask_memory else engine._last_memory_result,
                        focus_asset_id=engine._last_events[0].asset_id if engine._last_events else None,
                    )
                inf_ms = (time.perf_counter() - t0) * 1000.0

                out = engine.step(
                    override_proposal=proposal,
                    invalid_slot_penalty=invalid_pen,
                    mask_memory_in_obs=mask_memory,
                    record_verified_memory=False,
                )
                obs = out.observation
                ep_reward += out.reward.clipped_total

                tm = out.incident_metrics_tick
                acc.ticks.append(
                    TickObservationEval(
                        tick=out.tick,
                        asset_ids=engine.topology.asset_ids,
                        active_malicious_assets=set(tm["active_malicious_assets"]),
                        action_asset=tm["executed_action_asset"],
                        action=ActionType(tm["executed_action"]),
                        availability=float(tm["availability"]),
                        memory_hit=bool(tm["memory_hit"]),
                        requires_approval=bool(tm["requires_approval"]),
                        action_cost=float(tm["action_cost"]),
                        inference_ms=inf_ms,
                    )
                )

                if out.terminated or out.truncated:
                    break

            acc.episodes_completed += 1
            acc.total_reward += ep_reward
            for inc in engine.incidents.values():
                acc.incidents.append(
                    IncidentEvalRecord(
                        incident_id=inc.incident_id,
                        family=inc.family,
                        start_tick=inc.start_tick,
                        detected_tick=inc.detected_tick,
                        contained_tick=inc.contained_tick,
                        recovered_tick=inc.recovered_tick,
                        episode_end_tick=engine.tick,
                    )
                )
                fam_bucket = per_family_counts.setdefault(inc.family, {"total": 0, "contained": 0, "detected": 0})
                fam_bucket["total"] += 1
                if inc.contained_tick is not None:
                    fam_bucket["contained"] += 1
                if inc.detected_tick is not None:
                    fam_bucket["detected"] += 1
    finally:
        bank.frozen = prev_frozen

    result = acc.compute()
    result["per_family_containment"] = {
        fam: {
            "total": counts["total"],
            "contained": counts["contained"],
            "detected": counts["detected"],
            "containment_rate": _safe_div(counts["contained"], counts["total"]),
        }
        for fam, counts in sorted(per_family_counts.items())
    }
    return result
