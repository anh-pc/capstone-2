from __future__ import annotations

import argparse
import csv
import gc
import hashlib
import json
import threading
import time
import uuid
from collections import Counter
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import psutil
import yaml

from app.defense.reward import RewardWeights
from app.experiments.metrics import evaluate_policy_on_episodes
from app.experiments.provenance import (
    EXPERIMENT_SCHEMA_VERSION,
    build_provenance_record,
    collect_host_resources,
)
from app.experiments.report import get_git_commit
from app.experiments.svg import render_comparison_bar_svg
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MemoryBank
from app.memory.snapshot import encode_bank
from app.policy.builder import build_ppo_model
from app.policy.checkpoint import load_verified_checkpoint, save_checkpoint
from app.policy.inspector import inspect_ppo_model
from app.policy.model_config import MODEL_PRESETS, ModelInnerConfig, ModelLayerConfig
from app.settings import CONFIGS_ROOT, get_settings
from app.simulation.env import CyberImmuneEnv
from app.simulation.splits import EpisodeManifest, episode_seed
from app.simulation.topology import NetworkTopologyConfig


def _load_default_configs() -> tuple[NetworkTopologyConfig, SystemLayersConfig, ModelInnerConfig]:
    with (CONFIGS_ROOT / "network" / "default.yaml").open("r", encoding="utf-8") as fh:
        topo = NetworkTopologyConfig.model_validate(yaml.safe_load(fh))
    with (CONFIGS_ROOT / "layers" / "default.yaml").open("r", encoding="utf-8") as fh:
        layers = SystemLayersConfig.model_validate(yaml.safe_load(fh))
    with (CONFIGS_ROOT / "models" / "base.yaml").open("r", encoding="utf-8") as fh:
        model_cfg = ModelLayerConfig.model_validate(yaml.safe_load(fh)).model
    return topo, layers, model_cfg


def _load_profile(profile_name: str) -> dict[str, Any]:
    path = CONFIGS_ROOT / "profiles" / f"{profile_name}.yaml"
    with path.open("r", encoding="utf-8") as fh:
        return dict(yaml.safe_load(fh))


def _agg_stats(values: Sequence[float | None]) -> tuple[float | None, float | None]:
    valid = [float(v) for v in values if v is not None]
    if not valid:
        return None, None
    return round(float(np.mean(valid)), 4), round(float(np.std(valid)), 4)


def paired_stats(left: list[dict[str, Any]], right: list[dict[str, Any]], key: str) -> dict[str, Any]:
    x = {row["seed"]: row.get(key) for row in left}
    y = {row["seed"]: row.get(key) for row in right}
    if len(x) != len(left) or len(y) != len(right):
        raise ValueError("Duplicate training seed")
    diffs: list[float | None] = []
    missing: list[int] = []
    valid: list[int] = []
    for seed in sorted(x.keys() | y.keys()):
        a, b = x.get(seed), y.get(seed)
        if a is None or b is None:
            missing.append(seed)
        else:
            valid.append(seed)
            diffs.append(round(float(a) - float(b), 4))
    mean, std = _agg_stats(diffs)
    interval = None
    if len(valid) >= 5:
        rng = np.random.default_rng(42)
        values = np.asarray(diffs, dtype=float)
        samples = rng.choice(values, size=(10000, len(values)), replace=True).mean(axis=1)
        interval = np.quantile(samples, [0.025, 0.975]).round(4).tolist()
    return {
        "bootstrap_ci95": interval,
        "per_seed": diffs,
        "mean": mean,
        "std": std,
        "valid_seeds": valid,
        "valid_pairs": len(valid),
        "total_pairs": len(valid) + len(missing),
        "missing_seeds": missing,
        "missing_reason": "missing metric or episode" if missing else None,
    }


def _collect_host_resource_meta() -> dict[str, Any]:
    return collect_host_resources()


def _f1_missing_reason(metrics: dict[str, Any]) -> str | None:
    if metrics.get("f1") is not None:
        return None
    diag = metrics.get("diagnostics") or {}
    if diag.get("no_predicted_positives"):
        return "no_predicted_positives"
    if diag.get("no_actual_positives"):
        return "no_actual_positives"
    return "undefined_precision_or_recall"


def _train_ppo(
    *,
    topo: NetworkTopologyConfig,
    layers: SystemLayersConfig,
    model_cfg: ModelInnerConfig,
    seed: int,
    timesteps: int,
    use_memory: bool,
    split: str = "train",
    manifest: EpisodeManifest | None = None,
    adaptation_round: int = 0,
    condition: str | None = None,
    reward_weights: RewardWeights | None = None,
    cooldown_penalty: float | None = None,
    existing_model: Any | None = None,
    memory_bank: MemoryBank | None = None,
    resource_out: dict[str, Any] | None = None,
    imitate_recover: bool = False,
) -> tuple[Any, MemoryBank, float, float]:
    """Train PPO on CPU and measure wall-clock time and peak RSS MB."""
    gc.collect()
    proc = psutil.Process()
    mem_before = proc.memory_info().rss / (1024 * 1024)

    if timesteps >= 256:
        eff_cfg = model_cfg.for_job(seed=seed, total_timesteps=timesteps)
    else:
        short_steps = max(64, ((max(16, timesteps) + 15) // 16) * 16)
        eff_cfg = model_cfg.for_job(seed=seed, total_timesteps=256).model_copy(
            update={"n_steps": short_steps, "batch_size": 16}
        )

    bank = memory_bank if memory_bank is not None else MemoryBank(frozen=False)
    weights = reward_weights or RewardWeights()
    if cooldown_penalty is not None:
        weights = replace(weights, cooldown_penalty=cooldown_penalty)
    env = CyberImmuneEnv(
        topology_config=topo,
        layers_config=layers,
        split=split,
        memory_bank=bank,
        mask_memory=(not use_memory),
        reward_weights=weights,
        record_verified_memory=use_memory,
        default_seed=seed,
        manifest=manifest,
        condition=condition or (f"adapt-{adaptation_round}" if adaptation_round else ("C" if use_memory else "B")),
        scenario_block=adaptation_round or None,
    )
    t0 = time.perf_counter()
    if existing_model is None:
        model = build_ppo_model(eff_cfg, env, verbose=0)
    else:
        model = existing_model
        model.set_env(env)
    stop = threading.Event()
    peak = mem_before
    rss_sum = mem_before
    samples_count = 1

    def sample_memory() -> None:
        nonlocal peak, rss_sum, samples_count
        while not stop.wait(0.02):
            cur = proc.memory_info().rss / (1024 * 1024)
            peak = max(peak, cur)
            rss_sum += cur
            samples_count += 1

    sampler = threading.Thread(target=sample_memory, daemon=True)
    sampler.start()
    try:
        if (
            existing_model is None
            and (eff_cfg.imitate_rank or eff_cfg.imitate_recover or imitate_recover)
            and split == "train"
        ):
            from app.policy.imitation import imitate_rank

            imitate_rank(model, env, recover=bool(imitate_recover or eff_cfg.imitate_recover))
        model.learn(total_timesteps=timesteps, progress_bar=False, reset_num_timesteps=existing_model is None)
        if manifest is not None:
            manifest.end_training(split, env.engine.seed, env.condition)
    finally:
        stop.set()
        sampler.join()
        env.close()
    elapsed = round(time.perf_counter() - t0, 3)
    mem_after = proc.memory_info().rss / (1024 * 1024)
    final_peak = round(max(peak, mem_after), 2)
    if resource_out is not None:
        resource_out.update(
            {
                "rss_before_mb": round(mem_before, 2),
                "rss_after_mb": round(mem_after, 2),
                "peak_ram_mb": final_peak,
                "rss_mean_mb": round(rss_sum / max(1, samples_count), 2),
                "rss_delta_peak_mb": round(max(0.0, final_peak - mem_before), 2),
                "rss_samples_count": samples_count,
                "train_seconds": elapsed,
                "timesteps_per_second": round(timesteps / max(elapsed, 1e-6), 2),
            }
        )
    return model, bank, elapsed, final_peak


def run_abc_suite(
    *,
    profile_name: str = "smoke",
    output_root: Path | None = None,
    seeds_override: list[int] | None = None,
    eval_episodes_override: int | None = None,
    train_timesteps_override: int | None = None,
) -> dict[str, Any]:
    """
    Compare A (rules), B (PPO no memory), C (PPO with memory), and C-off (C checkpoint with memory masked at inference)
    across paired seeds on both test_known_variant and test_novel splits (AC32, AC33, AC34, AC35).
    """
    topo, layers, base_model_cfg = _load_default_configs()
    prof = _load_profile(profile_name)
    weights = RewardWeights(**prof.get("reward_weights", {}))
    seeds: list[int] = seeds_override if seeds_override is not None else list(prof["seeds"])
    eval_episodes: int = eval_episodes_override if eval_episodes_override is not None else int(prof["eval_episodes"])
    train_timesteps: int = train_timesteps_override if train_timesteps_override is not None else int(prof["train_timesteps"])
    max_ticks = int(prof.get("max_ticks", 40))

    layers.l1_simulation.max_ticks = max_ticks
    exp_id = f"abc-{profile_name}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    exp_dir = (output_root or get_settings().experiments_dir) / exp_id
    exp_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = exp_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    if eval_episodes < 1 or train_timesteps < 1:
        raise ValueError("Episode and training budgets must be positive")
    audit = EpisodeManifest(exp_dir / "manifest.json", seeds, [a.id for a in topo.assets], max_ticks)

    per_seed_rows: list[dict[str, Any]] = []
    comparisons: list[dict[str, Any]] = []
    memory_breakdowns_per_seed: list[dict[str, Any]] = []
    per_family_agg: dict[str, dict[str, dict[str, dict[str, int]]]] = {
        "test_known_variant": {},
        "test_novel": {},
    }
    cond_buckets: dict[str, list[dict[str, Any]]] = {
        "A_rules": [],
        "B_ppo_no_memory": [],
        "C_ppo_with_memory": [],
        "C_off_masked_inference": [],
    }

    total_eval_episodes_completed = 0

    for block, seed in enumerate(seeds):
        known_seeds = [episode_seed("test_known_variant", block, i) for i in range(eval_episodes)]
        novel_seeds = [episode_seed("test_novel", block, i) for i in range(eval_episodes)]

        # Train B (memory masked) and C (memory enabled) with identical architecture, budget, reward, seed
        res_b: dict[str, Any] = {}
        model_b, _bank_b, time_b, ram_b = _train_ppo(
            reward_weights=weights,
            topo=topo, layers=layers, model_cfg=base_model_cfg,
            seed=seed, timesteps=train_timesteps, use_memory=False, manifest=audit,
            resource_out=res_b,
        )
        res_c: dict[str, Any] = {}
        model_c, bank_c, time_c, ram_c = _train_ppo(
            reward_weights=weights,
            topo=topo, layers=layers, model_cfg=base_model_cfg,
            seed=seed, timesteps=train_timesteps, use_memory=True, manifest=audit,
            resource_out=res_c,
        )
        bank_c.frozen = True  # Strictly freeze before test splits

        empty_res: dict[str, Any] = {"rss_before_mb": 0.0, "rss_delta_peak_mb": 0.0, "rss_samples_count": 0}
        eval_specs = [
            ("A_rules", "rules", None, MemoryBank(frozen=True), True, 0.0, 0.0, empty_res),
            ("B_ppo_no_memory", "ppo", model_b, MemoryBank(frozen=True), True, time_b, ram_b, res_b),
            ("C_ppo_with_memory", "ppo", model_c, bank_c, False, time_c, ram_c, res_c),
            ("C_off_masked_inference", "ppo", model_c, bank_c, True, time_c, ram_c, res_c),
        ]

        for cond_name, mode, mdl, mbank, mask_mem, tr_sec, peak_ram, res_info in eval_specs:
            m_known = evaluate_policy_on_episodes(
                topology_config=topo,
                layers_config=layers,
                split="test_known_variant",
                episode_seeds=known_seeds,
                mode=mode,
                ppo_model=mdl,
                memory_bank=mbank,
                mask_memory=mask_mem,
                compare_memory=cond_name == "C_ppo_with_memory",
                manifest=audit, training_seed=seed, condition=cond_name,
                reward_weights=weights,
                max_ticks_override=max_ticks,
            )
            m_novel = evaluate_policy_on_episodes(
                topology_config=topo,
                layers_config=layers,
                split="test_novel",
                episode_seeds=novel_seeds,
                mode=mode,
                ppo_model=mdl,
                memory_bank=mbank,
                mask_memory=mask_mem,
                compare_memory=cond_name == "C_ppo_with_memory",
                manifest=audit, training_seed=seed, condition=cond_name,
                reward_weights=weights,
                max_ticks_override=max_ticks,
            )
            for split_name, measured in (("test_known_variant", m_known), ("test_novel", m_novel)):
                cond_fam = per_family_agg[split_name].setdefault(cond_name, {})
                for fam, counts in (measured.get("per_family_containment") or {}).items():
                    bucket = cond_fam.setdefault(fam, {"total": 0, "contained": 0, "detected": 0})
                    bucket["total"] += int(counts.get("total", 0))
                    bucket["contained"] += int(counts.get("contained", 0))
                    bucket["detected"] += int(counts.get("detected", 0))

            if cond_name == "C_ppo_with_memory":
                for split_name, measured in (("test_known_variant", m_known), ("test_novel", m_novel)):
                    for group, values in measured["same_state_memory"].items():
                        comparisons.append({"seed": seed, "split": split_name, "group": group, **values})
                    if "memory_effect_breakdown" in measured:
                        memory_breakdowns_per_seed.append(
                            {"seed": seed, "split": split_name, **measured["memory_effect_breakdown"]}
                        )
            total_eval_episodes_completed += int(m_known["episodes_completed"])

            cm_known = m_known["confusion_matrix"]
            row = {
                "seed": seed,
                "condition": cond_name,
                "episodes_known": m_known["episodes_completed"],
                "episodes_novel": m_novel["episodes_completed"],
                "f1": m_known["f1"],
                "f1_missing_reason": _f1_missing_reason(m_known),
                "precision": m_known["precision"],
                "recall": m_known["recall"],
                "fpr": m_known["fpr"],
                "tp": cm_known["tp"],
                "fp": cm_known["fp"],
                "tn": cm_known["tn"],
                "fn": cm_known["fn"],
                "mean_availability": m_known["mean_availability"],
                "miss_rate": m_known["miss_rate"],
                "memory_hit_rate": m_known["memory_hit_rate"],
                "approval_required_rate": m_known["approval_required_rate"],
                "resource_cost": m_known["resource_cost"],
                "repeat_rate": m_known["repeat_rate"],
                "mean_ttd_ticks": m_known["mean_ttd_ticks"],
                "mean_ttr_ticks": m_known["mean_ttr_ticks"],
                "inference_p50_ms": m_known["inference_latency_p50_ms"],
                "inference_p95_ms": m_known["inference_latency_p95_ms"],
                "novel_f1": m_novel["f1"],
                "novel_f1_missing_reason": _f1_missing_reason(m_novel),
                "novel_precision": m_novel["precision"],
                "novel_recall": m_novel["recall"],
                "novel_fpr": m_novel["fpr"],
                "novel_availability": m_novel["mean_availability"],
                "novel_miss_rate": m_novel["miss_rate"],
                "novel_memory_hit_rate": m_novel["memory_hit_rate"],
                "novel_approval_required_rate": m_novel["approval_required_rate"],
                "novel_resource_cost": m_novel["resource_cost"],
                "novel_inference_p50_ms": m_novel["inference_latency_p50_ms"],
                "novel_inference_p95_ms": m_novel["inference_latency_p95_ms"],
                "train_seconds": tr_sec,
                "rss_before_mb": res_info.get("rss_before_mb", 0.0),
                "peak_ram_mb": peak_ram,
                "rss_delta_peak_mb": res_info.get("rss_delta_peak_mb", 0.0),
                "rss_samples_count": res_info.get("rss_samples_count", 0),
            }
            per_seed_rows.append(row)
            cond_buckets[cond_name].append(row)

    manifest = audit.finish()
    for test_split in ("test_known_variant", "test_novel"):
        episodes = manifest["splits"][test_split]["episodes"]
        if len(episodes) != len(seeds) * eval_episodes or any(
            set(ep["consumed"]) != set(cond_buckets) for ep in episodes
        ):
            raise ValueError(f"Incomplete pairing for {test_split}")
    # Aggregate mean/std and paired differences (C - B, C - A, C - C_off)
    conditions_summary: dict[str, Any] = {}
    metric_fields = [
        "f1", "precision", "recall", "fpr", "mean_availability", "miss_rate",
        "memory_hit_rate", "approval_required_rate", "resource_cost", "repeat_rate",
        "inference_p50_ms", "inference_p95_ms", "train_seconds", "peak_ram_mb", "rss_delta_peak_mb",
        "novel_f1", "novel_precision", "novel_recall", "novel_fpr", "novel_availability",
        "novel_miss_rate", "novel_memory_hit_rate", "novel_resource_cost",
        "novel_inference_p50_ms", "novel_inference_p95_ms",
    ]
    for cond_name, rows in cond_buckets.items():
        agg: dict[str, Any] = {
            "seeds_count": len(rows),
            "episodes_per_seed": eval_episodes,
            "episodes_completed_known": sum(int(r.get("episodes_known", 0)) for r in rows),
            "episodes_completed_novel": sum(int(r.get("episodes_novel", 0)) for r in rows),
        }
        for mf in metric_fields:
            m, s = _agg_stats([r.get(mf) for r in rows])
            agg[f"{mf}_valid"] = sum(r.get(mf) is not None for r in rows)
            agg[f"{mf}_mean"] = m
            agg[f"{mf}_std"] = s
        agg["f1_missing_seeds"] = [r["seed"] for r in rows if r.get("f1") is None]
        agg["f1_missing_reasons"] = {
            str(r["seed"]): r.get("f1_missing_reason") for r in rows if r.get("f1") is None
        }
        agg["novel_f1_missing_seeds"] = [r["seed"] for r in rows if r.get("novel_f1") is None]
        agg["novel_f1_missing_reasons"] = {
            str(r["seed"]): r.get("novel_f1_missing_reason") for r in rows if r.get("novel_f1") is None
        }
        conditions_summary[cond_name] = agg

    def _paired_diff(cond_x: str, cond_y: str, key: str) -> dict[str, Any]:
        return paired_stats(cond_buckets[cond_x], cond_buckets[cond_y], key)

    paired_diffs = {
        "C_minus_B_novel_f1": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "novel_f1"),
        "C_minus_B_f1": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "f1"),
        "C_minus_B_availability": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "mean_availability"),
        "C_minus_A_f1": _paired_diff("C_ppo_with_memory", "A_rules", "f1"),
        "C_minus_C_off_f1_note_distribution_shift": _paired_diff(
            "C_ppo_with_memory", "C_off_masked_inference", "f1"
        ),
        "C_minus_B_fpr": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "fpr"),
        "C_minus_B_miss_rate": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "miss_rate"),
        "C_minus_B_resource_cost": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "resource_cost"),
        "C_minus_B_inference_p95_ms": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "inference_p95_ms"),
        "C_minus_B_novel_fpr": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "novel_fpr"),
        "C_minus_B_novel_miss_rate": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "novel_miss_rate"),
        "C_minus_B_novel_availability": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "novel_availability"),
        "C_minus_B_novel_resource_cost": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "novel_resource_cost"),
        "C_minus_A_miss_rate": _paired_diff("C_ppo_with_memory", "A_rules", "miss_rate"),
        "C_minus_A_availability": _paired_diff("C_ppo_with_memory", "A_rules", "mean_availability"),
        "C_minus_A_fpr": _paired_diff("C_ppo_with_memory", "A_rules", "fpr"),
        "C_minus_A_resource_cost": _paired_diff("C_ppo_with_memory", "A_rules", "resource_cost"),
        "C_minus_C_off_miss_rate": _paired_diff("C_ppo_with_memory", "C_off_masked_inference", "miss_rate"),
        "C_minus_C_off_fpr": _paired_diff("C_ppo_with_memory", "C_off_masked_inference", "fpr"),
        "C_minus_C_off_availability": _paired_diff(
            "C_ppo_with_memory", "C_off_masked_inference", "mean_availability"
        ),
        "C_minus_C_off_novel_f1": _paired_diff("C_ppo_with_memory", "C_off_masked_inference", "novel_f1"),
        "C_minus_C_off_novel_miss_rate": _paired_diff(
            "C_ppo_with_memory", "C_off_masked_inference", "novel_miss_rate"
        ),
        "C_minus_C_off_novel_fpr": _paired_diff("C_ppo_with_memory", "C_off_masked_inference", "novel_fpr"),
    }

    memory_value_by_split: dict[str, Any] = {}
    for split_name in ("test_known_variant", "test_novel"):
        split_items = [b for b in memory_breakdowns_per_seed if b["split"] == split_name]
        fam_totals: dict[str, dict[str, int]] = {}
        eff_totals: Counter[str] = Counter()
        shift_totals: Counter[str] = Counter()
        for item in split_items:
            for fam, fstats in item["by_family"].items():
                fb = fam_totals.setdefault(fam, {"ticks": 0, "changed": 0, "hits": 0, "changed_on_hit": 0})
                for k in ("ticks", "changed", "hits", "changed_on_hit"):
                    fb[k] += int(fstats[k])
            for k, v in item["transition_effects"].items():
                if k == "action_shifts":
                    shift_totals.update(v)
                else:
                    eff_totals[k] += int(v)
        memory_value_by_split[split_name] = {
            "by_family": {
                fam: {
                    **vals,
                    "change_rate": round(vals["changed"] / vals["ticks"], 4) if vals["ticks"] else None,
                    "change_rate_on_hit": (
                        round(vals["changed_on_hit"] / vals["hits"], 4) if vals["hits"] else None
                    ),
                }
                for fam, vals in sorted(fam_totals.items())
            },
            "transition_effects": {
                **{k: int(v) for k, v in sorted(eff_totals.items())},
                "action_shifts": dict(shift_totals.most_common(10)),
            },
        }

    per_family_containment_summary: dict[str, Any] = {}
    for split_name, cond_map in per_family_agg.items():
        per_family_containment_summary[split_name] = {
            cname: {
                fam: {
                    **vals,
                    "containment_rate": (
                        round(vals["contained"] / vals["total"], 4) if vals["total"] else None
                    ),
                }
                for fam, vals in sorted(fams.items())
            }
            for cname, fams in cond_map.items()
        }

    # Write per_seed.csv
    csv_path = exp_dir / "per_seed.csv"
    if per_seed_rows:
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(per_seed_rows[0].keys()))
            writer.writeheader()
            writer.writerows(per_seed_rows)

    # Generate SVG figure
    svg_groups = [
        {
            "label": cname.replace("_", " "),
            "f1": cinfo.get("f1_mean"),
            "avail": cinfo.get("mean_availability_mean"),
            "novel_f1": cinfo.get("novel_f1_mean"),
        }
        for cname, cinfo in conditions_summary.items()
    ]
    svg_text = render_comparison_bar_svg(
        title=f"CyberImmune ABC Comparison ({profile_name})",
        subtitle=f"Seeds={seeds} | Eval episodes/seed={eval_episodes} | Mode=Simulation",
        groups=svg_groups,
        metric_keys=[
            ("f1", "F1 (Known Variant)", "#38bdf8"),
            ("avail", "Availability", "#4ade80"),
            ("novel_f1", "F1 (Novel Family)", "#f59e0b"),
        ],
    )
    svg_path = fig_dir / "abc_comparison.svg"
    svg_path.write_text(svg_text, encoding="utf-8")

    summary: dict[str, Any] = {
        "schema_version": EXPERIMENT_SCHEMA_VERSION,
        "exp_id": exp_id,
        "suite": "abc",
        "profile": profile_name,
        "reward_weights": asdict(weights),
        "mode_label": "Simulation",
        "git_commit": get_git_commit(),
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "seeds": seeds,
        "train_timesteps": train_timesteps,
        "eval_episodes_per_seed_per_split": eval_episodes,
        "episodes_completed_total_known": total_eval_episodes_completed,
        "episodes_completed_total_novel": sum(r["episodes_novel"] for r in per_seed_rows),
        "rss_sample_interval_ms": 20,
        "episode_counts": {
            name: {
                "unique_seeds": group["episode_count"],
                "distinct_consumed_sequences": {
                    cond: len({row["hashes"][cond] for row in group["episodes"]})
                    for cond in cond_buckets
                },
            }
            for name, group in manifest["splits"].items()
            if name.startswith("test_")
        },
        "split_overlap_passed": manifest["overlap_check"]["passed"],
        "conditions": conditions_summary,
        "paired_differences": paired_diffs,
        "same_state_memory": comparisons,
        "memory_value_analysis": {
            "aggregated": memory_value_by_split,
            "per_seed": memory_breakdowns_per_seed,
            "per_family_containment": per_family_containment_summary,
        },
        "host_resources": _collect_host_resource_meta(),
        "provenance": build_provenance_record(
            exp_id=exp_id,
            suite="abc",
            profile=profile_name,
            seeds=seeds,
            manifest_path=exp_dir / "manifest.json",
            command_hint=(
                f"uv run --offline python -m app.experiments.runner --profile {profile_name} "
                f"--suite abc --timesteps {train_timesteps} --eval-episodes {eval_episodes}"
            ),
        ),
        "notes": [
            "C-off dùng cùng checkpoint C nhưng che bộ nhớ khi suy luận; báo cáo riêng vì đây là thay đổi phân phối đầu vào (distribution shift).",
            "Không đặt tiêu chí nghiệm thu là C phải thắng; trình bày trung thực kết quả đo được.",
        ],
        "artifact_dir": str(exp_dir),
        "figures": [str(svg_path)],
    }
    (exp_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        f"# Báo cáo Thí nghiệm A/B/C ({exp_id})",
        "",
        f"- **Profile:** `{profile_name}` | **Seeds:** `{seeds}` | **Train timesteps:** `{train_timesteps}`",
        f"- **Số episode đánh giá hoàn thành (test_known_variant tổng các điều kiện):** `{total_eval_episodes_completed}` ({eval_episodes} ep/seed/điều kiện)",
        f"- **Kiểm tra trùng hash split:** `{'ĐẠT' if manifest['overlap_check']['passed'] else 'LỖI'}`",
        "",
        f"- **Lượt hoàn tất trên Novel (mọi điều kiện):** {summary['episodes_completed_total_novel']}",
        f"- **Seed tình huống phân biệt mỗi tập:** {len(seeds) * eval_episodes}",
        "- F1 dùng các seed có đủ dữ liệu của từng điều kiện. So sánh C với B bằng các cặp hợp lệ bên dưới.",
        "",
        "| Điều kiện | F1 (Known) | FPR | Miss Rate | Availability | Cost | p50/p95 ms | Memory Hit | F1 (Novel) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for cname, ci in conditions_summary.items():
        md_lines.append(
            (
                f"| {cname} | {ci['f1_mean']} ± {ci['f1_std']} ({ci['f1_valid']}/{len(seeds)}) "
                f"| {ci['fpr_mean']} | {ci['miss_rate_mean']} | {ci['mean_availability_mean']} "
                f"| {ci['resource_cost_mean']} | {ci['inference_p50_ms_mean']} / {ci['inference_p95_ms_mean']} "
                f"| {ci['memory_hit_rate_mean']} | {ci['novel_f1_mean']} ({ci['novel_f1_valid']}/{len(seeds)}) |"
            ).replace("None", "N/A")
        )
    md_lines.append("")
    md_lines.extend(
        [
            "### Seed thiếu F1 và lý do",
            "| Điều kiện | Seed thiếu (Known) | Lý do (Known) | Seed thiếu (Novel) | Lý do (Novel) |",
            "|---|---|---|---|---|",
        ]
    )
    for cname, ci in conditions_summary.items():
        k_miss = ", ".join(map(str, ci["f1_missing_seeds"])) or "—"
        k_why = "; ".join(f"{k}:{v}" for k, v in ci["f1_missing_reasons"].items()) or "—"
        n_miss = ", ".join(map(str, ci["novel_f1_missing_seeds"])) or "—"
        n_why = "; ".join(f"{k}:{v}" for k, v in ci["novel_f1_missing_reasons"].items()) or "—"
        md_lines.append(f"| {cname} | {k_miss} | {k_why} | {n_miss} | {n_why} |")
    md_lines.append("")
    md_lines.extend(
        [
            "## Simulation / Mô phỏng — Khi nào bộ nhớ làm đổi đề xuất của C?",
            "",
            "Trên cùng trạng thái của C, che toàn bộ khối bộ nhớ (kể cả cờ bật) và dự đoán lại. "
            "Đếm thay đổi tài sản hoặc hành động trước duyệt. Chỉ đề xuất gốc được xử lý. "
            "C-off chạy cả episode riêng. Đổi đề xuất chưa chứng minh kết quả tốt hơn.",
            "",
            "| Seed | Tập | Nhóm sự kiện | Đổi / tick | Đổi khi khớp / tick có khớp |",
            "|---|---|---|---|---|",
        ]
    )
    for item in comparisons:
        overall = f"{item['changed']}/{item['ticks']}" if item["ticks"] else "N/A"
        on_hit = f"{item['changed_on_hit']}/{item['hits']}" if item["hits"] else "N/A"
        md_lines.append(f"| {item['seed']} | {item['split']} | {item['group']} | {overall} | {on_hit} |")
    md_lines.append("")
    md_lines.extend(
        [
            "### Tác động chi tiết của bộ nhớ theo phân loại thay đổi (C so với cùng trạng thái bị che)",
            "| Tập | Tổng đổi | Đổi khi hit / không hit | Trúng mục tiêu (+) | Bỏ lỡ mục tiêu (-) | Gây báo sai (+) | Ngăn báo sai (-) | Tăng gián đoạn (L7) | Giảm gián đoạn |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
    )
    for split_name in ("test_known_variant", "test_novel"):
        te = memory_value_by_split[split_name]["transition_effects"]
        md_lines.append(
            f"| {split_name} | {te.get('total_changed', 0)}/{te.get('total_ticks', 0)} "
            f"| {te.get('changed_on_hit', 0)} / {te.get('changed_without_hit', 0)} "
            f"| {te.get('helpful_target_hit', 0)} | {te.get('missed_target_caused', 0)} "
            f"| {te.get('false_alarm_introduced', 0)} | {te.get('false_alarm_prevented', 0)} "
            f"| {te.get('disruption_escalated', 0)} ({te.get('disruption_escalated_on_service_asset', 0)}) "
            f"| {te.get('disruption_reduced', 0)} |"
        )
    md_lines.append("")
    md_lines.append("## Chênh lệch theo cặp (Paired Differences)")
    md_lines.append("| Phép đo | Trung bình | Std | Cặp hợp lệ | Seed bị thiếu |")
    md_lines.append("|---|---|---|---|---|")
    for label, stats in paired_diffs.items():
        value = stats["mean"] if stats["mean"] is not None else "N/A"
        std_val = stats["std"] if stats["std"] is not None else "N/A"
        missing = ", ".join(map(str, stats["missing_seeds"])) or "—"
        md_lines.append(f"| {label} | {value} | {std_val} | {stats['valid_pairs']}/{stats['total_pairs']} | {missing} |")
    md_lines.append("")
    md_lines.append(f"```json\n{json.dumps(paired_diffs, indent=2, ensure_ascii=False)}\n```")
    (exp_dir / "report.md").write_text("\n".join(md_lines), encoding="utf-8")

    return summary


def run_arch_suite(
    *,
    profile_name: str = "smoke",
    output_root: Path | None = None,
    seeds_override: list[int] | None = None,
    train_timesteps_override: int | None = None,
    eval_episodes_override: int | None = None,
) -> dict[str, Any]:
    """
    Compare Small [32,32], Base [64,64], Deep [128,64,32] with identical data, seeds, memory setting, and budget (AC36).
    """
    topo, layers, base_model_cfg = _load_default_configs()
    prof = _load_profile(profile_name)
    weights = RewardWeights(**prof.get("reward_weights", {}))
    if seeds_override is not None:
        seeds = [int(s) for s in seeds_override]
    elif profile_name == "research":
        seeds = [int(s) for s in prof["seeds"]]
    else:
        seeds = [int(prof["seeds"][0])]
    seed = seeds[0]
    train_timesteps = train_timesteps_override if train_timesteps_override is not None else int(prof["train_timesteps"])
    eval_episodes = eval_episodes_override if eval_episodes_override is not None else min(20, int(prof["eval_episodes"]))
    max_ticks = int(prof.get("max_ticks", 40))
    layers.l1_simulation.max_ticks = max_ticks

    exp_id = f"arch-{profile_name}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    exp_dir = (output_root or get_settings().experiments_dir) / exp_id
    exp_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = exp_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    audit = EpisodeManifest(exp_dir / "manifest.json", seeds, [a.id for a in topo.assets], max_ticks)
    rows: list[dict[str, Any]] = []
    per_seed_results: list[dict[str, Any]] = []

    for preset_name, arch in MODEL_PRESETS.items():
        preset_runs: list[dict[str, Any]] = []
        trainable_params = 0
        for block, s in enumerate(seeds):
            eval_seeds = [episode_seed("test_known_variant", block, i) for i in range(eval_episodes)]
            cfg_dict = base_model_cfg.model_dump()
            cfg_dict["actor_hidden"] = arch["actor_hidden"]
            cfg_dict["critic_hidden"] = arch["critic_hidden"]
            cfg_dict["seed"] = s
            m_cfg = ModelInnerConfig.model_validate(cfg_dict)

            res_meta: dict[str, Any] = {}
            model, bank, train_sec, peak_ram = _train_ppo(
                reward_weights=weights,
                topo=topo, layers=layers, model_cfg=m_cfg,
                seed=s, timesteps=train_timesteps, use_memory=True,
                resource_out=res_meta,
            )
            inspection = inspect_ppo_model(model, m_cfg)
            trainable_params = int(inspection["parameter_counts"]["model_parameters_trainable"])
            bank.frozen = True
            metrics = evaluate_policy_on_episodes(
                topology_config=topo,
                layers_config=layers,
                split="test_known_variant",
                episode_seeds=eval_seeds,
                mode="ppo",
                ppo_model=model,
                memory_bank=bank,
                mask_memory=False,
                manifest=audit,
                training_seed=s,
                condition=f"eval-{preset_name}",
                reward_weights=weights,
                max_ticks_override=max_ticks,
            )
            seed_row = {
                "preset": preset_name,
                "seed": s,
                "trainable_params": trainable_params,
                "train_seconds": train_sec,
                "timesteps_per_second": res_meta.get("timesteps_per_second"),
                "rss_before_mb": res_meta.get("rss_before_mb"),
                "rss_after_mb": res_meta.get("rss_after_mb"),
                "peak_ram_mb": peak_ram,
                "rss_mean_mb": res_meta.get("rss_mean_mb"),
                "rss_delta_peak_mb": res_meta.get("rss_delta_peak_mb"),
                "rss_samples_count": res_meta.get("rss_samples_count", 0),
                "inference_p50_ms": metrics["inference_latency_p50_ms"],
                "inference_p95_ms": metrics["inference_latency_p95_ms"],
                "f1": metrics["f1"],
                "f1_missing_reason": _f1_missing_reason(metrics),
                "fpr": metrics["fpr"],
                "miss_rate": metrics["miss_rate"],
                "resource_cost": metrics["resource_cost"],
                "mean_availability": metrics["mean_availability"],
                "episodes_completed": metrics["episodes_completed"],
            }
            preset_runs.append(seed_row)
            per_seed_results.append(seed_row)

        f1_mean, f1_std = _agg_stats([r["f1"] for r in preset_runs])
        avail_mean, avail_std = _agg_stats([r["mean_availability"] for r in preset_runs])
        tr_mean, tr_std = _agg_stats([r["train_seconds"] for r in preset_runs])
        p50_mean, _ = _agg_stats([r["inference_p50_ms"] for r in preset_runs])
        p95_mean, _ = _agg_stats([r["inference_p95_ms"] for r in preset_runs])
        fpr_mean, _ = _agg_stats([r["fpr"] for r in preset_runs])
        miss_mean, _ = _agg_stats([r["miss_rate"] for r in preset_runs])
        cost_mean, _ = _agg_stats([r["resource_cost"] for r in preset_runs])
        rss_before_mean, _ = _agg_stats([r["rss_before_mb"] for r in preset_runs])
        peak_mean, _ = _agg_stats([r["peak_ram_mb"] for r in preset_runs])
        delta_mean, _ = _agg_stats([r["rss_delta_peak_mb"] for r in preset_runs])
        tps_mean, _ = _agg_stats([r["timesteps_per_second"] for r in preset_runs])

        rows.append(
            {
                "preset": preset_name,
                "actor_hidden": arch["actor_hidden"],
                "critic_hidden": arch["critic_hidden"],
                "trainable_params": trainable_params,
                "seeds_count": len(seeds),
                "train_seconds": tr_mean,
                "train_seconds_std": tr_std,
                "timesteps_per_second_mean": tps_mean,
                "rss_before_mb_mean": rss_before_mean,
                "peak_ram_mb": round(max(float(r["peak_ram_mb"]) for r in preset_runs), 2),
                "peak_ram_mb_mean": peak_mean,
                "rss_delta_peak_mb_mean": delta_mean,
                "rss_delta_peak_mb_max": round(
                    max(float(r["rss_delta_peak_mb"] or 0.0) for r in preset_runs), 2
                ),
                "rss_samples_total": sum(int(r["rss_samples_count"] or 0) for r in preset_runs),
                "inference_p50_ms": p50_mean,
                "inference_p95_ms": p95_mean,
                "f1": f1_mean,
                "f1_std": f1_std,
                "f1_valid": sum(r["f1"] is not None for r in preset_runs),
                "f1_missing_seeds": [r["seed"] for r in preset_runs if r["f1"] is None],
                "fpr_mean": fpr_mean,
                "miss_rate_mean": miss_mean,
                "resource_cost_mean": cost_mean,
                "mean_availability": avail_mean,
                "mean_availability_std": avail_std,
                "episodes_completed": sum(int(r["episodes_completed"]) for r in preset_runs),
            }
        )

    if per_seed_results:
        with (exp_dir / "per_seed.csv").open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(per_seed_results[0].keys()))
            writer.writeheader()
            writer.writerows(per_seed_results)

    svg_text = render_comparison_bar_svg(
        title=f"So sánh kiến trúc Small / Base / Deep ({profile_name})",
        subtitle=f"Cùng dữ liệu, seeds={seeds}, timesteps={train_timesteps}, bộ nhớ cố định=Bật",
        groups=[
            {"label": r["preset"], "f1": r["f1"], "avail": r["mean_availability"]}
            for r in rows
        ],
        metric_keys=[
            ("f1", "F1", "#38bdf8"),
            ("avail", "Availability", "#4ade80"),
        ],
    )
    svg_path = fig_dir / "arch_comparison.svg"
    svg_path.write_text(svg_text, encoding="utf-8")

    manifest = audit.finish()
    host_resources = _collect_host_resource_meta()
    summary = {
        "schema_version": EXPERIMENT_SCHEMA_VERSION,
        "exp_id": exp_id,
        "suite": "arch",
        "profile": profile_name,
        "mode_label": "Simulation",
        "git_commit": get_git_commit(),
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "reward_weights": asdict(weights),
        "seed": seed,
        "seeds": seeds,
        "train_timesteps": train_timesteps,
        "eval_episodes": eval_episodes,
        "rss_sample_interval_ms": 20,
        "memory_setting_fixed": True,
        "split_overlap_passed": manifest["overlap_check"]["passed"],
        "host_resources": host_resources,
        "provenance": build_provenance_record(
            exp_id=exp_id,
            suite="arch",
            profile=profile_name,
            seeds=seeds,
            manifest_path=exp_dir / "manifest.json",
            command_hint=(
                f"uv run --offline python -m app.experiments.runner --profile {profile_name} "
                f"--suite arch --timesteps {train_timesteps} --eval-episodes {eval_episodes}"
            ),
        ),
        "results": rows,
        "per_seed_results": per_seed_results,
        "artifact_dir": str(exp_dir),
        "figures": [str(svg_path)],
    }
    (exp_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    arch_md = [
        f"# Báo cáo So sánh Kiến trúc & Tài nguyên ({exp_id})",
        "",
        f"- **Profile:** `{profile_name}` | **Seeds:** `{seeds}` | **Train timesteps:** `{train_timesteps}` | **Eval ep/seed:** `{eval_episodes}`",
        f"- **Máy đo:** `{host_resources['platform']}` | CPU logical/physical: `{host_resources['cpu_count_logical']}/{host_resources['cpu_count_physical']}` | RAM: `{host_resources['total_system_ram_mb']} MB` | Torch threads: `{host_resources['torch_num_threads']}`",
        "- **Lấy mẫu RSS:** mỗi 20 ms trong suốt quá trình `model.learn()` (gọi `gc.collect()` trước từng preset để tách `rss_delta_peak_mb`).",
        "",
        "| Preset | Tham số | Train s (mean ± std) | Steps/s | RSS đầu (MB) | RSS đỉnh max (MB) | ΔRSS đỉnh mean/max (MB) | Mẫu RSS | p50 / p95 (ms) | F1 (hợp lệ) | Availability | Miss Rate |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        arch_md.append(
            (
                f"| {r['preset']} | {r['trainable_params']} | {r['train_seconds']} ± {r['train_seconds_std']} "
                f"| {r['timesteps_per_second_mean']} | {r['rss_before_mb_mean']} | {r['peak_ram_mb']} "
                f"| {r['rss_delta_peak_mb_mean']} / {r['rss_delta_peak_mb_max']} | {r['rss_samples_total']} "
                f"| {r['inference_p50_ms']} / {r['inference_p95_ms']} "
                f"| {r['f1']} ({r['f1_valid']}/{r['seeds_count']}) | {r['mean_availability']} | {r['miss_rate_mean']} |"
            ).replace("None", "N/A")
        )
    (exp_dir / "report.md").write_text("\n".join(arch_md), encoding="utf-8")
    return summary


def _memory_snapshot(bank: MemoryBank) -> bytes:
    return encode_bank(bank)


def _policy_digest(model: Any) -> str:
    digest = hashlib.sha256()
    for name, tensor in sorted(model.policy.state_dict().items()):
        digest.update(name.encode())
        digest.update(tensor.detach().cpu().numpy().tobytes())
    return digest.hexdigest()


def retention_decision(previous: dict[str, Any], candidate: dict[str, Any]) -> str:
    """Offline selection only. Never promote a policy or modify the application registry."""
    keys = ("f1", "mean_availability")
    if any(row[k] is None for row in (previous, candidate) for k in keys):
        return "insufficient_data"
    if any(candidate[k] < previous[k] for k in keys):
        return "rollback"
    return "retain_candidate"


def run_forgetting_suite(
    *,
    cooldown_penalty: float = 0.0,
    profile_name: str = "smoke",
    output_root: Path | None = None,
    train_timesteps_override: int | None = None,
) -> dict[str, Any]:
    """
    Evaluate retention / catastrophic forgetting (AC37):
    1) Train on train split, evaluate on validation split per family.
    2) Train two candidates sequentially on independent adaptation blocks.
    3) Re-evaluate on the EXACT same validation split and report per-family delta (keeping negative results).
    """
    if not 0 <= cooldown_penalty <= 1:
        raise ValueError("cooldown_penalty must be in [0, 1]")
    topo, layers, base_model_cfg = _load_default_configs()
    prof = _load_profile(profile_name)
    weights = RewardWeights(**prof.get("reward_weights", {}))
    seed = int(prof["seeds"][0])
    steps = train_timesteps_override if train_timesteps_override is not None else int(prof["train_timesteps"])
    eval_eps = min(15, int(prof["eval_episodes"]))
    max_ticks = int(prof.get("max_ticks", 40))
    layers.l1_simulation.max_ticks = max_ticks

    exp_id = f"forgetting-{profile_name}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    exp_dir = (output_root or get_settings().experiments_dir) / exp_id
    exp_dir.mkdir(parents=True, exist_ok=True)

    val_seeds = [episode_seed("validation", 0, i) for i in range(eval_eps)]
    audit = EpisodeManifest(exp_dir / "manifest.json", [seed], [a.id for a in topo.assets], max_ticks)
    root = exp_dir / "checkpoints"
    rounds: list[dict[str, Any]] = []

    def assess(model: Any, bank: MemoryBank, index: int, parent: int | None) -> dict[str, Any]:
        name = f"round-{index}"
        memory = _memory_snapshot(bank)
        policy_hash = _policy_digest(model)
        metrics = evaluate_policy_on_episodes(
            topology_config=topo, layers_config=layers, split="validation",
            episode_seeds=val_seeds, mode="ppo", ppo_model=model,
            memory_bank=bank, mask_memory=False, reward_weights=weights, max_ticks_override=max_ticks,
            manifest=audit, training_seed=seed, condition=name,
        )
        if _memory_snapshot(bank) != memory or _policy_digest(model) != policy_hash:
            raise RuntimeError("Evaluation mutated the model or memory")
        cfg = base_model_cfg.model_copy(update={
            "seed": seed, "n_steps": model.n_steps, "batch_size": model.batch_size,
            "total_timesteps": model.num_timesteps,
        })
        metadata = save_checkpoint(
            model_id=name, model=model, model_cfg=cfg, seed=seed, use_memory=True,
            memory_bank=bank, validation_metrics=metrics, checkpoints_root=root,
        )
        rounds.append({
            "round": index, "parent": parent, "checkpoint": name, "checksum": metadata["checksum"],
            "policy_sha256": policy_hash, "memory_sha256": hashlib.sha256(memory).hexdigest(),
            "timesteps": model.num_timesteps, "memory_items": len(bank.items),
            "f1": metrics["f1"], "mean_availability": metrics["mean_availability"],
            "validation": {k: metrics[k] for k in (
                "diagnostics", "confusion_matrix", "reward_per_tick", "memory_hit_rate",
                "peak_eligible", "miss_rate", "total_ticks", "total_incidents", "episode_endings",
            )},
            "memory_status": {status: sum(item.status.value == status for item in bank.items)
                              for status in sorted({item.status.value for item in bank.items})},
            "families": metrics["per_family_containment"], "decision": "baseline",
        })
        return metrics

    model, bank, t1, _ = _train_ppo(
        reward_weights=weights,
        topo=topo, layers=layers, model_cfg=base_model_cfg,
        seed=seed, timesteps=steps, use_memory=True, split="train", manifest=audit,
        cooldown_penalty=cooldown_penalty,
    )
    before = assess(model, bank, 0, None)
    retained = 0
    t2 = 0.0
    after = before
    for index in (1, 2):
        parent = rounds[retained]
        # Reload only a local checkpoint written and checksummed by this experiment.
        restored = MemoryBank()
        candidate, _ = load_verified_checkpoint(
            parent["checkpoint"], expected_checksum=parent["checksum"], checkpoints_root=root,
            restore_memory=restored,
        )
        if hashlib.sha256(encode_bank(restored)).hexdigest() != parent["memory_sha256"]:
            raise RuntimeError("Memory did not survive checkpoint reload")
        if _policy_digest(candidate) != parent["policy_sha256"]:
            raise RuntimeError("Policy did not survive checkpoint reload")
        candidate, candidate_bank, elapsed, _ = _train_ppo(
            reward_weights=weights,
            topo=topo, layers=layers, model_cfg=base_model_cfg,
            seed=seed, timesteps=max(256, steps // 2), use_memory=True, manifest=audit,
            split="adaptation", existing_model=candidate, memory_bank=restored,
            adaptation_round=index, cooldown_penalty=cooldown_penalty,
        )
        t2 += elapsed
        after = assess(candidate, candidate_bank, index, retained)
        decision = retention_decision(parent, rounds[index])
        rounds[index]["decision"] = decision
        if decision == "retain_candidate":
            retained, bank, model = index, candidate_bank, candidate

    # Compare inference budgets only after selection. Reuse the retained validation baseline.
    chosen = rounds[retained]
    if (_policy_digest(model) != chosen["policy_sha256"]
            or hashlib.sha256(_memory_snapshot(bank)).hexdigest() != chosen["memory_sha256"]):
        raise RuntimeError("Retained checkpoint mismatch")
    budgets: list[dict[str, Any]] = []
    for limit in (1, 4, 16):
        view = deepcopy(bank)
        view.retrieval_limit = limit
        before_view = _memory_snapshot(view)
        metrics = evaluate_policy_on_episodes(
            topology_config=topo, layers_config=layers, split="validation",
            episode_seeds=val_seeds, mode="ppo", ppo_model=model, memory_bank=view,
            reward_weights=weights,
            max_ticks_override=max_ticks, manifest=audit, training_seed=seed, condition=f"budget-{limit}",
        )
        if _memory_snapshot(view) != before_view or _policy_digest(model) != chosen["policy_sha256"]:
            raise RuntimeError("Budget evaluation mutated the checkpoint")
        budgets.append({
            "limited_ticks": metrics["limited_ticks"], "peak_eligible": metrics["peak_eligible"],
            "limit": limit, "f1": metrics["f1"], "mean_availability": metrics["mean_availability"],
            "memory_hit_rate": metrics["memory_hit_rate"], "miss_rate": metrics["miss_rate"],
            "total_ticks": metrics["total_ticks"], "episode_endings": metrics["episode_endings"],
        })
    audit.finish()
    f1_before, f1_after = before["f1"], after["f1"]
    fam_deltas: dict[str, Any] = {}
    all_fams = sorted(set(before["per_family_containment"].keys()) | set(after["per_family_containment"].keys()))
    for fam in all_fams:
        rb = (before["per_family_containment"].get(fam) or {}).get("containment_rate")
        ra = (after["per_family_containment"].get(fam) or {}).get("containment_rate")
        delta = round(ra - rb, 4) if (rb is not None and ra is not None) else None
        fam_deltas[fam] = {"before": rb, "after": ra, "delta": delta}

    summary = {
        "schema_version": EXPERIMENT_SCHEMA_VERSION,
        "exp_id": exp_id,
        "suite": "forgetting",
        "profile": profile_name,
        "git_commit": get_git_commit(),
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "reward_weights": asdict(weights),
        "seed": seed,
        "eval_episodes": eval_eps,
        "phase1_train_seconds": t1,
        "phase2_adapt_seconds": t2,
        "f1_before": before["f1"],
        "f1_after": after["f1"],
        "f1_delta": round(f1_after - f1_before, 4) if f1_after is not None and f1_before is not None else None,
        "mode_label": "Simulation / Mô phỏng",
        "adaptation_split": "adaptation",
        "rounds": rounds,
        "retained_round": retained,
        "comparison_round": 2,
        "retrieval_budgets": budgets,
        "retained_f1": rounds[retained]["f1"],
        "retained_availability": rounds[retained]["mean_availability"],
        "registry_updated": False,
        "training_cooldown_penalty": cooldown_penalty,
        "validation_seeds": val_seeds,
        "retention_rule": "F1 và availability đều có dữ liệu và không giảm so với mốc đang giữ.",
        "availability_before": before["mean_availability"],
        "availability_after": after["mean_availability"],
        "per_family_delta": fam_deltas,
        "host_resources": _collect_host_resource_meta(),
        "provenance": build_provenance_record(
            exp_id=exp_id,
            suite="forgetting",
            profile=profile_name,
            seeds=[seed],
            manifest_path=exp_dir / "manifest.json",
            command_hint=(
                f"uv run --offline python -m app.experiments.runner --profile {profile_name} "
                f"--suite forgetting --timesteps {steps} --cooldown-penalty {cooldown_penalty}"
            ),
        ),
        "interpretation": (
            "Kết quả đo suy giảm (nếu âm) được lưu nguyên trạng; dữ liệu mô phỏng có phạm vi đơn giản hóa "
            "nên cần diễn giải cẩn trọng khi mở rộng sang lưu lượng mạng thực tế."
        ),
        "artifact_dir": str(exp_dir),
    }
    (exp_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def persist_experiment_summary(
    summary: dict[str, Any],
    *,
    suite: str,
    profile: str,
    created_by: str = "cli",
    db: Any | None = None,
) -> None:
    """Persist an ExperimentRun row to the database (reused by CLI and REST API)."""
    from app.persistence.db import Base, get_engine, get_session_factory
    from app.persistence.models import ExperimentRun

    if suite == "abc":
        seeds = list(summary.get("seeds", []))
        ep_completed = int(summary.get("episodes_completed_total_known", 0))
    elif suite == "arch":
        seeds = list(summary.get("seeds", [int(summary.get("seed", 42))]))
        ep_completed = sum(int(r.get("episodes_completed", 0)) for r in summary.get("results", []))
    elif suite == "pareto_audit":
        seeds = list(summary.get("seeds", []))
        ep_completed = (
            int(summary.get("validation_episodes_per_seed", 0))
            * len(seeds)
            * len(summary.get("pareto_summary", []))
        )
    elif suite == "p1_p3_upgrade":
        seeds = list(summary.get("seeds", []))
        ep_completed = int(summary.get("total_episodes_completed", 0))
    else:
        seeds = [int(summary.get("seed", 42))]
        ep_completed = int(summary.get("eval_episodes", 0)) * (
            len(summary.get("rounds", [0])) + len(summary.get("retrieval_budgets", []))
        )

    prov_hashes = (summary.get("provenance") or {}).get("config_hashes") or {}
    row = ExperimentRun(
        id=str(summary["exp_id"]),
        suite=suite,
        profile=profile,
        status="completed",
        seeds=seeds,
        episodes_completed=ep_completed,
        config_hashes={"git_commit": summary.get("git_commit", ""), **prov_hashes},
        summary=summary,
        artifact_dir=str(summary.get("artifact_dir", "")),
        created_by=created_by,
    )
    if db is not None:
        db.merge(row)
        db.commit()
        return

    Base.metadata.create_all(bind=get_engine())
    with get_session_factory()() as session:
        session.merge(row)
        session.commit()


def main() -> None:
    parser = argparse.ArgumentParser(description="CyberImmune Experiment Runner")
    parser.add_argument("--profile", choices=["smoke", "research"], default="smoke")
    parser.add_argument("--suite", choices=["abc", "arch", "forgetting"], default="abc")
    parser.add_argument("--timesteps", type=int, default=None)
    parser.add_argument("--eval-episodes", type=int, default=None)
    parser.add_argument("--cooldown-penalty", type=float, default=0.0)
    args = parser.parse_args()
    if args.cooldown_penalty and args.suite != "forgetting":
        parser.error("--cooldown-penalty requires --suite forgetting")

    if args.suite == "abc":
        res = run_abc_suite(
            profile_name=args.profile,
            train_timesteps_override=args.timesteps,
            eval_episodes_override=args.eval_episodes,
        )
    elif args.suite == "arch":
        res = run_arch_suite(
            profile_name=args.profile,
            train_timesteps_override=args.timesteps,
            eval_episodes_override=args.eval_episodes,
        )
    else:
        res = run_forgetting_suite(
            cooldown_penalty=args.cooldown_penalty,
            profile_name=args.profile,
            train_timesteps_override=args.timesteps,
        )
    persist_experiment_summary(res, suite=args.suite, profile=args.profile, created_by="cli")
    print(json.dumps(res, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
