"""Pre-registered Validation Pareto, Counterfactual Availability Ceiling & WP3 Memory Audit.

Strictly operates on `train` and `validation` splits ONLY (never touches test splits).
Preserves unmodified DEFAULT_PROMOTION_CRITERIA (min_f1=0.15, min_availability=0.65, max_f1_drop=0.35).
"""
from __future__ import annotations

import argparse
import csv
import json
import uuid
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.defense.reward import RewardWeights
from app.defense.signals import SignalPolicy
from app.domain.enums import ACTION_ORDER, ActionType
from app.experiments.metrics import evaluate_policy_on_episodes
from app.experiments.provenance import (
    EXPERIMENT_SCHEMA_VERSION,
    build_provenance_record,
    collect_host_resources,
)
from app.experiments.report import get_git_commit
from app.experiments.runner import (
    _agg_stats,
    _f1_missing_reason,
    _load_default_configs,
    _load_profile,
    _train_ppo,
    paired_stats,
)
from app.experiments.svg import render_pareto_scatter_svg, render_threshold_curve_svg
from app.memory.bank import MemoryBank
from app.policy.promotion import DEFAULT_PROMOTION_CRITERIA, validation_gate
from app.settings import get_settings
from app.simulation.splits import EpisodeManifest, episode_seed
from app.simulation.topology import L7DependencyConfig


class _PassiveMonitorPolicy:
    """Counterfactual zero-intervention baseline (always MONITOR on slot 0)."""

    def predict(self, _obs: np.ndarray, deterministic: bool = True) -> tuple[int, None]:
        return ACTION_ORDER.index(ActionType.MONITOR), None


def _compare_episode_outcomes(
    ep_on: list[dict[str, Any]],
    ep_off: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compare independent paired validation episodes: unmasked memory vs masked memory."""
    by_seed_on = {int(e["seed"]): e for e in ep_on}
    by_seed_off = {int(e["seed"]): e for e in ep_off}
    common = sorted(by_seed_on.keys() & by_seed_off.keys())
    improved = degraded = unchanged = 0
    reward_deltas: list[float] = []
    unresolved_deltas: list[int] = []
    for s in common:
        a, b = by_seed_on[s], by_seed_off[s]
        reward_deltas.append(float(a["reward"]) - float(b["reward"]))
        unresolved_deltas.append(int(a["unresolved"]) - int(b["unresolved"]))
        # Outcome improved if fewer unresolved incidents, or same unresolved with strictly higher reward (> 0.05)
        a_better = (a["unresolved"] < b["unresolved"]) or (
            a["unresolved"] == b["unresolved"] and a["reward"] > b["reward"] + 0.05
        )
        b_better = (b["unresolved"] < a["unresolved"]) or (
            a["unresolved"] == b["unresolved"] and b["reward"] > a["reward"] + 0.05
        )
        if a_better:
            improved += 1
        elif b_better:
            degraded += 1
        else:
            unchanged += 1
    total = max(1, len(common))
    return {
        "episodes_paired": len(common),
        "improved": improved,
        "degraded": degraded,
        "unchanged": unchanged,
        "outcome_improved_rate": round(improved / total, 4) if common else None,
        "outcome_degraded_rate": round(degraded / total, 4) if common else None,
        "outcome_unchanged_rate": round(unchanged / total, 4) if common else None,
        "mean_episode_reward_delta": round(float(np.mean(reward_deltas)), 4) if reward_deltas else None,
        "mean_unresolved_delta": round(float(np.mean(unresolved_deltas)), 4) if unresolved_deltas else None,
    }


def run_pareto_audit(
    *,
    profile_name: str = "smoke",
    output_root: Path | None = None,
    seeds_override: list[int] | None = None,
    train_timesteps_override: int | None = None,
    eval_episodes_override: int | None = None,
) -> dict[str, Any]:
    """Run WP2 counterfactual availability ceiling + Validation Pareto + H1 + WP3 memory threshold study."""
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
    default_eps = 4 if profile_name == "smoke" else min(20, int(prof.get("eval_episodes", 20)))
    eval_eps = eval_episodes_override if eval_episodes_override is not None else default_eps
    max_ticks = int(prof.get("max_ticks", 40))
    layers.l1_simulation.max_ticks = max_ticks

    exp_id = f"pareto-{profile_name}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    exp_dir = (output_root or get_settings().experiments_dir) / exp_id
    exp_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = exp_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # PART 1: Controlled Counterfactual Availability Ceiling (Validation block 0)
    # ------------------------------------------------------------------
    cf_val_seeds = [episode_seed("validation", 0, i) for i in range(eval_eps)]
    short_restrict_layers = layers.model_copy(deep=True)
    short_restrict_layers.l7_response.isolation_duration_ticks = 2

    coupled_topo = topo.model_copy(deep=True)
    for svc in coupled_topo.l7_services:
        if svc.id == "core_api" and not any(d.target == "db-01" for d in svc.dependencies):
            svc.dependencies.append(L7DependencyConfig(source="api-01", target="db-01"))

    decoupled_topo = topo.model_copy(deep=True)
    for svc in decoupled_topo.l7_services:
        if svc.id == "core_api":
            svc.dependencies = [d for d in svc.dependencies if d.target != "db-01"]

    cf_rules = evaluate_policy_on_episodes(
        topology_config=coupled_topo,
        layers_config=layers,
        split="validation",
        episode_seeds=cf_val_seeds,
        mode="rules",
        memory_bank=MemoryBank(frozen=True),
        mask_memory=True,
        reward_weights=weights,
        max_ticks_override=max_ticks,
        collect_l7_diagnostics=True,
    )

    cf_specs: list[tuple[str, str, Any, Any, Any, str]] = [
        (
            "cf_passive_monitor",
            "ppo",
            _PassiveMonitorPolicy(),
            coupled_topo,
            layers,
            "Không phản ứng (luôn MONITOR) — cô lập thiệt hại thuần từ Red",
        ),
        (
            "cf_rules_default",
            "rules",
            None,
            coupled_topo,
            layers,
            "Baseline luật A_rules trên topology & thời lượng hạn chế ghép chặt (v1)",
        ),
        (
            "cf_rank_default",
            "ppo",
            SignalPolicy(ranked=True, recover=False),
            coupled_topo,
            layers,
            "SignalPolicy Rank (không khôi phục tài sản yên tĩnh)",
        ),
        (
            "cf_rank_recover",
            "ppo",
            SignalPolicy(ranked=True, recover=True),
            coupled_topo,
            layers,
            "SignalPolicy Rank + Recover (chủ động RESTORE tài sản suy giảm yên tĩnh)",
        ),
        (
            "cf_short_restriction",
            "ppo",
            SignalPolicy(ranked=True, recover=True),
            coupled_topo,
            short_restrict_layers,
            "Counterfactual rút ngắn thời lượng phản ứng L7 (isolation 6→2 tick, restrict 3→1 tick) + Rank Recover",
        ),
        (
            "cf_decoupled_core_api",
            "ppo",
            SignalPolicy(ranked=True, recover=True),
            decoupled_topo,
            layers,
            "Counterfactual tách core_api (0.3) khỏi phụ thuộc trực tiếp db-01",
        ),
    ]

    counterfactual_ceiling: list[dict[str, Any]] = []
    for cf_name, mode, policy_obj, cf_topo, cf_layers, desc in cf_specs:
        m = (
            cf_rules
            if cf_name == "cf_rules_default"
            else evaluate_policy_on_episodes(
                topology_config=cf_topo,
                layers_config=cf_layers,
                split="validation",
                episode_seeds=cf_val_seeds,
                mode=mode,
                ppo_model=policy_obj,
                memory_bank=MemoryBank(frozen=True),
                mask_memory=True,
                reward_weights=weights,
                max_ticks_override=max_ticks,
                collect_l7_diagnostics=True,
            )
        )
        gate = validation_gate(m, cf_rules)
        counterfactual_ceiling.append(
            {
                "id": cf_name,
                "description": desc,
                "f1": m["f1"],
                "f1_missing_reason": _f1_missing_reason(m),
                "mean_availability": m["mean_availability"],
                "miss_rate": m["miss_rate"],
                "fpr": m["fpr"],
                "resource_cost": m["resource_cost"],
                "gate_passed": gate["passed"],
                "gate_checks": gate["checks"],
                "end_reasons": {k: v["episodes"] for k, v in m["by_end"].items()},
                "l7_availability_causes": m["l7_availability_causes"],
            }
        )

    # ------------------------------------------------------------------
    # PART 2: Paired Multi-Seed Validation Pareto + Falsifiable Hypothesis H1
    # ------------------------------------------------------------------
    audit = EpisodeManifest(exp_dir / "manifest.json", seeds, [a.id for a in topo.assets], max_ticks)
    candidate_names = (
        "rules_baseline",
        "ppo_cold_no_mem",
        "ppo_cold_with_mem",
        "ppo_warm_rank",
        "ppo_warm_recover_H1",
    )
    cand_buckets: dict[str, list[dict[str, Any]]] = {name: [] for name in candidate_names}
    per_seed_pareto: list[dict[str, Any]] = []
    warm_seed0_model: Any | None = None
    warm_seed0_bank: MemoryBank | None = None

    for block, seed in enumerate(seeds):
        val_seeds = [episode_seed("validation", block, i) for i in range(eval_eps)]

        m_rules = evaluate_policy_on_episodes(
            topology_config=topo,
            layers_config=layers,
            split="validation",
            episode_seeds=val_seeds,
            mode="rules",
            memory_bank=MemoryBank(frozen=True),
            mask_memory=True,
            manifest=audit,
            training_seed=seed,
            condition="rules_baseline",
            reward_weights=weights,
            max_ticks_override=max_ticks,
        )

        # Train 4 PPO regimes with identical budget & seed
        model_b, _, t_b, ram_b = _train_ppo(
            topo=topo,
            layers=layers,
            model_cfg=base_model_cfg.model_copy(update={"imitate_rank": False}),
            seed=seed,
            timesteps=train_timesteps,
            use_memory=False,
            reward_weights=weights,
            condition="train-cold-b",
        )
        model_c, bank_c, t_c, ram_c = _train_ppo(
            topo=topo,
            layers=layers,
            model_cfg=base_model_cfg.model_copy(update={"imitate_rank": False}),
            seed=seed,
            timesteps=train_timesteps,
            use_memory=True,
            reward_weights=weights,
            condition="train-cold-c",
        )
        bank_c.frozen = True

        model_warm, bank_warm, t_warm, ram_warm = _train_ppo(
            topo=topo,
            layers=layers,
            model_cfg=base_model_cfg.model_copy(update={"imitate_rank": True}),
            seed=seed,
            timesteps=train_timesteps,
            use_memory=True,
            reward_weights=weights,
            condition="train-warm-rank",
            imitate_recover=False,
        )
        bank_warm.frozen = True
        if warm_seed0_model is None:
            warm_seed0_model = model_warm
            warm_seed0_bank = bank_warm

        model_h1, bank_h1, t_h1, ram_h1 = _train_ppo(
            topo=topo,
            layers=layers,
            model_cfg=base_model_cfg.model_copy(update={"imitate_rank": True}),
            seed=seed,
            timesteps=train_timesteps,
            use_memory=True,
            reward_weights=weights,
            condition="train-warm-recover-H1",
            imitate_recover=True,
        )
        bank_h1.frozen = True

        specs = [
            ("rules_baseline", m_rules, 0.0, 0.0),
            (
                "ppo_cold_no_mem",
                evaluate_policy_on_episodes(
                    topology_config=topo,
                    layers_config=layers,
                    split="validation",
                    episode_seeds=val_seeds,
                    mode="ppo",
                    ppo_model=model_b,
                    memory_bank=MemoryBank(frozen=True),
                    mask_memory=True,
                    manifest=audit,
                    training_seed=seed,
                    condition="ppo_cold_no_mem",
                    reward_weights=weights,
                    max_ticks_override=max_ticks,
                ),
                t_b,
                ram_b,
            ),
            (
                "ppo_cold_with_mem",
                evaluate_policy_on_episodes(
                    topology_config=topo,
                    layers_config=layers,
                    split="validation",
                    episode_seeds=val_seeds,
                    mode="ppo",
                    ppo_model=model_c,
                    memory_bank=bank_c,
                    mask_memory=False,
                    compare_memory=True,
                    manifest=audit,
                    training_seed=seed,
                    condition="ppo_cold_with_mem",
                    reward_weights=weights,
                    max_ticks_override=max_ticks,
                ),
                t_c,
                ram_c,
            ),
            (
                "ppo_warm_rank",
                evaluate_policy_on_episodes(
                    topology_config=topo,
                    layers_config=layers,
                    split="validation",
                    episode_seeds=val_seeds,
                    mode="ppo",
                    ppo_model=model_warm,
                    memory_bank=bank_warm,
                    mask_memory=False,
                    compare_memory=True,
                    manifest=audit,
                    training_seed=seed,
                    condition="ppo_warm_rank",
                    reward_weights=weights,
                    max_ticks_override=max_ticks,
                ),
                t_warm,
                ram_warm,
            ),
            (
                "ppo_warm_recover_H1",
                evaluate_policy_on_episodes(
                    topology_config=topo,
                    layers_config=layers,
                    split="validation",
                    episode_seeds=val_seeds,
                    mode="ppo",
                    ppo_model=model_h1,
                    memory_bank=bank_h1,
                    mask_memory=False,
                    compare_memory=True,
                    manifest=audit,
                    training_seed=seed,
                    condition="ppo_warm_recover_H1",
                    reward_weights=weights,
                    max_ticks_override=max_ticks,
                ),
                t_h1,
                ram_h1,
            ),
        ]

        for cname, m, tr_sec, peak_ram in specs:
            gate = validation_gate(m, m_rules)
            row = {
                "candidate": cname,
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
                "gate_passed": gate["passed"],
                "check_min_f1": gate["checks"]["min_f1"],
                "check_min_availability": gate["checks"]["min_availability"],
                "check_max_f1_drop": gate["checks"]["max_f1_drop_vs_baseline"],
                "end_critical_compromise": m["by_end"]["critical_compromise"]["episodes"],
                "end_max_ticks": m["by_end"]["max_ticks"]["episodes"],
                "defensive_outcomes": m["diagnostics"]["defensive_outcomes"],
                "proposals": m["diagnostics"]["proposals"],
                "train_seconds": tr_sec,
                "peak_ram_mb": peak_ram,
            }
            cand_buckets[cname].append(row)
            per_seed_pareto.append(row)

    manifest = audit.finish()

    pareto_summary: list[dict[str, Any]] = []
    for cname in candidate_names:
        rows = cand_buckets[cname]
        f1_m, f1_s = _agg_stats([r["f1"] for r in rows])
        av_m, av_s = _agg_stats([r["mean_availability"] for r in rows])
        ms_m, ms_s = _agg_stats([r["miss_rate"] for r in rows])
        fp_m, _ = _agg_stats([r["fpr"] for r in rows])
        co_m, _ = _agg_stats([r["resource_cost"] for r in rows])
        rp_m, _ = _agg_stats([r["repeat_rate"] for r in rows])
        outcomes_total: Counter[str] = Counter()
        for r in rows:
            outcomes_total.update(r["defensive_outcomes"])
        pareto_summary.append(
            {
                "candidate": cname,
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
                "gate_passed_count": sum(1 for r in rows if r["gate_passed"]),
                "passed_min_f1_count": sum(1 for r in rows if r["check_min_f1"] is True),
                "passed_min_availability_count": sum(1 for r in rows if r["check_min_availability"] is True),
                "end_critical_compromise_total": sum(int(r["end_critical_compromise"]) for r in rows),
                "end_max_ticks_total": sum(int(r["end_max_ticks"]) for r in rows),
                "l6_defensive_outcomes": dict(outcomes_total),
            }
        )

    paired_h1 = {
        metric_key: paired_stats(
            cand_buckets["ppo_warm_recover_H1"],
            cand_buckets["ppo_warm_rank"],
            metric_key,
        )
        for metric_key in ("mean_availability", "f1", "miss_rate", "fpr", "resource_cost")
    }
    h1_avail_delta = paired_h1["mean_availability"]["mean"]
    h1_gate_passes = sum(1 for r in cand_buckets["ppo_warm_recover_H1"] if r["gate_passed"])
    h1_verdict = {
        "hypothesis": (
            "H1: Khởi tạo actor PPO từ SignalPolicy(ranked=True, recover=True) trên split train "
            "cải thiện availability trên validation so với warm_imitate_rank mà vẫn giữ F1 >= 0.15 "
            "dưới cổng AC20 giữ nguyên."
        ),
        "availability_delta_mean": h1_avail_delta,
        "f1_delta_mean": paired_h1["f1"]["mean"],
        "miss_rate_delta_mean": paired_h1["miss_rate"]["mean"],
        "gate_passed_seeds": h1_gate_passes,
        "total_seeds": len(seeds),
        "outcome": (
            "passed_gate"
            if h1_gate_passes > 0
            else (
                "improved_availability_still_below_gate"
                if (h1_avail_delta is not None and h1_avail_delta > 0.005)
                else "no_meaningful_availability_gain_reject_H1"
            )
        ),
    }

    # ------------------------------------------------------------------
    # PART 3: WP3 Memory Threshold / Top-K Sensitivity & 3 Independent Rates
    # ------------------------------------------------------------------
    assert warm_seed0_model is not None and warm_seed0_bank is not None
    sens_val_seeds = cf_val_seeds
    # Reference masked rollout once on the exact same validation seeds for independent outcome comparison
    warm_masked_ref = evaluate_policy_on_episodes(
        topology_config=topo,
        layers_config=layers,
        split="validation",
        episode_seeds=sens_val_seeds,
        mode="ppo",
        ppo_model=warm_seed0_model,
        memory_bank=warm_seed0_bank,
        mask_memory=True,
        reward_weights=weights,
        max_ticks_override=max_ticks,
    )

    threshold_rows: list[dict[str, Any]] = []
    stratum_totals: dict[str, dict[str, int]] = {}
    for top_k in (1, 3):
        for sim_thr in (0.60, 0.72, 0.85, 0.92):
            cfg_layers = layers.model_copy(deep=True)
            cfg_layers.l4_memory.top_k = top_k
            cfg_layers.l4_memory.min_similarity = sim_thr
            m_on = evaluate_policy_on_episodes(
                topology_config=topo,
                layers_config=cfg_layers,
                split="validation",
                episode_seeds=sens_val_seeds,
                mode="ppo",
                ppo_model=warm_seed0_model,
                memory_bank=warm_seed0_bank,
                mask_memory=False,
                compare_memory=True,
                reward_weights=weights,
                max_ticks_override=max_ticks,
            )
            outcome_cmp = _compare_episode_outcomes(
                m_on["episode_endings"], warm_masked_ref["episode_endings"]
            )
            te = m_on["memory_effect_breakdown"]["transition_effects"]
            if top_k == 3 and sim_thr == 0.72:
                for fam, fstats in m_on["memory_effect_breakdown"]["by_family"].items():
                    stratum_key = (
                        "known_variant"
                        if fam in {"privilege_drift", "service_degradation"}
                        else fam
                    )
                    bucket = stratum_totals.setdefault(
                        stratum_key, {"ticks": 0, "hits": 0, "changed": 0, "changed_on_hit": 0}
                    )
                    for k in ("ticks", "hits", "changed", "changed_on_hit"):
                        bucket[k] += int(fstats[k])

            threshold_rows.append(
                {
                    "policy": "ppo_warm_rank",
                    "top_k": top_k,
                    "min_similarity": sim_thr,
                    "retrieved_rate": m_on["memory_hit_rate"],
                    "action_changed_rate": m_on["same_state_memory"]["all"]["change_rate"],
                    "outcome_improved_rate": outcome_cmp["outcome_improved_rate"],
                    "outcome_degraded_rate": outcome_cmp["outcome_degraded_rate"],
                    "outcome_unchanged_rate": outcome_cmp["outcome_unchanged_rate"],
                    "f1": m_on["f1"],
                    "mean_availability": m_on["mean_availability"],
                    "miss_rate": m_on["miss_rate"],
                    "fpr": m_on["fpr"],
                    "helpful_target_hit": te["helpful_target_hit"],
                    "false_alarm_introduced": te["false_alarm_introduced"],
                    "disruption_escalated": te["disruption_escalated"],
                    "mean_episode_reward_delta": outcome_cmp["mean_episode_reward_delta"],
                }
            )

    stratum_conclusions: dict[str, Any] = {}
    for stratum in ("repeated_anomaly", "known_variant", "benign_only"):
        st = stratum_totals.get(stratum)
        if not st or st["ticks"] == 0:
            stratum_conclusions[stratum] = {"status": "chưa đủ bằng chứng", "ticks": 0}
        else:
            hit_r = round(st["hits"] / st["ticks"], 4)
            chg_r = round(st["changed"] / st["ticks"], 4)
            stratum_conclusions[stratum] = {
                **st,
                "retrieved_rate": hit_r,
                "action_changed_rate": chg_r,
                "conclusion": (
                    "Có truy xuất và có đổi đề xuất nhưng cần đối chiếu tỷ lệ cải thiện episode độc lập"
                    if st["changed"] > 0
                    else "Có truy xuất nhưng chưa đổi đề xuất trên validation — chưa đủ bằng chứng lợi ích"
                ),
            }
    stratum_conclusions["novel"] = {
        "status": "N/A trên validation (tập Novel tách riêng ở test_novel)",
        "conclusion": "Chưa đủ bằng chứng cải thiện tổng quát; không tối ưu theo tập test.",
    }

    # Save CSVs & SVGs
    flat_pareto_fields = [
        "candidate", "seed", "episodes", "f1", "f1_missing_reason", "fpr", "miss_rate",
        "mean_availability", "resource_cost", "repeat_rate", "memory_hit_rate",
        "gate_passed", "check_min_f1", "check_min_availability", "check_max_f1_drop",
        "end_critical_compromise", "end_max_ticks", "train_seconds", "peak_ram_mb",
    ]
    with (exp_dir / "pareto_table.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=flat_pareto_fields)
        w.writeheader()
        for r in per_seed_pareto:
            w.writerow({k: r[k] for k in flat_pareto_fields})

    with (exp_dir / "memory_sensitivity.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(threshold_rows[0].keys()))
        w.writeheader()
        w.writerows(threshold_rows)

    scatter_points = [
        {
            "label": row["candidate"],
            "f1": row["f1_mean"],
            "availability": row["availability_mean"] or 0.0,
            "availability_std": row["availability_std"],
        }
        for row in pareto_summary
    ] + [
        {
            "label": cf["id"],
            "f1": cf["f1"],
            "availability": cf["mean_availability"],
        }
        for cf in counterfactual_ceiling
        if cf["id"] in {"cf_passive_monitor", "cf_rank_recover", "cf_decoupled_core_api"}
    ]
    pareto_svg_path = fig_dir / "pareto_validation.svg"
    pareto_svg_path.write_text(
        render_pareto_scatter_svg(
            title=f"Validation Pareto F1–Availability ({profile_name}) · Simulation / Mô phỏng",
            subtitle=f"Seeds={seeds} | {eval_eps} val ep/seed | AC20 gate giữ nguyên (F1≥0.15, Avail≥0.65)",
            points=scatter_points,
        ),
        encoding="utf-8",
    )

    top3_rows = [r for r in threshold_rows if r["top_k"] == 3]
    mem_svg_path = fig_dir / "memory_threshold_curve.svg"
    mem_svg_path.write_text(
        render_threshold_curve_svg(
            title=f"WP3: Ba tỷ lệ độc lập theo ngưỡng min_similarity ({profile_name})",
            subtitle="Tách biệt: Retrieved vs Action Changed (cùng trạng thái) vs Outcome Improved (episode độc lập)",
            rows=top3_rows,
        ),
        encoding="utf-8",
    )

    summary: dict[str, Any] = {
        "schema_version": EXPERIMENT_SCHEMA_VERSION,
        "exp_id": exp_id,
        "suite": "pareto_audit",
        "profile": profile_name,
        "mode_label": "Simulation / Mô phỏng",
        "git_commit": get_git_commit(),
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "criteria_unmodified": dict(DEFAULT_PROMOTION_CRITERIA),
        "reward_weights": asdict(weights),
        "seeds": seeds,
        "train_timesteps": train_timesteps,
        "validation_episodes_per_seed": eval_eps,
        "split_overlap_passed": manifest["overlap_check"]["passed"],
        "counterfactual_ceiling": counterfactual_ceiling,
        "pareto_summary": pareto_summary,
        "paired_differences": paired_h1,
        "hypothesis_H1_verdict": h1_verdict,
        "memory_sensitivity": threshold_rows,
        "memory_stratum_conclusions": stratum_conclusions,
        "host_resources": collect_host_resources(),
        "provenance": build_provenance_record(
            exp_id=exp_id,
            suite="pareto_audit",
            profile=profile_name,
            seeds=seeds,
            manifest_path=exp_dir / "manifest.json",
            command_hint=f"uv run --offline python -m app.experiments.pareto_audit --profile {profile_name}",
            extra={"criteria_unmodified": dict(DEFAULT_PROMOTION_CRITERIA)},
        ),
        "artifact_dir": str(exp_dir),
        "figures": [str(pareto_svg_path), str(mem_svg_path)],
    }
    (exp_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        f"# Kiểm toán Validation Pareto, Trần Khả Dụng & Bộ Nhớ ({exp_id})",
        "",
        f"- **Chế độ:** `Simulation / Mô phỏng` | **Profile:** `{profile_name}` | **Seeds:** `{seeds}` | **Val ep/seed:** `{eval_eps}`",
        f"- **Cổng duyệt AC20 (giữ nguyên):** `{DEFAULT_PROMOTION_CRITERIA}` | **Manifest overlap:** `{'ĐẠT' if manifest['overlap_check']['passed'] else 'LỖI'}`",
        "",
        "## 1. Phân rã Trần Khả Dụng bằng Counterfactual có kiểm soát (WP2)",
        "| Counterfactual | F1 | Availability | Miss Rate | FPR | Portal cap | CoreAPI cap | Đạt gate | Mô tả |",
        "|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for cf in counterfactual_ceiling:
        svcs = cf["l7_availability_causes"]["services"]
        md.append(
            f"| `{cf['id']}` | {cf['f1'] if cf['f1'] is not None else 'N/A'} | {cf['mean_availability']} "
            f"| {cf['miss_rate']} | {cf['fpr']} | {svcs['portal']['mean_capacity']} "
            f"| {svcs['core_api']['mean_capacity']} | {cf['gate_passed']} | {cf['description']} |"
        )
    md.extend(
        [
            "",
            "## 2. Bảng Validation Pareto ghép cặp & Giả thuyết H1 (`ppo_warm_recover_H1`)",
            "| Ứng viên | F1 TB ± Std (hợp lệ) | Availability TB ± Std | Miss Rate TB | FPR | Repeat Rate | Đạt AC20 | Seed thiếu F1 |",
            "|---|---|---|---|---|---|---|---|",
        ]
    )
    for row in pareto_summary:
        miss_s = ", ".join(map(str, row["f1_missing_seeds"])) or "—"
        md.append(
            f"| `{row['candidate']}` | {row['f1_mean'] if row['f1_mean'] is not None else 'N/A'} ± "
            f"{row['f1_std'] if row['f1_std'] is not None else 'N/A'} ({row['f1_valid']}/{row['seeds_count']}) "
            f"| {row['availability_mean']} ± {row['availability_std']} | {row['miss_rate_mean']} "
            f"| {row['fpr_mean']} | {row['repeat_rate_mean']} "
            f"| {row['gate_passed_count']}/{row['seeds_count']} | {miss_s} |"
        )
    md.extend(
        [
            "",
            f"- **Kết luận H1 (`ppo_warm_recover_H1` trừ `ppo_warm_rank`):** ΔAvailability=`{h1_verdict['availability_delta_mean']}`, "
            f"ΔF1=`{h1_verdict['f1_delta_mean']}`, ΔMiss=`{h1_verdict['miss_rate_delta_mean']}`, "
            f"Đạt gate=`{h1_verdict['gate_passed_seeds']}/{h1_verdict['total_seeds']}` → `{h1_verdict['outcome']}`.",
            "",
            "## 3. WP3: Đường cong ngưỡng bộ nhớ (3 tỷ lệ độc lập trên Validation)",
            "| top_k | min_similarity | Retrieved | Action Changed | Outcome Improved | Outcome Degraded | Helpful | False Alarm | Disruption+ |",
            "|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for tr in threshold_rows:
        md.append(
            f"| {tr['top_k']} | {tr['min_similarity']} | {tr['retrieved_rate']} | {tr['action_changed_rate']} "
            f"| {tr['outcome_improved_rate']} | {tr['outcome_degraded_rate']} "
            f"| {tr['helpful_target_hit']} | {tr['false_alarm_introduced']} | {tr['disruption_escalated']} |"
        )
    (exp_dir / "report.md").write_text("\n".join(md), encoding="utf-8")
    return summary


def main() -> None:
    from app.experiments.runner import persist_experiment_summary

    parser = argparse.ArgumentParser(description="CyberImmune Validation Pareto & Memory Audit")
    parser.add_argument("--profile", choices=["smoke", "research"], default="smoke")
    parser.add_argument("--timesteps", type=int, default=None)
    parser.add_argument("--eval-episodes", type=int, default=None)
    parser.add_argument("--seeds", nargs="+", type=int, default=None)
    parser.add_argument("--no-persist", action="store_true")
    args = parser.parse_args()
    res = run_pareto_audit(
        profile_name=args.profile,
        seeds_override=args.seeds,
        train_timesteps_override=args.timesteps,
        eval_episodes_override=args.eval_episodes,
    )
    if not args.no_persist:
        persist_experiment_summary(res, suite="pareto_audit", profile=args.profile, created_by="cli")
    print(json.dumps(res, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
