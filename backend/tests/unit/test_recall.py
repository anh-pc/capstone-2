import numpy as np
import pytest

from app.domain.enums import ACTION_ORDER, ActionType
from app.experiments.recall import RecallPolicy, SignalPolicy


class Monitor:
    def predict(self, obs, deterministic):
        return ACTION_ORDER.index(ActionType.MONITOR), None


@pytest.mark.parametrize(
    "score, similarity, expected",
    [(0.35, 0.99, False), (0.48, 0.89, False), (0.48, 0.95, True), (0.7, 0, True)],
)
def test_verified_recall(score, similarity, expected):
    obs = np.zeros(96, dtype=np.float32)
    obs[8] = obs[17] = 1
    obs[9] = score
    obs[74] = similarity
    obs[75 + ACTION_ORDER.index(ActionType.RESTRICT_TEMP)] = 1
    obs[92] = obs[95] = 1
    policy = RecallPolicy(Monitor(), 0.6)
    restrict = len(ACTION_ORDER) + ACTION_ORDER.index(ActionType.RESTRICT_TEMP)
    original = obs.copy()
    assert (policy.predict(obs)[0] == restrict) == expected
    np.testing.assert_array_equal(original, obs)
    obs[74:] = 0
    assert (policy.predict(obs)[0] == restrict) == (score >= 0.6)


def test_no_transfer_to_second_asset_or_tied_leader():
    obs = np.zeros(96)
    obs[8] = obs[17] = obs[74] = obs[92] = obs[95] = 1
    obs[0] = obs[9] = 0.5
    policy = RecallPolicy(Monitor(), 0.6)
    assert policy.predict(obs)[0] == ACTION_ORDER.index(ActionType.MONITOR)
    obs[0] = 0.8
    obs[5] = 1
    assert policy.predict(obs)[0] == ACTION_ORDER.index(ActionType.MONITOR)


def test_signal_policy_mask_and_tie():
    obs = np.zeros(96)
    obs[8] = obs[17] = 1
    obs[9] = 0.5
    obs[11] = 0.35
    obs[74] = 0.96
    obs[92] = obs[95] = 1
    obs[75 + ACTION_ORDER.index(ActionType.RESTRICT_TEMP)] = 1
    policy = SignalPolicy()
    original = obs.copy()
    assert policy.predict(obs)[0] == len(ACTION_ORDER) + ACTION_ORDER.index(
        ActionType.RESTRICT_TEMP
    )
    np.testing.assert_array_equal(obs, original)
    obs[0] = obs[9]
    assert policy.predict(obs)[0] % len(ACTION_ORDER) == ACTION_ORDER.index(ActionType.MONITOR)
    obs[0] = 0
    obs[74:] = 0
    assert policy.predict(obs)[0] % len(ACTION_ORDER) == ACTION_ORDER.index(ActionType.MONITOR)


def test_signals_prioritize_then_restore_and_ignore_padding():
    obs = np.zeros(96)
    obs[8] = obs[17] = obs[5] = 1
    obs[20] = 1
    obs[12] = 0.6
    policy = SignalPolicy()
    assert policy.predict(obs)[0] == len(ACTION_ORDER) + ACTION_ORDER.index(
        ActionType.RESTRICT_TEMP
    )
    obs[12] = 0
    obs[10] = 0.95
    assert policy.predict(obs)[0] == ACTION_ORDER.index(ActionType.RESTORE)
    obs[6] = 1
    assert policy.predict(obs)[0] % len(ACTION_ORDER) == ACTION_ORDER.index(ActionType.MONITOR)


def test_retry_only_for_restricted_assets_after_free_targets():
    obs = np.zeros(96)
    obs[5] = obs[8] = obs[17] = 1
    obs[2] = 0.8
    policy = SignalPolicy(retry=True)
    restrict = ACTION_ORDER.index(ActionType.RESTRICT_TEMP)
    assert policy.predict(obs)[0] == restrict
    assert SignalPolicy().predict(obs)[0] % len(ACTION_ORDER) == ACTION_ORDER.index(
        ActionType.MONITOR
    )
    obs[12] = 0.6
    assert policy.predict(obs)[0] == len(ACTION_ORDER) + restrict
    obs[12] = 0
    obs[6] = 1
    assert policy.predict(obs)[0] % len(ACTION_ORDER) == ACTION_ORDER.index(ActionType.MONITOR)


def test_ranked_blocks_load_only_and_prefers_higher_anomaly():
    obs = np.zeros(96)
    obs[8] = obs[17] = obs[1] = 1
    obs[0] = 0.6
    obs[9] = 0.4
    obs[12] = 0.8
    policy = SignalPolicy(ranked=True)
    restrict = ACTION_ORDER.index(ActionType.RESTRICT_TEMP)
    assert policy.predict(obs)[0] == len(ACTION_ORDER) + restrict
    obs[2] = 0.2
    assert policy.predict(obs)[0] == restrict


def test_idle_recovery_only_after_existing_priorities():
    obs = np.zeros(96)
    obs[8] = obs[17] = 1
    obs[4] = 0.7
    obs[13] = 1
    policy = SignalPolicy(idle=True)
    restore = ACTION_ORDER.index(ActionType.RESTORE)
    assert policy.predict(obs)[0] == restore
    obs[14] = 1
    assert policy.predict(obs)[0] == len(ACTION_ORDER) + restore
    obs[14] = 0
    obs[12] = 0.7
    assert policy.predict(obs)[0] == len(ACTION_ORDER) + ACTION_ORDER.index(
        ActionType.RESTRICT_TEMP
    )
    obs[12] = 0
    obs[6] = 1
    assert policy.predict(obs)[0] % len(ACTION_ORDER) == ACTION_ORDER.index(ActionType.MONITOR)


def test_rules_memory_stays_with_original_leader():
    from app.defense.rules import propose_rules_action
    from app.domain.enums import Criticality, DecisionSource
    from app.memory.bank import MemoryMatch, MemoryQueryResult
    from app.simulation.state import AssetRuntimeState

    assets = {
        aid: AssetRuntimeState(aid, "zone", Criticality.MEDIUM, anomaly_score=0.7)
        for aid in ("first", "second")
    }
    match = MemoryMatch("example", 0.97, ActionType.RESTRICT_TEMP, [], 2)
    result = MemoryQueryResult(True, [match], "", 0.97, np.zeros(22))
    for focus, expected in (
        ("first", DecisionSource.MEMORY_ASSISTED),
        ("second", DecisionSource.RULES),
    ):
        proposal = propose_rules_action(
            assets=assets,
            tick=0,
            detection_threshold=0.6,
            memory_result=result,
            focus_asset_id=focus,
        )
        assert proposal.asset_id == focus
        assert proposal.source == expected


def test_summary_keeps_zero_and_missing_pairs_separate():
    from app.experiments.recall import summarize

    rows = [
        dict(seed=seed, split="test_novel", policy=name, metrics={"miss_rate": value})
        for seed, name, value in [(2, "A", None), (1, "B", 0.0), (1, "A", 0.2), (2, "B", 0.4)]
    ]
    stats = summarize(rows, ("A", "B"))["test_novel"]["B minus A"]["miss_rate"]
    assert stats["missing_seeds"] == [2]
    assert stats["valid_pairs"] == 1
    assert stats["mean"] == -0.2
