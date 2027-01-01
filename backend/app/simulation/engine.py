from __future__ import annotations

import contextlib
import uuid
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.defense.control import ControlOutcome, SimulatedApprover, evaluate_control_policy
from app.defense.response import ResponseResult, execute_simulated_response
from app.defense.reward import RewardBreakdown, RewardWeights, compute_step_reward
from app.defense.rules import BlueProposal, propose_rules_action
from app.domain.enums import (
    ACTION_COST,
    ACTION_ORDER,
    CRITICALITY_NORM,
    ActionType,
    ControlDecision,
)
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MEMORY_BLOCK_DIM, MemoryBank, MemoryQueryResult
from app.memory.encoder import ENCODER_VERSION, encode_asset_vector
from app.simulation.catalog import RedSyntheticGenerator
from app.simulation.state import (
    MAX_ASSET_SLOTS,
    AssetRuntimeState,
    GroundTruthRecord,
    IncidentState,
    SyntheticEvent,
)
from app.simulation.topology import NetworkTopologyConfig, TopologyGraph
from app.telemetry.collector import NormalizedRecord, TelemetryCollector
from app.telemetry.detector import AnomalyDetector, DetectionScore

_ACTION_INDEX: dict[ActionType, int] = {act: idx for idx, act in enumerate(ACTION_ORDER)}


def _clamp01(val: float) -> float:
    if val <= 0.0:
        return 0.0
    if val >= 1.0:
        return 1.0
    return float(val)


@dataclass
class PendingSimApproval:
    execute_at_tick: int
    asset_id: str
    action: ActionType
    approved: bool
    reason: str
    evidence_ids: list[str]
    query_vector: np.ndarray


@dataclass
class SimulationStepOutput:
    tick: int
    episode: int
    trace_id: str
    events: list[SyntheticEvent]
    ground_truths: list[GroundTruthRecord]
    normalized_records: list[NormalizedRecord]
    detections: list[DetectionScore]
    memory_result: MemoryQueryResult
    proposal: BlueProposal
    control: ControlOutcome
    response: ResponseResult | None
    availability_info: dict[str, Any]
    reward: RewardBreakdown
    terminated: bool
    truncated: bool
    observation: np.ndarray
    assets_snapshot: dict[str, dict[str, Any]]
    incident_metrics_tick: dict[str, Any]


class SimulationEngine:
    """
    Deterministic simulation engine shared by interactive runs, Gymnasium Env, and experiments (AC12).
    NEVER reads wall-clock time inside simulation logic.
    """

    def __init__(
        self,
        topology_config: NetworkTopologyConfig,
        layers_config: SystemLayersConfig,
        *,
        seed: int = 42,
        split: str = "mixed",
        memory_bank: MemoryBank | None = None,
        reward_weights: RewardWeights | None = None,
        use_simulated_approver: bool = False,
        episode: int = 1,
    ) -> None:
        self.topology_config = topology_config
        self.topology = TopologyGraph(topology_config)
        self._asset_index: dict[str, int] = {aid: idx for idx, aid in enumerate(self.topology.asset_ids)}
        self.layers_config = layers_config
        self.seed = seed
        self.split = split
        self.reward_weights = reward_weights or RewardWeights()
        self.use_simulated_approver = use_simulated_approver
        self.sim_approver = SimulatedApprover(anomaly_threshold=0.58, delay_ticks=0)
        self.memory_bank = memory_bank if memory_bank is not None else MemoryBank(frozen=False)
        self._memory_offset = self.memory_bank.elapsed_ticks
        self.episode = episode

        self.collector = TelemetryCollector(layers_config.l2_telemetry)
        self.detector = AnomalyDetector(layers_config.l3_detection)
        self.red = RedSyntheticGenerator(
            seed=seed,
            asset_ids=self.topology.asset_ids,
            split=split,
            max_ticks=layers_config.l1_simulation.max_ticks,
        )

        self.tick: int = 0
        self.assets: dict[str, AssetRuntimeState] = {}
        self.incidents: dict[str, IncidentState] = {}
        self._pending_sim_approvals: list[PendingSimApproval] = []
        self._last_memory_result = MemoryQueryResult(
            enabled=layers_config.l4_memory.enabled,
            matches=[],
            message="Không đủ tương đồng",
            best_similarity=0.0,
            feature_block=np.zeros(MEMORY_BLOCK_DIM, dtype=np.float32),
        )
        self._last_events: list[SyntheticEvent] = []
        self._last_truths: list[GroundTruthRecord] = []
        self._last_records: list[NormalizedRecord] = []
        self._last_detections: list[DetectionScore] = []
        self.reset(seed=seed, episode=episode)

    def reset(self, *, seed: int | None = None, episode: int = 1) -> np.ndarray:
        if seed is not None:
            self.seed = seed
        self.episode = episode
        self.tick = 0
        self._memory_offset = self.memory_bank.elapsed_ticks
        self.collector.reset()
        self.detector.reset()
        self.red = RedSyntheticGenerator(
            seed=self.seed,
            asset_ids=self.topology.asset_ids,
            split=self.split,
            max_ticks=self.layers_config.l1_simulation.max_ticks,
        )
        self.assets = {
            a.id: AssetRuntimeState(
                asset_id=a.id,
                zone_id=a.zone_id,
                criticality=a.criticality,
                version=a.version,
            )
            for a in self.topology_config.assets
        }
        self.incidents = {}
        self._pending_sim_approvals = []
        self._last_events = []
        self._last_truths = []
        self._last_records = []
        self._last_detections = []
        self._last_memory_result = self.memory_bank.query(
            np.zeros(8, dtype=np.float32),
            enabled=self.layers_config.l4_memory.enabled,
            top_k=self.layers_config.l4_memory.top_k,
            min_similarity=self.layers_config.l4_memory.min_similarity,
            current_tick=0,
        )
        # Advance initial telemetry observation at tick 0 (without executing actions yet)
        self._ingest_tick_events(tick=0)
        return self.build_observation()

    def _ingest_tick_events(self, tick: int) -> None:
        events, truths = self.red.sample_tick_events(tick=tick, episode=self.episode, events_per_tick=1)
        self._last_events = events
        self._last_truths = truths

        # Natural gentle recovery for assets with no active incident
        active_incident_assets = {inc.asset_id for inc in self.incidents.values() if inc.active}
        for st in self.assets.values():
            if st.asset_id not in active_incident_assets:
                st.health = min(1.0, st.health + 0.04)
                st.error_rate = max(0.01, st.error_rate * 0.78)
                st.priv_anomaly = max(0.0, st.priv_anomaly * 0.72)
                st.event_rate = max(0.08, st.event_rate * 0.85)
                st.anomaly_score = max(0.0, st.anomaly_score * 0.75)

        for ev, gt in zip(events, truths, strict=True):
            st = self.assets[ev.asset_id]
            st.event_rate = ev.event_rate
            st.error_rate = ev.error_rate
            st.priv_anomaly = ev.priv_anomaly
            st.health = max(0.05, min(1.0, st.health + ev.health_delta))
            if gt.malicious and gt.incident_id is not None:
                st.compromise_level = max(st.compromise_level, 1)
                self.incidents[gt.incident_id] = IncidentState(
                    incident_id=gt.incident_id,
                    asset_id=ev.asset_id,
                    family=gt.family,
                    start_tick=tick,
                    escalate_after_ticks=3,
                    active=True,
                )

        # L2 Telemetry + L3 Detection
        records = self.collector.process(events)
        detections = self.detector.score(records)
        self._last_records = records
        self._last_detections = detections

        for det in detections:
            self.assets[det.asset_id].anomaly_score = det.anomaly_score

        # L4 Memory query for highest-anomaly asset (guarded by P3 min_anomaly_for_query)
        focus_asset = max(self.assets.values(), key=lambda s: s.anomaly_score)
        if (
            self.layers_config.l4_memory.enabled
            and focus_asset.anomaly_score < self.layers_config.l4_memory.min_anomaly_for_query
        ):
            block = np.zeros(MEMORY_BLOCK_DIM, dtype=np.float32)
            block[-1] = 1.0
            self._last_memory_result = MemoryQueryResult(
                enabled=True,
                matches=[],
                message="Điểm bất thường dưới ngưỡng truy xuất bộ nhớ (P3)",
                best_similarity=0.0,
                feature_block=block,
            )
        else:
            q_vec = encode_asset_vector(focus_asset, tick)
            self._last_memory_result = self.memory_bank.query(
                q_vec,
                enabled=self.layers_config.l4_memory.enabled,
                top_k=self.layers_config.l4_memory.top_k,
                min_similarity=self.layers_config.l4_memory.min_similarity,
                current_tick=self._memory_offset + tick,
                encoder_version=ENCODER_VERSION,
            )

    def current_availability(self) -> dict[str, Any]:
        health_map = {aid: st.health for aid, st in self.assets.items()}
        isolated = {aid for aid, st in self.assets.items() if st.is_isolated(self.tick)}
        restricted = {aid for aid, st in self.assets.items() if st.is_restricted(self.tick)}
        return self.topology.evaluate_service_availability(health_map, isolated, restricted)

    def build_observation(
        self,
        mask_memory: bool = False,
        *,
        precomputed_availability: float | None = None,
    ) -> np.ndarray:
        """
        Fixed 96-dim float32 observation vector within [0.0, 1.0]:
        - 8 asset slots * 9 features = 72
        - 2 global features (tick_frac, availability) = 2
        - 22 memory block dims (zeroed if memory disabled or masked) = 22
        Strictly excludes hidden ground-truth fields (compromise_level, malicious, incident_id).
        """
        obs = np.zeros(MAX_ASSET_SLOTS * 9 + 2 + MEMORY_BLOCK_DIM, dtype=np.float32)
        cur_tick = self.tick
        for idx, aid in enumerate(self.topology.asset_ids[:MAX_ASSET_SLOTS]):
            st = self.assets[aid]
            base = idx * 9
            obs[base + 0] = _clamp01(st.anomaly_score)
            obs[base + 1] = _clamp01(st.event_rate)
            obs[base + 2] = _clamp01(st.priv_anomaly)
            obs[base + 3] = _clamp01(st.error_rate)
            obs[base + 4] = _clamp01(st.health)
            obs[base + 5] = 1.0 if st.is_restricted(cur_tick) else 0.0
            obs[base + 6] = 1.0 if st.is_isolated(cur_tick) else 0.0
            obs[base + 7] = CRITICALITY_NORM[st.criticality]
            obs[base + 8] = 1.0  # slot_mask

        g_offset = MAX_ASSET_SLOTS * 9
        max_ticks = max(1, self.layers_config.l1_simulation.max_ticks)
        avail = (
            precomputed_availability
            if precomputed_availability is not None
            else self.current_availability()["availability"]
        )
        obs[g_offset + 0] = _clamp01(cur_tick / max_ticks)
        obs[g_offset + 1] = _clamp01(avail)

        m_offset = g_offset + 2
        if not mask_memory and self.layers_config.l4_memory.enabled:
            obs[m_offset : m_offset + MEMORY_BLOCK_DIM] = np.clip(
                self._last_memory_result.feature_block, 0.0, 1.0
            )
        return obs

    def decode_gym_action(self, action_int: int) -> tuple[str | None, ActionType]:
        asset_idx = int(action_int) // len(ACTION_ORDER)
        act_idx = int(action_int) % len(ACTION_ORDER)
        action = ACTION_ORDER[act_idx]
        if asset_idx >= len(self.topology.asset_ids):
            return None, action
        return self.topology.asset_ids[asset_idx], action

    def encode_gym_action(self, asset_id: str, action: ActionType) -> int:
        asset_idx = self._asset_index[asset_id]
        act_idx = _ACTION_INDEX[action]
        return asset_idx * len(ACTION_ORDER) + act_idx

    def apply_external_approved_action(self, asset_id: str, action: ActionType) -> ResponseResult | None:
        if asset_id not in self.assets:
            return None
        res = execute_simulated_response(
            asset=self.assets[asset_id],
            action=action,
            tick=self.tick,
            config=self.layers_config.l7_response,
        )
        if res.executed and action in (
            ActionType.FLAG,
            ActionType.RESTRICT_TEMP,
            ActionType.ISOLATE_LOGICAL,
        ):
            for inc in self.incidents.values():
                if inc.active and inc.asset_id == asset_id:
                    if inc.detected_tick is None:
                        inc.detected_tick = self.tick
                    if action in (ActionType.RESTRICT_TEMP, ActionType.ISOLATE_LOGICAL):
                        inc.contained_tick = self.tick
                        inc.active = False
                        self.assets[asset_id].compromise_level = max(
                            0, self.assets[asset_id].compromise_level - 1
                        )
        return res

    def step(
        self,
        *,
        override_proposal: BlueProposal | None = None,
        invalid_slot_penalty: float = 0.0,
        trace_id: str | None = None,
        mask_memory_in_obs: bool = False,
        record_verified_memory: bool = True,
    ) -> SimulationStepOutput:
        """
        Execute one deterministic tick across L5→L6→L7→incident progression→reward→next tick L1..L4.
        """
        tid = trace_id or str(uuid.uuid4())
        cur_tick = self.tick
        events = list(self._last_events)
        truths = list(self._last_truths)
        records = list(self._last_records)
        detections = list(self._last_detections)
        mem_res = self._last_memory_result

        focus_id = events[0].asset_id if events else self.topology.asset_ids[0]

        # L5 Decision
        if override_proposal is not None:
            proposal = override_proposal
        else:
            proposal = propose_rules_action(
                assets=self.assets,
                tick=cur_tick,
                detection_threshold=self.layers_config.l3_detection.threshold,
                memory_result=mem_res if self.layers_config.l4_memory.enabled else None,
                focus_asset_id=focus_id,
                proactive_restore=self.layers_config.l5_decision.proactive_restore,
            )

        target_asset = self.assets[proposal.asset_id]
        health_map = {aid: st.health for aid, st in self.assets.items()}
        isolated_set = {aid for aid, st in self.assets.items() if st.is_isolated(cur_tick)}
        restricted_set = {aid for aid, st in self.assets.items() if st.is_restricted(cur_tick)}
        impact = self.topology.impact_of_isolating(
            proposal.asset_id, health_map, isolated_set, restricted_set
        )

        # L6 Control
        control = evaluate_control_policy(
            proposal=proposal,
            asset=target_asset,
            control_config=self.layers_config.l6_control,
            impact=impact,
        )

        # L7 Response
        executed_actions: list[ActionType] = []
        response: ResponseResult | None = None
        action_asset_pairs: list[tuple[str, ActionType, np.ndarray, list[str]]] = []
        proposal_evidence = [e.event_id for e in events]

        q_vec_for_mem = encode_asset_vector(target_asset, cur_tick)

        if control.decision == ControlDecision.ALLOW:
            response = execute_simulated_response(
                asset=target_asset,
                action=proposal.action,
                tick=cur_tick,
                config=self.layers_config.l7_response,
            )
            if response.executed:
                executed_actions.append(proposal.action)
                action_asset_pairs.append((proposal.asset_id, proposal.action, q_vec_for_mem, proposal_evidence))
        elif control.decision == ControlDecision.PENDING_APPROVAL and self.use_simulated_approver:
            approved, sim_reason = self.sim_approver.decide(target_asset, proposal.action)
            if approved:
                if self.sim_approver.delay_ticks == 0:
                    response = execute_simulated_response(
                        asset=target_asset,
                        action=proposal.action,
                        tick=cur_tick,
                        config=self.layers_config.l7_response,
                    )
                    if response.executed:
                        executed_actions.append(proposal.action)
                        action_asset_pairs.append((proposal.asset_id, proposal.action, q_vec_for_mem, proposal_evidence))
                else:
                    self._pending_sim_approvals.append(
                        PendingSimApproval(
                            execute_at_tick=cur_tick + self.sim_approver.delay_ticks,
                            asset_id=proposal.asset_id,
                            action=proposal.action,
                            approved=True,
                            reason=sim_reason,
                            evidence_ids=proposal_evidence,
                            query_vector=q_vec_for_mem,
                        )
                    )

        outcome = control.decision.value
        if response is not None:
            outcome = "executed" if response.executed else "response_skipped"
        elif control.decision == ControlDecision.PENDING_APPROVAL and self.use_simulated_approver:
            outcome = "deferred" if approved else "approval_denied"

        # Apply any matured simulated approvals
        still_pending: list[PendingSimApproval] = []
        for pa in self._pending_sim_approvals:
            if pa.execute_at_tick <= cur_tick:
                r_delay = execute_simulated_response(
                    asset=self.assets[pa.asset_id],
                    action=pa.action,
                    tick=cur_tick,
                    config=self.layers_config.l7_response,
                )
                if r_delay.executed:
                    executed_actions.append(pa.action)
                    action_asset_pairs.append((pa.asset_id, pa.action, pa.query_vector, pa.evidence_ids))
            else:
                still_pending.append(pa)
        self._pending_sim_approvals = still_pending

        # Evaluate incident progression & reward components (using hidden ground truth ONLY for reward/metrics)
        contained_count = 0
        escalations = 0
        actions_on_benign = 0

        active_mal_assets = {inc.asset_id for inc in self.incidents.values() if inc.active}

        for act_asset_id, act_type, act_vec, evidence in action_asset_pairs:
            if act_type in (ActionType.FLAG, ActionType.RESTRICT_TEMP, ActionType.ISOLATE_LOGICAL):
                if act_asset_id not in active_mal_assets:
                    actions_on_benign += 1
                else:
                    for inc in self.incidents.values():
                        if inc.active and inc.asset_id == act_asset_id:
                            if inc.detected_tick is None:
                                inc.detected_tick = cur_tick
                            if act_type in (ActionType.RESTRICT_TEMP, ActionType.ISOLATE_LOGICAL):
                                inc.contained_tick = cur_tick
                                inc.active = False
                                self.assets[act_asset_id].compromise_level = max(
                                    0, self.assets[act_asset_id].compromise_level - 1
                                )
                                contained_count += 1
                                # Record verified experience into memory bank if allowed
                                if record_verified_memory and not self.memory_bank.frozen:
                                    avail_now = self.current_availability()["availability"]
                                    if avail_now >= 0.5:
                                        with contextlib.suppress(ValueError, RuntimeError):
                                            self.memory_bank.add_verified_experience(
                                                vector=act_vec,
                                                approved_action=act_type,
                                                evidence_ids=[
                                                    f"{self.split}:{self.seed}:{event_id}" for event_id in evidence
                                                ],
                                                outcome={
                                                    "verified_success": True,
                                                    "contained": True,
                                                    "availability": avail_now,
                                                },
                                                provenance={
                                                    "split": self.split,
                                                    "episode": self.episode,
                                                    "tick": cur_tick,
                                                    "asset_id": act_asset_id,
                                                },
                                                current_tick=self._memory_offset + cur_tick,
                                                expires_at_tick=self._memory_offset + cur_tick + self.layers_config.l4_memory.ttl_ticks,
                                            )

        # Escalate uncontained active incidents & mark recovered ones
        for inc in self.incidents.values():
            st = self.assets[inc.asset_id]
            if inc.active:
                age = cur_tick - inc.start_tick
                if age >= inc.escalate_after_ticks and age % inc.escalate_after_ticks == 0:
                    st.compromise_level = min(3, st.compromise_level + 1)
                    st.health = max(0.05, st.health - 0.18)
                    inc.escalated_count += 1
                    escalations += 1
            elif inc.recovered_tick is None and st.health >= 0.9 and not st.is_isolated(cur_tick):
                inc.recovered_tick = cur_tick

        avail_info = self.current_availability()
        # Check termination (critical asset reaches compromise_level 3) and truncation (max_ticks)
        terminated = any(
            st.criticality.value == "critical" and st.compromise_level >= 3
            for st in self.assets.values()
        )
        horizon = self.layers_config.l1_simulation.max_ticks
        truncated = not terminated and cur_tick + 1 >= horizon
        # Count after all approved responses, before ingesting any next-tick events.
        reward = compute_step_reward(
            unresolved_at_end=sum(i.active for i in self.incidents.values()) if terminated or truncated else 0,
            lost_horizon_fraction=max(0, horizon - cur_tick - 1) / horizon if terminated else 0.0,
            contained_incidents=contained_count,
            escalations=escalations,
            actions_on_benign=actions_on_benign,
            availability=float(avail_info["availability"]),
            executed_actions=executed_actions,
            cooldown_skipped=outcome == "response_skipped",
            invalid_slot_penalty=invalid_slot_penalty,
            weights=self.reward_weights,
        )

        self.tick += 1
        if record_verified_memory and not self.memory_bank.frozen:
            self.memory_bank.elapsed_ticks = self._memory_offset + self.tick

        assets_snapshot = {aid: st.public_snapshot(cur_tick) for aid, st in self.assets.items()}

        # Prepare next tick observation if episode continues
        if not terminated and not truncated:
            self._ingest_tick_events(tick=self.tick)
            obs = self.build_observation(mask_memory=mask_memory_in_obs)
        else:
            obs = self.build_observation(
                mask_memory=mask_memory_in_obs,
                precomputed_availability=float(avail_info["availability"]),
            )

        # Per-tick ground-truth metrics record (for evaluation harness only)
        incident_metrics_tick = {
            "active_malicious_assets": sorted(active_mal_assets),
            "executed_action_asset": action_asset_pairs[0][0] if action_asset_pairs else None,
            "eligible_memories": mem_res.eligible_count,
            "executions": [(aid, act.value) for aid, act, _, _ in action_asset_pairs],
            "proposal_outcome": outcome,
            "executed_action": executed_actions[0].value if executed_actions else ActionType.MONITOR.value,
            "proposed_asset": proposal.asset_id,
            "proposed_action": proposal.action.value,
            "requires_approval": control.requires_human_approval,
            "memory_hit": len(mem_res.matches) > 0,
            "availability": avail_info["availability"],
            "contained_incidents": contained_count,
            "escalations": escalations,
            "actions_on_benign": actions_on_benign,
            "action_cost": sum(ACTION_COST.get(a, 0.0) for a in executed_actions),
        }

        return SimulationStepOutput(
            tick=cur_tick,
            episode=self.episode,
            trace_id=tid,
            events=events,
            ground_truths=truths,
            normalized_records=records,
            detections=detections,
            memory_result=mem_res,
            proposal=proposal,
            control=control,
            response=response,
            availability_info=avail_info,
            reward=reward,
            terminated=terminated,
            truncated=truncated,
            observation=obs,
            assets_snapshot=assets_snapshot,
            incident_metrics_tick=incident_metrics_tick,
        )
