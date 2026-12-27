from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.defense.reward import RewardWeights
from app.defense.rules import BlueProposal, propose_rules_action
from app.domain.enums import ActionType, DecisionSource
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MEMORY_BLOCK_DIM, MemoryBank
from app.simulation.engine import SimulationEngine
from app.simulation.splits import EpisodeManifest, episode_end_reason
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
    proposed_action: ActionType | None = None
    executions: list[tuple[str, ActionType]] | None = None
    outcome: str | None = None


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
        defensive = (ActionType.FLAG, ActionType.RESTRICT_TEMP, ActionType.ISOLATE_LOGICAL)
        proposed = unexecuted = 0
        outcomes: Counter[str] = Counter()
        proposals: Counter[str] = Counter()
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

            positives = (
                {aid for aid, action in t.executions if action in defensive}
                if t.executions is not None else ({t.action_asset} if t.action in defensive else set())
            )
            if t.proposed_action is not None:
                proposals[t.proposed_action.value] += 1
            if t.proposed_action in defensive:
                proposed += 1
                outcomes[t.outcome or "unknown"] += 1
                if (t.outcome != "executed" if t.outcome else t.action != t.proposed_action):
                    unexecuted += 1
            for aid in t.asset_ids:
                pred_pos = aid in positives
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
            "diagnostics": {
                "no_predicted_positives": tp + fp == 0,
                "no_actual_positives": tp + fn == 0,
                "defensive_proposals": proposed,
                "defensive_outcomes": dict(outcomes),
                "proposals": dict(proposals),
                "changed_defensive_actions": unexecuted,
                "uncontained_incidents": missed,
            },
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


def _ppo_choice(engine: SimulationEngine, model: Any, obs: np.ndarray) -> tuple[str, ActionType, float]:
    index, _ = model.predict(obs, deterministic=True)
    asset, action = engine.decode_gym_action(int(index))
    if asset is None:
        return engine.topology.asset_ids[0], ActionType.MONITOR, 0.15
    return asset, action, 0.0


@dataclass
class ProposalComparison:
    ticks: int = 0
    changed: int = 0
    hits: int = 0
    changed_on_hit: int = 0

    def record(self, *, changed: bool, hit: bool) -> None:
        self.ticks += 1
        self.changed += int(changed)
        self.hits += int(hit)
        self.changed_on_hit += int(hit and changed)

    def summary(self) -> dict[str, int | float | None]:
        return {
            "ticks": self.ticks,
            "changed": self.changed,
            "change_rate": _safe_div(self.changed, self.ticks),
            "hits": self.hits,
            "changed_on_hit": self.changed_on_hit,
            "change_rate_on_hit": _safe_div(self.changed_on_hit, self.hits),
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
    compare_memory: bool = False,
    manifest: EpisodeManifest | None = None,
    training_seed: int = 0,
    condition: str = "",
    reward_weights: RewardWeights | None = None,
    max_ticks_override: int | None = None,
    collect_l7_diagnostics: bool = False,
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

    if compare_memory and (mode != "ppo" or ppo_model is None or not eff_layers.l4_memory.enabled):
        raise ValueError("Same-state comparison requires PPO with memory enabled")
    comparisons = {"all": ProposalComparison(), "repeated_anomaly": ProposalComparison()}
    family_comparisons: dict[str, ProposalComparison] = {}
    defensive_actions = {ActionType.FLAG, ActionType.RESTRICT_TEMP, ActionType.ISOLATE_LOGICAL}
    disruptive_actions = {ActionType.RESTRICT_TEMP, ActionType.ISOLATE_LOGICAL}
    service_assets: set[str] = set()
    for svc in topology_config.l7_services:
        service_assets.add(svc.entry_asset_id)
        for dep in svc.dependencies:
            service_assets.add(dep.source)
            service_assets.add(dep.target)
    transition_counts: Counter[str] = Counter()
    action_shifts: Counter[str] = Counter()

    bank = memory_bank if memory_bank is not None else MemoryBank(frozen=True)
    prev_frozen = bank.frozen
    bank.frozen = True  # Strictly freeze memory during evaluation (AC33)

    repeated = transitions = 0
    peak_eligible = limited_ticks = 0
    rewards: Counter[str] = Counter()
    endings: list[dict[str, Any]] = []
    acc = EvaluationAccumulator()
    per_family_counts: dict[str, dict[str, int]] = {}
    l7_total_ticks = 0
    l7_service_cap_sum: dict[str, float] = {svc.id: 0.0 for svc in topology_config.l7_services}
    l7_service_down: Counter[str] = Counter()
    l7_service_degraded: Counter[str] = Counter()
    l7_asset_unhealthy: Counter[str] = Counter()
    l7_asset_restricted: Counter[str] = Counter()
    l7_asset_isolated: Counter[str] = Counter()
    l7_key_assets = tuple(
        aid for aid in ("db-01", "api-01", "file-01", "web-01", "siem-01")
        if aid in {a.id for a in topology_config.assets}
    )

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
            previous: tuple[str, ActionType] | None = None
            ep_reward = 0.0

            while True:
                t0 = time.perf_counter()
                if mode == "ppo" and ppo_model is not None:
                    asset_id, act_enum, invalid_pen = _ppo_choice(engine, ppo_model, obs)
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

                # Compare adjacent proposals within an episode, before approval or fallback actions.
                current = (proposal.asset_id, proposal.action)
                if previous is not None:
                    transitions += 1
                    repeated += int(current == previous)
                previous = current

                # Compare before approval, outside the latency timer. Never step the masked proposal.
                changed = False
                alt_asset: str | None = None
                alt_action: ActionType | None = None
                if compare_memory:
                    masked = obs.copy()
                    masked[-MEMORY_BLOCK_DIM:] = 0
                    alt_asset, alt_action, _ = _ppo_choice(engine, ppo_model, masked)
                    changed = (proposal.asset_id, proposal.action) != (alt_asset, alt_action)

                out = engine.step(
                    override_proposal=proposal,
                    invalid_slot_penalty=invalid_pen,
                    mask_memory_in_obs=mask_memory,
                    record_verified_memory=False,
                )
                if manifest is not None:
                    manifest.record(
                        split, ep_seed, training_seed, condition, out.events,
                        terminated=out.terminated, truncated=out.truncated,
                    )
                obs = out.observation
                ep_reward += out.reward.clipped_total

                rewards.update(vars(out.reward))
                tm = out.incident_metrics_tick
                if collect_l7_diagnostics:
                    l7_total_ticks += 1
                    for sid, sinfo in (out.availability_info.get("services") or {}).items():
                        l7_service_cap_sum[sid] = l7_service_cap_sum.get(sid, 0.0) + float(sinfo["capacity"])
                        if sinfo["status"] == "down":
                            l7_service_down[sid] += 1
                        elif sinfo["status"] == "degraded":
                            l7_service_degraded[sid] += 1
                    for aid in l7_key_assets:
                        snap_a = out.assets_snapshot.get(aid)
                        if snap_a is not None:
                            if float(snap_a["health"]) < 0.5:
                                l7_asset_unhealthy[aid] += 1
                            if snap_a["is_restricted"]:
                                l7_asset_restricted[aid] += 1
                            if snap_a["is_isolated"]:
                                l7_asset_isolated[aid] += 1
                peak_eligible = max(peak_eligible, tm["eligible_memories"])
                if bank.retrieval_limit is not None and tm["eligible_memories"] > bank.retrieval_limit:
                    limited_ticks += 1
                if compare_memory:
                    hit = bool(tm["memory_hit"])
                    comparisons["all"].record(changed=changed, hit=hit)
                    # Only the evaluator sees the family, after both predictions.
                    if any(gt.family == "repeated_anomaly" for gt in out.ground_truths):
                        comparisons["repeated_anomaly"].record(changed=changed, hit=hit)

                    active_set = set(tm["active_malicious_assets"])
                    active_fams = sorted({gt.family for gt in out.ground_truths if gt.malicious})
                    if not active_fams:
                        family_comparisons.setdefault("benign_only", ProposalComparison()).record(
                            changed=changed, hit=hit
                        )
                    else:
                        for fam_name in active_fams:
                            family_comparisons.setdefault(fam_name, ProposalComparison()).record(
                                changed=changed, hit=hit
                            )

                    transition_counts["total_ticks"] += 1
                    if changed and alt_action is not None and alt_asset is not None:
                        transition_counts["total_changed"] += 1
                        if hit:
                            transition_counts["changed_on_hit"] += 1
                        else:
                            transition_counts["changed_without_hit"] += 1
                        action_shifts[f"{alt_action.value}->{proposal.action.value}"] += 1

                        unmasked_hit_mal = proposal.action in defensive_actions and proposal.asset_id in active_set
                        masked_hit_mal = alt_action in defensive_actions and alt_asset in active_set
                        if unmasked_hit_mal and not masked_hit_mal:
                            transition_counts["helpful_target_hit"] += 1
                        elif masked_hit_mal and not unmasked_hit_mal:
                            transition_counts["missed_target_caused"] += 1

                        unmasked_fp = proposal.action in defensive_actions and proposal.asset_id not in active_set
                        masked_fp = alt_action in defensive_actions and alt_asset not in active_set
                        if unmasked_fp and not masked_fp:
                            transition_counts["false_alarm_introduced"] += 1
                        elif masked_fp and not unmasked_fp:
                            transition_counts["false_alarm_prevented"] += 1

                        unmasked_disrupt = proposal.action in disruptive_actions
                        masked_disrupt = alt_action in disruptive_actions
                        if unmasked_disrupt and not masked_disrupt:
                            transition_counts["disruption_escalated"] += 1
                            if proposal.asset_id in service_assets:
                                transition_counts["disruption_escalated_on_service_asset"] += 1
                        elif masked_disrupt and not unmasked_disrupt:
                            transition_counts["disruption_reduced"] += 1
                acc.ticks.append(
                    TickObservationEval(
                        executions=[(aid, ActionType(act)) for aid, act in tm["executions"]],
                        outcome=tm["proposal_outcome"],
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
                        proposed_action=ActionType(tm['proposed_action']),
                    )
                )

                if out.terminated or out.truncated:
                    endings.append({
                        "seed": int(ep_seed),
                        "ticks": engine.tick,
                        "reward": ep_reward,
                        "unresolved": sum(i.active for i in engine.incidents.values()),
                        "reason": episode_end_reason(out.terminated, out.truncated),
                    })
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
    result["repeat_rate"] = _safe_div(repeated, transitions)
    result["diagnostics"].update(repeated_proposals=repeated, proposal_transitions=transitions)
    result["peak_eligible"] = peak_eligible
    result["limited_ticks"] = limited_ticks
    result["reward_per_tick"] = {k: _safe_div(v, len(acc.ticks)) for k, v in rewards.items()}
    result['episode_endings'] = endings
    by_end: dict[str, Any] = {}
    for reason in ("critical_compromise", "max_ticks"):
        group = [e for e in endings if e["reason"] == reason]
        ticks = sum(e["ticks"] for e in group)
        by_end[reason] = {
            "episodes": len(group), "ticks": ticks, "unresolved": sum(e["unresolved"] for e in group),
            "reward_per_tick": _safe_div(sum(e["reward"] for e in group), ticks),
        }
    result["by_end"] = by_end
    if compare_memory:
        result["same_state_memory"] = {k: v.summary() for k, v in comparisons.items()}
        effect_keys = (
            "total_ticks",
            "total_changed",
            "changed_on_hit",
            "changed_without_hit",
            "helpful_target_hit",
            "missed_target_caused",
            "false_alarm_introduced",
            "false_alarm_prevented",
            "disruption_escalated",
            "disruption_escalated_on_service_asset",
            "disruption_reduced",
        )
        result["memory_effect_breakdown"] = {
            "by_family": {k: v.summary() for k, v in sorted(family_comparisons.items())},
            "transition_effects": {
                **{k: int(transition_counts[k]) for k in effect_keys},
                "action_shifts": dict(action_shifts.most_common(10)),
            },
        }
    result["per_family_containment"] = {
        fam: {
            "total": counts["total"],
            "contained": counts["contained"],
            "detected": counts["detected"],
            "containment_rate": _safe_div(counts["contained"], counts["total"]),
        }
        for fam, counts in sorted(per_family_counts.items())
    }
    if collect_l7_diagnostics:
        denom = max(1, l7_total_ticks)
        result["l7_availability_causes"] = {
            "total_ticks": l7_total_ticks,
            "services": {
                svc.id: {
                    "weight": svc.weight,
                    "mean_capacity": round(l7_service_cap_sum.get(svc.id, 0.0) / denom, 4),
                    "down_rate": round(l7_service_down[svc.id] / denom, 4),
                    "degraded_rate": round(l7_service_degraded[svc.id] / denom, 4),
                }
                for svc in topology_config.l7_services
            },
            "key_assets": {
                aid: {
                    "unhealthy_rate": round(l7_asset_unhealthy[aid] / denom, 4),
                    "restricted_rate": round(l7_asset_restricted[aid] / denom, 4),
                    "isolated_rate": round(l7_asset_isolated[aid] / denom, 4),
                }
                for aid in l7_key_assets
            },
        }
    return result
