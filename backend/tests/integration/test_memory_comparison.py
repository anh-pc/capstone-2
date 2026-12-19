from __future__ import annotations

import json
from pathlib import Path

from app.experiments.runner import run_abc_suite, run_forgetting_suite


def test_abc_same_state_report(tmp_path: Path) -> None:
    """Verify persisted results with real PPO, including the absent family in Novel."""
    result = run_abc_suite(
        profile_name="smoke", output_root=tmp_path, seeds_override=[42],
        train_timesteps_override=256, eval_episodes_override=1,
    )
    folder = Path(result["artifact_dir"])
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    report = (folder / "report.md").read_text(encoding="utf-8")
    rows = summary["same_state_memory"]
    assert len(rows) == 4
    by_group = {(row["split"], row["group"]): row for row in rows}
    for split in ("test_known_variant", "test_novel"):
        total = by_group[split, "all"]
        repeated = by_group[split, "repeated_anomaly"]
        assert total["ticks"] > 0
        assert 0 <= repeated["ticks"] <= total["ticks"]
        for row in (total, repeated):
            assert 0 <= row["changed_on_hit"] <= row["hits"] <= row["ticks"]
            assert row["changed_on_hit"] <= row["changed"] <= row["ticks"]
            if row["hits"]:
                assert row["change_rate_on_hit"] == round(row["changed_on_hit"] / row["hits"], 4)
    assert by_group["test_novel", "repeated_anomaly"]["change_rate"] is None
    assert "| 42 | test_novel | repeated_anomaly | N/A | N/A |" in report


def test_adaptation_checkpoints_and_no_test_training(tmp_path: Path) -> None:
    result = run_forgetting_suite(profile_name="smoke", output_root=tmp_path, train_timesteps_override=256)
    path = Path(result["artifact_dir"])
    manifest = json.loads((path / "manifest.json").read_text())
    assert set(manifest["splits"]) == {"train", "validation", "adaptation"}
    assert len(result["rounds"]) == 3 and not result["registry_updated"]
    for episode in manifest["splits"]["validation"]["episodes"]:
        assert set(episode["consumed"]) == {
            "round-0", "round-1", "round-2", "budget-1", "budget-4", "budget-16",
        }
    assert [row["limit"] for row in result["retrieval_budgets"]] == [1, 4, 16]
    for row in result["retrieval_budgets"]:
        assert [e["seed"] for e in row["episode_endings"]] == result["validation_seeds"]
        chosen = result["rounds"][result["retained_round"]]
        assert (row["limited_ticks"] > 0) == (row["peak_eligible"] > row["limit"])
        if row["limit"] >= chosen["memory_items"]:
            assert row["f1"] == chosen["f1"]
            assert row["memory_hit_rate"] == chosen["validation"]["memory_hit_rate"]
    retained = 0
    for item in result["rounds"]:
        root = path / "checkpoints" / item["checkpoint"]
        assert (root / "model.zip").exists() and (root / "memory.json").exists()
        if item["round"]:
            assert item["parent"] == retained
            assert item["timesteps"] > result["rounds"][retained]["timesteps"]
        if item["decision"] == "retain_candidate":
            retained = item["round"]
    assert retained == result["retained_round"]
    assert result["retained_f1"] == result["rounds"][retained]["f1"]
    for item in result["rounds"]:
        val = item["validation"]
        assert [e["seed"] for e in val["episode_endings"]] == result["validation_seeds"]
        assert sum(val["diagnostics"]["proposals"].values()) == val["total_ticks"]
        assert sum(item["memory_status"].values()) == item["memory_items"]
