"""Pre-registered validation + single locked test evaluation for P1-P3 upgrades (cyberimmune-exp-v2)."""
from __future__ import annotations

import argparse
import csv
import json
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy.orm import sessionmaker

from app.defense.reward import RewardWeights
from app.domain.enums import ModelStatus
from app.experiments.metrics import evaluate_policy_on_episodes
from app.experiments.pareto_audit import _compare_episode_outcomes
from app.experiments.provenance import (
    EXPERIMENT_SCHEMA_VERSION,
    build_provenance_record,
    collect_host_resources,
)
from app.experiments.report import get_git_commit
from app.experiments.runner import (
    _f1_missing_reason,
    _load_default_configs,
    _load_profile,
    _train_ppo,
    paired_stats,
    persist_experiment_summary,
)
from app.experiments.svg import render_comparison_bar_svg
from app.memory.bank import MemoryBank
from app.persistence.db import Base, build_engine
from app.persistence.models import ModelCheckpoint
from app.policy.checkpoint import save_checkpoint
from app.policy.promotion import (
    DEFAULT_PROMOTION_CRITERIA,
    promote_model_checkpoint,
    validation_gate,
)
from app.policy.training_worker import verify_deterministic_reload
from app.settings import get_settings
from app.simulation.splits import EpisodeManifest, episode_seed


def _agg(values: list[float | None]) -> tuple[float | None, float | None]:
    valid = [float(v) for v in values if v is not None]
    if not valid:
        return None, None
    return round(float(np.mean(valid)), 4), round(float(np.std(valid)), 4)


def _test_promotion_in_isolated_db(
    *,
    model_id: str,
    meta: dict[str, Any],
    seed: int,
    use_memory: bool,
    validation_summary: dict[str, Any],
    passed_gate: bool,
) -> tuple[bool, str]:
    """Verify real promote_model_checkpoint behavior on an isolated in-memory SQLite DB."""
    engine = build_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        with session_factory() as db:
            row = ModelCheckpoint(
                id=model_id,
                name=f"P1-P3 PPO (seed={seed})",
                status=ModelStatus.VALIDATED.value if passed_gate else ModelStatus.REJECTED_VALIDATION.value,
                algorithm="PPO",
                seed=seed,
                use_memory=use_memory,
                checksum=meta["checksum"],
                feature_schema_hash=meta["feature_schema_hash"],
                obs_signature=meta["obs_signature"],
                action_signature=meta["action_signature"],
                model_config_payload=meta["model_config"],
                library_versions=meta["library_versions"],
                validation_metrics=validation_summary,
            )
            db.add(row)
            db.commit()
            try:
                promote_model_checkpoint(
                    db,
                    model_id=model_id,
                    actor="audit_admin",
                    reason="Kiểm chứng tự động cổng duyệt AC20 trên SQLite cô lập",
                    trace_id=f"p1p3-gate-{seed}",
                )
                return True, "promoted_to_active"
            except ValueError as exc:
                return False, str(exc)
    finally:
        engine.dispose()


def run_p1_p3_study(
    *,
    profile_name: str = "smoke",
    output_root: Path | None = None,
    seeds_override: list[int] | None = None,
    train_timesteps_override: int | None = None,
    eval_episodes_override: int | None = None,
    test_episodes_override: int | None = None,
) -> dict[str, Any]:
    """
    Execute pre-registered validation + single locked final test evaluation on the P1-P3 upgraded system:
    - P1: Decoupled L7 core_api topology (cyberimmune-sim-v2)
    - P2: Proactive quiet-asset RESTORE in rules + value/memory-calibrated warm-start recover PPO
    - P3: Tightened L4 cosine threshold (0.92) + benign-tick anomaly query guard (0.35)
    """
    topo, layers, base_model_cfg = _load_default_configs()
    prof = _load_profile(profile_name)
    weights = RewardWeights(**prof.get("reward_weights", {}))
    seeds = (
        [int(s) for s in seeds_override]
        if seeds_override is not None
        else [int(s) for s in prof["seeds"]]
    )
    train_timesteps = (
        train_timesteps_override
        if train_timesteps_override is not None
        else int(prof["train_timesteps"])
    )
    val_eps = (
        eval_episodes_override
        if eval_episodes_override is not None
        else (2 if profile_name == "smoke" else min(20, int(prof.get("eval_episodes", 20))))
    )
    test_eps = (
        test_episodes_override
        if test_episodes_override is not None
        else (2 if profile_name == "smoke" else min(50, int(prof.get("eval_episodes", 50))))
    )
    max_ticks = int(prof.get("max_ticks", 40))
    layers.l1_simulation.max_ticks = max_ticks

    exp_id = f"p1p3-{profile_name}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    exp_dir = (output_root or get_settings().experiments_dir) / exp_id
    exp_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = exp_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    ckpt_root = exp_dir / "checkpoints"
    ckpt_root.mkdir(parents=True, exist_ok=True)

    audit = EpisodeManifest(exp_dir / "manifest.json", seeds, [a.id for a in topo.assets], max_ticks)
    cond_names = ("rules_p1_p3", "ppo_warm_recover_p1_p3", "ppo_warm_recover_p1_p3_masked")
    splits = ("validation", "test_known_variant", "test_novel")

    buckets: dict[str, dict[str, list[dict[str, Any]]]] = {
        sp: {cn: [] for cn in cond_names} for sp in splits
    }
    per_seed_rows: list[dict[str, Any]] = []
    checkpoint_audits: list[dict[str, Any]] = []
    memory_val_rows: list[dict[str, Any]] = []

    warm_cfg = base_model_cfg.model_copy(update={"imitate_rank": True, "imitate_recover": True})

    for block, seed in enumerate(seeds):
        model, bank, tr_sec, peak_ram = _train_ppo(
            topo=topo,
            layers=layers,
            model_cfg=warm_cfg,
            seed=seed,
            timesteps=train_timesteps,
            use_memory=True,
            reward_weights=weights,
            condition="train-warm-recover-p1p3",
            imitate_recover=True,
        )
        bank.frozen = True

        split_seed_map = {
            "validation": [episode_seed("validation", block, i) for i in range(val_eps)],
            "test_known_variant": [episode_seed("test_known_variant", block, i) for i in range(test_eps)],
            "test_novel": [episode_seed("test_novel", block, i) for i in range(test_eps)],
        }

        val_metrics_by_cond: dict[str, dict[str, Any]] = {}
        for sp in splits:
            ep_seeds = split_seed_map[sp]
            m_rules = evaluate_policy_on_episodes(
                topology_config=topo,
                layers_config=layers,
                split=sp,
                episode_seeds=ep_seeds,
                mode="rules",
                memory_bank=MemoryBank(frozen=True),
                mask_memory=True,
                manifest=audit,
                training_seed=seed,
                condition="rules_p1_p3",
                reward_weights=weights,
                max_ticks_override=max_ticks,
                collect_l7_diagnostics=(sp == "validation"),
            )
            m_ppo = evaluate_policy_on_episodes(
                topology_config=topo,
                layers_config=layers,
                split=sp,
                episode_seeds=ep_seeds,
                mode="ppo",
                ppo_model=model,
                memory_bank=bank,
                mask_memory=False,
                compare_memory=(sp == "validation"),
                manifest=audit,
                training_seed=seed,
                condition="ppo_warm_recover_p1_p3",
                reward_weights=weights,
                max_ticks_override=max_ticks,
                collect_l7_diagnostics=(sp == "validation"),
            )
            m_masked = evaluate_policy_on_episodes(
                topology_config=topo,
                layers_config=layers,
                split=sp,
                episode_seeds=ep_seeds,
                mode="ppo",
                ppo_model=model,
                memory_bank=bank,
                mask_memory=True,
                manifest=audit,
                training_seed=seed,
                condition="ppo_warm_recover_p1_p3_masked",
                reward_weights=weights,
                max_ticks_override=max_ticks,
            )

            if sp == "validation":
                val_metrics_by_cond = {
                    "rules_p1_p3": m_rules,
                    "ppo_warm_recover_p1_p3": m_ppo,
                    "ppo_warm_recover_p1_p3_masked": m_masked,
                }
                oc = _compare_episode_outcomes(m_ppo["episode_endings"], m_masked["episode_endings"])
                te = m_ppo["memory_effect_breakdown"]["transition_effects"]
                benign_st = m_ppo["memory_effect_breakdown"]["by_family"].get("benign_only", {})
                memory_val_rows.append(
                    {
                        "seed": seed,
                        "retrieved_rate": m_ppo["memory_hit_rate"],
                        "action_changed_rate": m_ppo["same_state_memory"]["all"]["change_rate"],
                        "outcome_improved_rate": oc["outcome_improved_rate"],
                        "outcome_degraded_rate": oc["outcome_degraded_rate"],
                        "outcome_unchanged_rate": oc["outcome_unchanged_rate"],
                        "helpful_target_hit": te["helpful_target_hit"],
                        "false_alarm_introduced": te["false_alarm_introduced"],
                        "disruption_escalated": te["disruption_escalated"],
                        "benign_ticks": int(benign_st.get("ticks", 0)),
                        "benign_hits": int(benign_st.get("hits", 0)),
                        "benign_changed": int(benign_st.get("changed", 0)),
                        "mean_episode_reward_delta": oc["mean_episode_reward_delta"],
                    }
                )

            for cname, m in (
                ("rules_p1_p3", m_rules),
                ("ppo_warm_recover_p1_p3", m_ppo),
                ("ppo_warm_recover_p1_p3_masked", m_masked),
            ):
                gate = validation_gate(m, m_rules) if sp == "validation" else None
                row = {
                    "split": sp,
                    "condition": cname,
                    "seed": seed,
                    "episodes": m["episodes_completed"],
                    "f1": m["f1"],
                    "f1_missing_reason": _f1_missing_reason(m),
                    "precision": m["precision"],
                    "recall": m["recall"],
                    "fpr": m["fpr"],
                    "miss_rate": m["miss_rate"],
                    "mean_availability": m["mean_availability"],
                    "resource_cost": m["resource_cost"],
                    "repeat_rate": m["repeat_rate"],
                    "memory_hit_rate": m["memory_hit_rate"],
                    "gate_passed": gate["passed"] if gate is not None else None,
                    "check_min_f1": gate["checks"]["min_f1"] if gate is not None else None,
                    "check_min_availability": gate["checks"]["min_availability"] if gate is not None else None,
                    "check_max_f1_drop": gate["checks"]["max_f1_drop_vs_baseline"] if gate is not None else None,
                    "train_seconds": tr_sec if cname != "rules_p1_p3" else 0.0,
                    "peak_ram_mb": peak_ram if cname != "rules_p1_p3" else 0.0,
                }
                buckets[sp][cname].append(row)
                per_seed_rows.append(row)

        # Save real checkpoint, verify deterministic reload, and test real promotion gate on isolated DB
        val_ppo = val_metrics_by_cond["ppo_warm_recover_p1_p3"]
        val_rules = val_metrics_by_cond["rules_p1_p3"]
        gate_res = validation_gate(val_ppo, val_rules)
        val_summary = {
            **gate_res,
            "train_seconds": tr_sec,
            "memory_items": len(bank.items),
            "ppo": val_ppo,
            "baseline_rules": val_rules,
        }
        model_id = f"p1p3-{profile_name}-s{seed}-{uuid.uuid4().hex[:6]}"
        meta = save_checkpoint(
            model_id=model_id,
            model=model,
            model_cfg=warm_cfg.for_job(seed=seed, total_timesteps=train_timesteps),
            seed=seed,
            use_memory=True,
            validation_metrics=val_summary,
            memory_bank=bank,
            checkpoints_root=ckpt_root,
        )
        reload_ok, _, _ = verify_deterministic_reload(
            model_id, model, topo, layers, checkpoints_root=ckpt_root
        )
        promoted_ok, promote_msg = _test_promotion_in_isolated_db(
            model_id=model_id,
            meta=meta,
            seed=seed,
            use_memory=True,
            validation_summary=val_summary,
            passed_gate=bool(gate_res["passed"]),
        )
        checkpoint_audits.append(
            {
                "seed": seed,
                "model_id": model_id,
                "checksum": meta["checksum"],
                "memory_items": len(bank.items),
                "f1": val_ppo["f1"],
                "mean_availability": val_ppo["mean_availability"],
                "baseline_rules_f1": val_rules["f1"],
                "baseline_rules_availability": val_rules["mean_availability"],
                "gate_passed": gate_res["passed"],
                "checks": gate_res["checks"],
                "deterministic_reload_passed": reload_ok,
                "isolated_db_promotion_passed": promoted_ok,
                "isolated_db_promotion_note": promote_msg,
            }
        )

    manifest = audit.finish()

    by_split_summary: dict[str, dict[str, Any]] = {}
    paired_differences: dict[str, Any] = {}
    for sp in splits:
        by_split_summary[sp] = {}
        for cn in cond_names:
            rows = buckets[sp][cn]
            f1_m, f1_s = _agg([r["f1"] for r in rows])
            av_m, av_s = _agg([r["mean_availability"] for r in rows])
            ms_m, ms_s = _agg([r["miss_rate"] for r in rows])
            fp_m, _ = _agg([r["fpr"] for r in rows])
            co_m, _ = _agg([r["resource_cost"] for r in rows])
            rp_m, _ = _agg([r["repeat_rate"] for r in rows])
            mh_m, _ = _agg([r["memory_hit_rate"] for r in rows])
            by_split_summary[sp][cn] = {
                "seeds_count": len(rows),
                "f1_valid": sum(r["f1"] is not None for r in rows),
                "f1_mean": f1_m,
                "f1_std": f1_s,
                "f1_missing_seeds": [r["seed"] for r in rows if r["f1"] is None],
                "f1_missing_reasons": {
                    str(r["seed"]): r["f1_missing_reason"] for r in rows if r["f1"] is None
                },
                "availability_mean": av_m,
                "availability_std": av_s,
                "miss_rate_mean": ms_m,
                "miss_rate_std": ms_s,
                "fpr_mean": fp_m,
                "resource_cost_mean": co_m,
                "repeat_rate_mean": rp_m,
                "memory_hit_rate_mean": mh_m,
                "gate_passed_count": sum(1 for r in rows if r["gate_passed"] is True) if sp == "validation" else None,
            }

        for metric in ("f1", "mean_availability", "miss_rate", "fpr"):
            paired_differences[f"{sp}_ppo_minus_rules_{metric}"] = paired_stats(
                buckets[sp]["ppo_warm_recover_p1_p3"],
                buckets[sp]["rules_p1_p3"],
                metric,
            )
            paired_differences[f"{sp}_mem_on_minus_masked_{metric}"] = paired_stats(
                buckets[sp]["ppo_warm_recover_p1_p3"],
                buckets[sp]["ppo_warm_recover_p1_p3_masked"],
                metric,
            )

    # Aggregate P3 memory 3-rate summary across validation seeds
    mem_val_summary = {
        "retrieved_rate_mean": _agg([r["retrieved_rate"] for r in memory_val_rows])[0],
        "action_changed_rate_mean": _agg([r["action_changed_rate"] for r in memory_val_rows])[0],
        "outcome_improved_rate_mean": _agg([r["outcome_improved_rate"] for r in memory_val_rows])[0],
        "outcome_degraded_rate_mean": _agg([r["outcome_degraded_rate"] for r in memory_val_rows])[0],
        "helpful_target_hit_total": sum(int(r["helpful_target_hit"]) for r in memory_val_rows),
        "false_alarm_introduced_total": sum(int(r["false_alarm_introduced"]) for r in memory_val_rows),
        "disruption_escalated_total": sum(int(r["disruption_escalated"]) for r in memory_val_rows),
        "benign_ticks_total": sum(int(r["benign_ticks"]) for r in memory_val_rows),
        "benign_hits_total": sum(int(r["benign_hits"]) for r in memory_val_rows),
        "benign_changed_total": sum(int(r["benign_changed"]) for r in memory_val_rows),
        "per_seed": memory_val_rows,
    }

    # Export CSV & SVG
    csv_fields = list(per_seed_rows[0].keys())
    with (exp_dir / "per_seed.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=csv_fields)
        w.writeheader()
        w.writerows(per_seed_rows)

    fig_path = fig_dir / "p1_p3_evaluation.svg"
    fig_path.write_text(
        render_comparison_bar_svg(
            title=f"Kiểm chứng P1–P3 (Validation & Locked Test · {profile_name})",
            subtitle=f"Topology={topo.domain_name} | L4 sim>={layers.l4_memory.min_similarity}, anom>={layers.l4_memory.min_anomaly_for_query} | AC20 giữ nguyên",
            groups=[
                {
                    "label": "Val: Rules",
                    "f1": by_split_summary["validation"]["rules_p1_p3"]["f1_mean"],
                    "avail": by_split_summary["validation"]["rules_p1_p3"]["availability_mean"],
                },
                {
                    "label": "Val: PPO",
                    "f1": by_split_summary["validation"]["ppo_warm_recover_p1_p3"]["f1_mean"],
                    "avail": by_split_summary["validation"]["ppo_warm_recover_p1_p3"]["availability_mean"],
                },
                {
                    "label": "Known: Rules",
                    "f1": by_split_summary["test_known_variant"]["rules_p1_p3"]["f1_mean"],
                    "avail": by_split_summary["test_known_variant"]["rules_p1_p3"]["availability_mean"],
                },
                {
                    "label": "Known: PPO",
                    "f1": by_split_summary["test_known_variant"]["ppo_warm_recover_p1_p3"]["f1_mean"],
                    "avail": by_split_summary["test_known_variant"]["ppo_warm_recover_p1_p3"]["availability_mean"],
                },
                {
                    "label": "Novel: Rules",
                    "f1": by_split_summary["test_novel"]["rules_p1_p3"]["f1_mean"],
                    "avail": by_split_summary["test_novel"]["rules_p1_p3"]["availability_mean"],
                },
                {
                    "label": "Novel: PPO",
                    "f1": by_split_summary["test_novel"]["ppo_warm_recover_p1_p3"]["f1_mean"],
                    "avail": by_split_summary["test_novel"]["ppo_warm_recover_p1_p3"]["availability_mean"],
                },
            ],
            metric_keys=[
                ("f1", "F1 TB", "#38bdf8"),
                ("avail", "Availability TB", "#4ade80"),
            ],
        ),
        encoding="utf-8",
    )

    gate_passed_total = sum(1 for c in checkpoint_audits if c["gate_passed"])
    reload_passed_total = sum(1 for c in checkpoint_audits if c["deterministic_reload_passed"])
    promoted_total = sum(1 for c in checkpoint_audits if c["isolated_db_promotion_passed"])
    total_episodes = len(seeds) * len(cond_names) * (val_eps + 2 * test_eps)

    summary: dict[str, Any] = {
        "schema_version": EXPERIMENT_SCHEMA_VERSION,
        "exp_id": exp_id,
        "suite": "p1_p3_upgrade",
        "profile": profile_name,
        "mode_label": "Simulation / Mô phỏng",
        "git_commit": get_git_commit(),
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "criteria_unmodified": dict(DEFAULT_PROMOTION_CRITERIA),
        "p1_p3_settings": {
            "topology_domain": topo.domain_name,
            "l5_proactive_restore": layers.l5_decision.proactive_restore,
            "l4_min_similarity": layers.l4_memory.min_similarity,
            "l4_min_anomaly_for_query": layers.l4_memory.min_anomaly_for_query,
            "imitate_rank": True,
            "imitate_recover": True,
        },
        "reward_weights": asdict(weights),
        "seeds": seeds,
        "train_timesteps": train_timesteps,
        "validation_episodes_per_seed": val_eps,
        "test_episodes_per_seed_per_split": test_eps,
        "total_episodes_completed": total_episodes,
        "split_overlap_passed": manifest["overlap_check"]["passed"],
        "gate_summary": {
            "total_checkpoints": len(checkpoint_audits),
            "gate_passed_count": gate_passed_total,
            "deterministic_reload_passed_count": reload_passed_total,
            "isolated_db_promotion_passed_count": promoted_total,
        },
        "checkpoints": checkpoint_audits,
        "by_split": by_split_summary,
        "paired_differences": paired_differences,
        "p3_memory_validation_diagnostics": mem_val_summary,
        "host_resources": collect_host_resources(),
        "provenance": build_provenance_record(
            exp_id=exp_id,
            suite="p1_p3_upgrade",
            profile=profile_name,
            seeds=seeds,
            manifest_path=exp_dir / "manifest.json",
            command_hint=f"uv run --offline python -m app.experiments.p1_p3_study --profile {profile_name}",
            extra={"criteria_unmodified": dict(DEFAULT_PROMOTION_CRITERIA)},
        ),
        "artifact_dir": str(exp_dir),
        "figures": [str(fig_path)],
    }
    (exp_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        f"# Kiểm chứng Nâng cấp P1–P3 trên Validation & Tập Test Khóa ({exp_id})",
        "",
        f"- **Chế độ:** `Simulation / Mô phỏng` | **Profile:** `{profile_name}` | **Seeds:** `{seeds}`",
        f"- **Cấu hình P1–P3:** `domain={topo.domain_name}`, `proactive_restore={layers.l5_decision.proactive_restore}`, `min_similarity={layers.l4_memory.min_similarity}`, `min_anomaly_for_query={layers.l4_memory.min_anomaly_for_query}`",
        f"- **Cổng duyệt AC20 (giữ nguyên):** `{DEFAULT_PROMOTION_CRITERIA}` | **Manifest overlap:** `{'ĐẠT' if manifest['overlap_check']['passed'] else 'LỖI'}`",
        f"- **Checkpoint vượt cổng AC20:** `{gate_passed_total}/{len(checkpoint_audits)}` | **Nạp lại tất định:** `{reload_passed_total}/{len(checkpoint_audits)}` | **Duyệt SQLite cô lập:** `{promoted_total}/{len(checkpoint_audits)}`",
        "",
        "## 1. Bảng kết quả theo Split (Validation & Locked Test)",
        "| Split | Điều kiện | F1 TB ± Std (hợp lệ) | Availability TB ± Std | Miss Rate TB | FPR TB | Memory Hit |",
        "|---|---|---|---|---|---|---|",
    ]
    for sp in splits:
        for cn in cond_names:
            d = by_split_summary[sp][cn]
            md.append(
                f"| `{sp}` | `{cn}` | {d['f1_mean'] if d['f1_mean'] is not None else 'N/A'} ± {d['f1_std'] if d['f1_std'] is not None else 'N/A'} ({d['f1_valid']}/{d['seeds_count']}) "
                f"| {d['availability_mean']} ± {d['availability_std']} | {d['miss_rate_mean']} | {d['fpr_mean']} | {d['memory_hit_rate_mean']} |"
            )
    md.extend(
        [
            "",
            "## 2. Chẩn đoán Bộ nhớ P3 trên Validation",
            f"- `retrieved_rate_mean={mem_val_summary['retrieved_rate_mean']}`, `action_changed_rate_mean={mem_val_summary['action_changed_rate_mean']}`, "
            f"`outcome_improved_rate_mean={mem_val_summary['outcome_improved_rate_mean']}`, `outcome_degraded_rate_mean={mem_val_summary['outcome_degraded_rate_mean']}`.",
            f"- `benign_only`: `{mem_val_summary['benign_hits_total']}/{mem_val_summary['benign_ticks_total']}` hits, `{mem_val_summary['benign_changed_total']}` lần đổi đề xuất; "
            f"`false_alarm_introduced={mem_val_summary['false_alarm_introduced_total']}`, `disruption_escalated={mem_val_summary['disruption_escalated_total']}`.",
        ]
    )
    (exp_dir / "report.md").write_text("\n".join(md), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="CyberImmune P1-P3 Validation + Locked Test Study")
    parser.add_argument("--profile", choices=["smoke", "research"], default="smoke")
    parser.add_argument("--timesteps", type=int, default=None)
    parser.add_argument("--eval-episodes", type=int, default=None)
    parser.add_argument("--test-episodes", type=int, default=None)
    parser.add_argument("--seeds", nargs="+", type=int, default=None)
    parser.add_argument("--no-persist", action="store_true")
    args = parser.parse_args()
    res = run_p1_p3_study(
        profile_name=args.profile,
        seeds_override=args.seeds,
        train_timesteps_override=args.timesteps,
        eval_episodes_override=args.eval_episodes,
        test_episodes_override=args.test_episodes,
    )
    if not args.no_persist:
        persist_experiment_summary(res, suite="p1_p3_upgrade", profile=args.profile, created_by="cli")
    print(json.dumps(res, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
