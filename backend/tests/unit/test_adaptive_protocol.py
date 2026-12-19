import json
from dataclasses import replace
from pathlib import Path

import pytest

from app.domain.enums import ActionType, MemoryStatus
from app.experiments.runner import paired_stats, retention_decision
from app.memory.bank import MemoryBank
from app.simulation.catalog import RedSyntheticGenerator, get_family_profiles_for_split
from app.simulation.splits import EpisodeManifest, episode_seed


def test_real_duplicate_with_changed_ids_fails(tmp_path: Path) -> None:
    audit = EpisodeManifest(tmp_path / "manifest.json", [42], ["asset"], 40)
    event = RedSyntheticGenerator(10, ["asset"]).sample_tick_events(0)[0][0]
    audit.record("train", 1, 42, "C", [event], terminated=True)
    audit.record("test_novel", 2, 42, "C", [replace(event, event_id="changed")], terminated=True)
    with pytest.raises(ValueError, match="audit failed"):
        audit.finish()
    assert "Duplicate input" in audit.path.read_text()


def test_manifest_records_reasons_per_condition_and_preserves_hashes(tmp_path: Path) -> None:
    audit = EpisodeManifest(tmp_path / "manifest.json", [42], ["asset"], 2)
    generator = RedSyntheticGenerator(5, ["asset"], max_ticks=2)
    first = generator.sample_tick_events(0)[0]
    last = generator.sample_tick_events(1)[0]
    for policy in ("A", "B", "C"):
        audit.record("validation", 5, 42, policy, first, terminated=policy == "A")
    audit.record("validation", 5, 42, "B", last, truncated=True)
    audit.record("validation", 5, 42, "C", last, terminated=True)
    audit.finish()
    row = json.loads(audit.path.read_text())["splits"]["validation"]["episodes"][0]
    assert row["consumed"] == {"A": 1, "B": 2, "C": 2}
    assert row["end_reasons"] == {"A": "critical_compromise", "B": "max_ticks", "C": "critical_compromise"}
    assert row["hashes"]["B"] == row["hashes"]["C"] != row["hashes"]["A"]


def test_manifest_training_budget_only_marks_unfinished_training(tmp_path: Path) -> None:
    audit = EpisodeManifest(tmp_path / "manifest.json", [42], ["asset"], 40)
    first = RedSyntheticGenerator(5, ["asset"]).sample_tick_events(0)[0]
    audit.record("train", 5, 42, "B", first, terminated=True)
    audit.record("train", 5, 42, "C", first)
    audit.end_training("train", 5, "C")
    audit.end_training("train", 6, "B")  # SB3 auto-reset, no tick consumed
    group = audit.finish()["splits"]["train"]
    assert group["episode_count"] == 1
    assert group["episodes"][0]["end_reasons"] == {"B": "critical_compromise", "C": "training_budget"}


def test_manifest_rejects_unfinished_evaluation(tmp_path: Path) -> None:
    audit = EpisodeManifest(tmp_path / "manifest.json", [42], ["asset"], 40)
    audit.record("test_novel", 5, 42, "A", RedSyntheticGenerator(5, ["asset"]).sample_tick_events(0)[0])
    with pytest.raises(ValueError, match="audit failed"):
        audit.finish()
    assert "Missing end reason" in audit.path.read_text()


def test_disjoint_episode_seeds_and_adaptation() -> None:
    seeds = {episode_seed(split, i, j) for split in ("test_known_variant", "test_novel")
             for i in range(5) for j in range(200)}
    assert len(seeds) == 2000
    assert "novel_burst" not in get_family_profiles_for_split("adaptation")
    assert "adaptation_drift" not in get_family_profiles_for_split("test_novel")


def test_pairing_by_seed_with_zero_and_missing() -> None:
    x = [{"seed": 1, "f1": 0.0}, {"seed": 2, "f1": None}]
    y = [{"seed": 2, "f1": 0.1}, {"seed": 1, "f1": 0.2}]
    result = paired_stats(x, y, "f1")
    assert result["valid_pairs"] == 1 and result["missing_seeds"] == [2]
    assert result["mean"] == -0.2


def test_memory_support_expiry_and_freezing() -> None:
    bank = MemoryBank()

    def add(evidence: str, tick: int):
        return bank.add_verified_experience(
            vector=[0.8, 0.6], approved_action=ActionType.FLAG, evidence_ids=[evidence],
            outcome={"verified_success": True}, provenance={}, expires_at_tick=tick + 2,
            current_tick=tick,
        )[0]

    original = add("e1", 0)
    assert add("e1", 1).support_count == 1
    assert add("e2", 1).support_count == 2
    assert bank.query([0.8, 0.6], current_tick=2).matches[0].evidence_score == 0.6667
    assert add("e3", 4).id != original.id
    assert original.status == MemoryStatus.EXPIRED
    bank.frozen = True
    with pytest.raises(RuntimeError):
        bank.revoke(original.id)


def test_offline_retention_gate() -> None:
    first = {"f1": 0.2, "mean_availability": 0.7}
    assert retention_decision(first, {**first, "f1": 0.0}) == "rollback"
    assert retention_decision(first, {**first, "mean_availability": 0.6}) == "rollback"
    assert retention_decision(first, {**first, "f1": None}) == "insufficient_data"
    assert retention_decision(first, {**first, "f1": 0.3}) == "retain_candidate"


def test_different_actions_quarantine_all_conflicting_records() -> None:
    bank = MemoryBank()
    for n, (vector, act) in enumerate([
        ([1.0, 0.08], ActionType.FLAG), ([1.0, -0.08], ActionType.FLAG),
        ([1.0, 0.0], ActionType.RESTRICT_TEMP),
    ]):
        bank.add_verified_experience(
            vector=vector, approved_action=act, evidence_ids=[str(n)],
            outcome={"verified_success": True}, provenance={},
        )
    assert len(bank.items) == 3
    assert all(it.status == MemoryStatus.CONFLICTED for it in bank.items)
    assert not bank.query([1.0, 0.0]).matches

    bank.add_verified_experience(
        vector=[1.0, 0.0], approved_action=ActionType.FLAG, evidence_ids=["repeat"],
        outcome={"verified_success": True}, provenance={},
    )
    assert not bank.query([1.0, 0.0]).matches


def test_bootstrap_uses_complete_seed_pairs() -> None:
    x = [{"seed": i, "f1": 0.5} for i in range(5)]
    y = [{"seed": i, "f1": 0.25} for i in range(5)]
    assert paired_stats(x, y, "f1")["bootstrap_ci95"] == [0.25, 0.25]
    assert paired_stats(x, y[:-1], "f1")["bootstrap_ci95"] is None


def test_retrieval_limit_filters_before_ranking_without_deletion() -> None:
    bank = MemoryBank()
    for i, vec in enumerate([[1., 0.], [1., 0.], [0., 1.], [-1., 0.]]):
        bank.add_verified_experience(
            vector=vec, approved_action=ActionType.FLAG, evidence_ids=[str(i)],
            outcome={"verified_success": True}, provenance={}, expires_at_tick=2 if i < 2 else None,
        )
    bank.frozen = True
    bank.retrieval_limit = 1
    assert bank.query([1., 0.], current_tick=1).matches
    miss = bank.query([-1., 0.], current_tick=1)
    assert not miss.matches and miss.eligible_count == 3
    assert bank.query([1., 0.], current_tick=1).eligible_count == 3
    assert bank.query([-1., 0.], current_tick=3).matches
    bank.retrieval_limit = None
    assert bank.query([-1., 0.], current_tick=1).matches
    assert len(bank.items) == 3 and bank.items[0].status == MemoryStatus.VERIFIED
