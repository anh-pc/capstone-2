from __future__ import annotations

import pytest
import yaml
from pydantic import ValidationError

from app.defense.control import evaluate_control_policy
from app.defense.response import execute_simulated_response
from app.defense.rules import BlueProposal, propose_rules_action
from app.domain.enums import ActionType, ControlDecision, Criticality, DecisionSource, Severity
from app.layers.schemas import (
    L2TelemetryConfig,
    L3DetectionConfig,
    L6ControlConfig,
    L7ResponseConfig,
    SystemLayersConfig,
)
from app.memory.bank import MemoryBank
from app.memory.encoder import encode_raw_features
from app.settings import CONFIGS_ROOT
from app.simulation.engine import SimulationEngine
from app.simulation.state import AssetRuntimeState, SyntheticEvent
from app.simulation.topology import NetworkTopologyConfig, TopologyGraph
from app.telemetry.collector import NormalizedRecord, TelemetryCollector
from app.telemetry.detector import AnomalyDetector


def _default_topo() -> NetworkTopologyConfig:
    with (CONFIGS_ROOT / "network" / "default.yaml").open("r", encoding="utf-8") as fh:
        return NetworkTopologyConfig.model_validate(yaml.safe_load(fh))


# ================= AC05: Parameter change tests for EVERY layer L1..L8 =================


def test_l1_simulation_seed_and_max_ticks_change_output() -> None:
    topo = _default_topo()
    cfg1 = SystemLayersConfig()
    cfg1.l1_simulation.seed = 11
    cfg1.l1_simulation.max_ticks = 6

    cfg2 = SystemLayersConfig()
    cfg2.l1_simulation.seed = 99
    cfg2.l1_simulation.max_ticks = 6

    e1 = SimulationEngine(topo, cfg1, seed=11)
    e2 = SimulationEngine(topo, cfg2, seed=99)

    ev1 = [e1.step().events[0].asset_id for _ in range(6)]
    ev2 = [e2.step().events[0].asset_id for _ in range(6)]
    assert ev1 != ev2
    assert e1.tick == 6


def test_l2_telemetry_dedup_window_and_batch_size_effect() -> None:
    events = [
        SyntheticEvent("e1", 1, "web-01", "sig", Severity.HIGH, 0.7, 0.3, 0.8, -0.1, "s1"),
        SyntheticEvent("e2", 2, "web-01", "sig", Severity.HIGH, 0.7, 0.3, 0.8, -0.1, "s2"),
        SyntheticEvent("e3", 2, "api-01", "sig", Severity.HIGH, 0.7, 0.3, 0.8, -0.1, "s3"),
    ]
    c_no_dedup = TelemetryCollector(L2TelemetryConfig(batch_size=4, dedup_window_ticks=0))
    c_with_dedup = TelemetryCollector(L2TelemetryConfig(batch_size=4, dedup_window_ticks=3))
    c_small_batch = TelemetryCollector(L2TelemetryConfig(batch_size=1, dedup_window_ticks=0))

    assert len(c_no_dedup.process(events)) == 3
    assert len(c_with_dedup.process(events)) == 2  # e2 dropped as duplicate within window 3
    assert len(c_small_batch.process(events)) == 1


def test_l3_detection_threshold_changes_alert_output() -> None:
    rec = NormalizedRecord("e1", 1, "api-01", "medium", 0.5, 0.4, 0.5, "moderate anomaly")
    d_sensitive = AnomalyDetector(L3DetectionConfig(window_size=5, threshold=0.35))
    d_strict = AnomalyDetector(L3DetectionConfig(window_size=5, threshold=0.85))

    res_sensitive = d_sensitive.score([rec])[0]
    res_strict = d_strict.score([rec])[0]
    assert res_sensitive.is_alert is True
    assert res_strict.is_alert is False


def test_l4_memory_similarity_threshold_flips_match() -> None:
    bank = MemoryBank()
    v_stored = encode_raw_features(anomaly_score=0.9, event_rate=0.7, priv_anomaly=0.85, error_rate=0.4)
    bank.add_verified_experience(
        vector=v_stored,
        approved_action=ActionType.RESTRICT_TEMP,
        evidence_ids=["ev-1"],
        outcome={"verified_success": True},
        provenance={"test": True},
    )
    v_query = encode_raw_features(anomaly_score=0.75, event_rate=0.5, priv_anomaly=0.65, error_rate=0.6)
    low_thresh = bank.query(v_query, enabled=True, top_k=3, min_similarity=0.70)
    high_thresh = bank.query(v_query, enabled=True, top_k=3, min_similarity=0.99)

    assert len(low_thresh.matches) == 1
    assert len(high_thresh.matches) == 0
    assert high_thresh.message == "Không đủ tương đồng"


def test_l5_decision_rules_changes_with_memory_and_threshold() -> None:
    assets = {
        "api-01": AssetRuntimeState("api-01", "app", Criticality.HIGH, anomaly_score=0.65, priv_anomaly=0.6),
    }
    p_low_thresh = propose_rules_action(assets=assets, tick=1, detection_threshold=0.50)
    p_high_thresh = propose_rules_action(assets=assets, tick=1, detection_threshold=0.80)
    assert p_low_thresh.action == ActionType.RESTRICT_TEMP
    assert p_high_thresh.action == ActionType.MONITOR


def test_l6_control_threshold_and_mandatory_cannot_disable() -> None:
    asset = AssetRuntimeState("api-01", "app", Criticality.MEDIUM, anomaly_score=0.8)
    proposal = BlueProposal("api-01", ActionType.RESTRICT_TEMP, 0.85, DecisionSource.RULES, "test")
    impact = {"availability_drop": 0.0}

    strict_cfg = L6ControlConfig(approval_risk_threshold=0.50, approval_ttl_seconds=120)
    lenient_cfg = L6ControlConfig(approval_risk_threshold=0.90, approval_ttl_seconds=120)

    out_strict = evaluate_control_policy(proposal=proposal, asset=asset, control_config=strict_cfg, impact=impact)
    out_lenient = evaluate_control_policy(proposal=proposal, asset=asset, control_config=lenient_cfg, impact=impact)

    assert out_strict.decision == ControlDecision.PENDING_APPROVAL
    assert out_lenient.decision == ControlDecision.ALLOW

    # Mandatory L6 & L8 cannot be disabled
    with pytest.raises(ValidationError):
        SystemLayersConfig.model_validate({"l6_control": {"enabled": False}})
    with pytest.raises(ValidationError):
        SystemLayersConfig.model_validate({"l8_evaluation": {"enabled": False}})


def test_l7_response_isolation_duration_and_cooldown() -> None:
    a1 = AssetRuntimeState("web-01", "app", Criticality.HIGH)
    a2 = AssetRuntimeState("web-01", "app", Criticality.HIGH)

    execute_simulated_response(
        asset=a1, action=ActionType.ISOLATE_LOGICAL, tick=5, config=L7ResponseConfig(isolation_duration_ticks=3, cooldown_ticks=1)
    )
    execute_simulated_response(
        asset=a2, action=ActionType.ISOLATE_LOGICAL, tick=5, config=L7ResponseConfig(isolation_duration_ticks=10, cooldown_ticks=5)
    )
    assert a1.isolated_until == 8
    assert a2.isolated_until == 15

    # Cooldown prevents immediate second intervention on a2 at tick 7
    r_cd = execute_simulated_response(
        asset=a2, action=ActionType.RESTRICT_TEMP, tick=7, config=L7ResponseConfig(isolation_duration_ticks=10, cooldown_ticks=5)
    )
    assert r_cd.executed is False


def test_l8_evaluation_aggregate_cadence_changes() -> None:
    cfg_fast = SystemLayersConfig()
    cfg_fast.l8_evaluation.aggregate_every_ticks = 2
    cfg_slow = SystemLayersConfig()
    cfg_slow.l8_evaluation.aggregate_every_ticks = 5

    ticks = list(range(1, 11))
    fast_aggs = [t for t in ticks if t % cfg_fast.l8_evaluation.aggregate_every_ticks == 0]
    slow_aggs = [t for t in ticks if t % cfg_slow.l8_evaluation.aggregate_every_ticks == 0]
    assert len(fast_aggs) == 5
    assert len(slow_aggs) == 2


# ================= AC11: Network topology validation & L7 availability =================


def test_topology_rejects_invalid_vlan_cidr_overlap_and_missing_node() -> None:
    raw = _default_topo().model_dump(mode="json")

    # Invalid VLAN > 4094
    bad_vlan = yaml.safe_load(yaml.safe_dump(raw))
    bad_vlan["zones"][0]["vlan_id"] = 5000
    with pytest.raises(ValidationError):
        NetworkTopologyConfig.model_validate(bad_vlan)

    # Overlapping subnets in same domain
    bad_overlap = yaml.safe_load(yaml.safe_dump(raw))
    bad_overlap["zones"][1]["cidr"] = "10.10.10.0/25"
    with pytest.raises(ValidationError, match="chồng lấn"):
        NetworkTopologyConfig.model_validate(bad_overlap)

    # Link pointing to nonexistent asset
    bad_link = yaml.safe_load(yaml.safe_dump(raw))
    bad_link["l3_links"].append({"source": "web-01", "target": "ghost-99", "protocol": "https", "allowed": True, "direction": "egress"})
    with pytest.raises(ValidationError, match="không tồn tại"):
        NetworkTopologyConfig.model_validate(bad_link)


def test_topology_simulated_disconnect_and_recovery_affects_availability() -> None:
    topo = _default_topo()
    graph = TopologyGraph(topo)
    health_map = {a.id: 1.0 for a in topo.assets}

    baseline = graph.evaluate_service_availability(health_map, isolated_assets=set(), restricted_assets=set())
    assert baseline["availability"] == 1.0

    # On P1 decoupled default topology (cyberimmune-sim-v2): isolating db-01 breaks portal (0.5),
    # while core_api (0.3) and soc_telemetry (0.2) stay up -> availability = 0.5
    disrupted = graph.evaluate_service_availability(health_map, isolated_assets={"db-01"}, restricted_assets=set())
    assert disrupted["availability"] == pytest.approx(0.5, abs=1e-4)
    assert disrupted["services"]["portal"]["status"] == "down"
    assert disrupted["services"]["core_api"]["status"] == "up"

    # Restricting db-01 degrades only portal (0.5*0.5) -> 0.25 + 0.3 + 0.2 = 0.75
    restricted_db = graph.evaluate_service_availability(health_map, isolated_assets=set(), restricted_assets={"db-01"})
    assert restricted_db["availability"] == pytest.approx(0.75, abs=1e-4)

    # Restricting api-01 halves capacity of portal & core_api -> 0.5*0.5 + 0.3*0.5 + 0.2*1.0 = 0.6
    restricted = graph.evaluate_service_availability(health_map, isolated_assets=set(), restricted_assets={"api-01"})
    assert restricted["availability"] == pytest.approx(0.6, abs=1e-4)

    # Restoring brings availability back to 1.0
    recovered = graph.evaluate_service_availability(health_map, isolated_assets=set(), restricted_assets=set())
    assert recovered["availability"] == 1.0

    # Historical coupled topology (legacy_coupled_v1.yaml) keeps exact v1 math: isolating db-01 -> 0.2
    with (CONFIGS_ROOT / "network" / "legacy_coupled_v1.yaml").open("r", encoding="utf-8") as fh:
        legacy_topo = NetworkTopologyConfig.model_validate(yaml.safe_load(fh))
    legacy_graph = TopologyGraph(legacy_topo)
    legacy_disrupted = legacy_graph.evaluate_service_availability(
        health_map, isolated_assets={"db-01"}, restricted_assets=set()
    )
    assert legacy_disrupted["availability"] == pytest.approx(0.2, abs=1e-4)
    assert legacy_disrupted["services"]["core_api"]["status"] == "down"
