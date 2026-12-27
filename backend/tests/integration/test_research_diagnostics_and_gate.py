from __future__ import annotations

import json
from pathlib import Path

from app.experiments.gate_diagnostic import run_gate_diagnostic
from app.experiments.metrics import evaluate_policy_on_episodes
from app.experiments.runner import _load_default_configs, _train_ppo, run_abc_suite, run_arch_suite
from app.policy.promotion import DEFAULT_PROMOTION_CRITERIA
from app.simulation.splits import episode_seed


def test_memory_effect_breakdown_invariants() -> None:
    topo, layers, model_cfg = _load_default_configs()
    layers.l1_simulation.max_ticks = 20
    model, bank, _, _ = _train_ppo(
        topo=topo,
        layers=layers,
        model_cfg=model_cfg,
        seed=42,
        timesteps=256,
        use_memory=True,
    )
    bank.frozen = True
    eval_seeds = [episode_seed("test_known_variant", 0, i) for i in range(2)]
    metrics = evaluate_policy_on_episodes(
        topology_config=topo,
        layers_config=layers,
        split="test_known_variant",
        episode_seeds=eval_seeds,
        mode="ppo",
        ppo_model=model,
        memory_bank=bank,
        mask_memory=False,
        compare_memory=True,
        max_ticks_override=20,
    )
    breakdown = metrics["memory_effect_breakdown"]
    te = breakdown["transition_effects"]
    assert te["total_ticks"] == metrics["same_state_memory"]["all"]["ticks"]
    assert te["total_changed"] == metrics["same_state_memory"]["all"]["changed"]
    assert te["changed_on_hit"] + te["changed_without_hit"] == te["total_changed"]
    assert te["disruption_escalated_on_service_asset"] <= te["disruption_escalated"]
    assert breakdown["by_family"]


def test_abc_extended_metrics_and_missing_seed_diagnostics(tmp_path: Path) -> None:
    summary = run_abc_suite(
        profile_name="smoke",
        output_root=tmp_path,
        seeds_override=[42],
        train_timesteps_override=256,
        eval_episodes_override=2,
    )
    assert summary["split_overlap_passed"] is True
    assert "host_resources" in summary
    assert "memory_value_analysis" in summary
    assert "C_minus_B_miss_rate" in summary["paired_differences"]
    assert "C_minus_B_fpr" in summary["paired_differences"]
    assert "C_minus_B_novel_miss_rate" in summary["paired_differences"]
    assert "C_minus_C_off_miss_rate" in summary["paired_differences"]

    c_cond = summary["conditions"]["C_ppo_with_memory"]
    assert "inference_p50_ms_mean" in c_cond
    assert "inference_p95_ms_mean" in c_cond
    assert "novel_fpr_mean" in c_cond
    assert "novel_miss_rate_mean" in c_cond
    assert "f1_missing_seeds" in c_cond
    assert "f1_missing_reasons" in c_cond

    exp_dir = Path(summary["artifact_dir"])
    assert (exp_dir / "per_seed.csv").exists()
    assert (exp_dir / "report.md").exists()


def test_arch_suite_multi_seed_and_in_training_rss(tmp_path: Path) -> None:
    summary = run_arch_suite(
        profile_name="smoke",
        output_root=tmp_path,
        seeds_override=[42, 43],
        train_timesteps_override=256,
        eval_episodes_override=2,
    )
    assert summary["seeds"] == [42, 43]
    assert summary["rss_sample_interval_ms"] == 20
    assert len(summary["results"]) == 3
    assert len(summary["per_seed_results"]) == 6
    assert "host_resources" in summary
    for row in summary["results"]:
        assert row["seeds_count"] == 2
        assert row["rss_samples_total"] >= 2
        assert row["rss_before_mb_mean"] > 0
        assert row["peak_ram_mb"] >= row["rss_before_mb_mean"]
        assert row["rss_delta_peak_mb_max"] >= 0.0
    exp_dir = Path(summary["artifact_dir"])
    assert (exp_dir / "per_seed.csv").exists()
    assert (exp_dir / "report.md").exists()


def test_gate_diagnostic_saves_real_checkpoints_and_preserves_criteria(tmp_path: Path) -> None:
    summary = run_gate_diagnostic(
        profile_name="smoke",
        output_root=tmp_path,
        seeds_override=[42],
        train_timesteps_override=256,
        eval_episodes_override=3,
    )
    assert summary["criteria_unmodified"] == {
        "min_f1": 0.15,
        "min_availability": 0.65,
        "max_f1_drop_vs_baseline": 0.35,
    }
    assert summary["criteria_unmodified"] == DEFAULT_PROMOTION_CRITERIA
    assert summary["total_checkpoints_count"] == 3
    assert set(summary["by_regime"].keys()) == {
        "cold_no_memory",
        "cold_with_memory",
        "warm_imitate_rank",
    }
    assert "portal" in summary["baselines"]["baseline_rules"]["l7_availability_causes"]["services"]
    for ckpt in summary["checkpoints"]:
        assert ckpt["promotion_verification"] in {"promoted_active", "blocked_by_gate"}
        assert "l7_availability_causes" in ckpt
    exp_dir = Path(summary["artifact_dir"])
    saved = json.loads((exp_dir / "summary.json").read_text(encoding="utf-8"))
    assert saved["exp_id"] == summary["exp_id"]
    assert (exp_dir / "per_checkpoint.csv").exists()
    assert (exp_dir / "report.md").exists()

def test_gate_diagnostic_supports_reward_sweep_and_warm_only(tmp_path: Path) -> None:
    summary = run_gate_diagnostic(
        profile_name="smoke",
        output_root=tmp_path,
        seeds_override=[42],
        train_timesteps_override=256,
        eval_episodes_override=2,
        reward_w_disrupt_override=3.6,
        warm_only=True,
    )
    assert summary["reward_w_disrupt_override"] == 3.6
    assert summary["reward_weights"]["w_disrupt"] == 3.6
    assert summary["warm_only"] is True
    assert summary["total_checkpoints_count"] == 1
    assert set(summary["by_regime"]) == {"warm_imitate_rank"}
    assert summary["criteria_unmodified"] == DEFAULT_PROMOTION_CRITERIA
