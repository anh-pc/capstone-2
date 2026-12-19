import json
from pathlib import Path

import pytest

from app.experiments.reward_memory import run_experiment


def test_paired_validation_is_reproducible(tmp_path: Path) -> None:
    a = run_experiment(tmp_path / "first", [42], 256, 2)
    b = run_experiment(tmp_path / "second", [42], 256, 2)
    assert a == b
    assert a["training"]["old"] == a["scoring"]
    assert a["training"]["new"] == {**a["scoring"], "cooldown_penalty": 0.15}
    rows = a["rows"]
    assert len(rows) == 7
    for name in ("old", "new"):
        assert rows[name + "_B"][0]["stored_items"] == 0
        c, off = rows[name + "_C"][0], rows[name + "_C_off"][0]
        assert c["policy_sha256"] == off["policy_sha256"]
        assert off["memory_hit_rate"] == 0 and c["same_state"] is not None
        assert c["actual_steps"] == 256
    manifest = json.loads((tmp_path / "first" / "manifest.json").read_text(encoding="utf8"))
    assert manifest["overlap_check"]["passed"]
    assert set(manifest["splits"]) == {"train", "validation"}
    for episode in manifest["splits"]["validation"]["episodes"]:
        assert set(episode["end_reasons"]) == set(rows)
    assert a["paired"]["new_C-old_C"]["mean_episode_reward"]["valid_pairs"] == 1
    with pytest.raises(FileExistsError):
        run_experiment(tmp_path / "first", [42], 256, 2)
