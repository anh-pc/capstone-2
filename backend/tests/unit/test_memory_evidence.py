import numpy as np

from app.domain.enums import ActionType
from app.experiments.runner import _load_default_configs
from app.simulation.engine import PendingSimApproval
from app.simulation.env import CyberImmuneEnv
from app.simulation.state import IncidentState


def test_delayed_memory_uses_evidence_from_the_proposal_tick() -> None:
    topo, layers, _ = _load_default_configs()
    env = CyberImmuneEnv(topology_config=topo, layers_config=layers, split="train")
    try:
        env.reset(seed=42)
        engine = env.engine
        asset = engine.topology.asset_ids[0]
        monitor = engine.encode_gym_action(asset, ActionType.MONITOR)
        evidence = [event.event_id for event in engine._last_events]
        vector = np.array([1.0, 0.0], dtype=np.float32)
        engine._pending_sim_approvals.append(PendingSimApproval(
            execute_at_tick=1, asset_id=asset, action=ActionType.RESTRICT_TEMP,
            approved=True, reason="test", evidence_ids=evidence, query_vector=vector,
        ))
        env.step(monitor)
        assert evidence and evidence != [event.event_id for event in engine._last_events]
        engine.incidents["test"] = IncidentState("test", asset, "repeated_anomaly", 1)
        env.step(monitor)
        item, = env.memory_bank.items
        assert item.evidence_ids == [f"train:42:{event_id}" for event_id in evidence]
        np.testing.assert_array_equal(item.vector, vector)
    finally:
        env.close()
