from __future__ import annotations

import argparse
import csv
import json
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import psutil
import yaml

from app.defense.reward import RewardWeights
from app.experiments.metrics import evaluate_policy_on_episodes
from app.experiments.report import get_git_commit
from app.experiments.svg import render_comparison_bar_svg
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MemoryBank
from app.policy.builder import build_ppo_model
from app.policy.inspector import inspect_ppo_model
from app.policy.model_config import MODEL_PRESETS, ModelInnerConfig, ModelLayerConfig
from app.settings import CONFIGS_ROOT, get_settings
from app.simulation.env import CyberImmuneEnv
from app.simulation.splits import write_split_manifest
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


def _train_ppo(
    *,
    topo: NetworkTopologyConfig,
    layers: SystemLayersConfig,
    model_cfg: ModelInnerConfig,
    seed: int,
    timesteps: int,
    use_memory: bool,
    split: str = "train",
    existing_model: Any | None = None,
    memory_bank: MemoryBank | None = None,
) -> tuple[Any, MemoryBank, float, float]:
    """Train PPO on CPU and measure wall-clock time and peak RSS MB."""
    proc = psutil.Process()
    mem_before = proc.memory_info().rss / (1024 * 1024)

    eff_dict = model_cfg.model_dump()
    eff_dict["seed"] = seed
    if eff_dict["n_steps"] > timesteps:
        eff_dict["n_steps"] = max(64, timesteps)
        while eff_dict["n_steps"] % eff_dict["batch_size"] != 0:
            eff_dict["batch_size"] = max(16, eff_dict["batch_size"] // 2)
    eff_cfg = ModelInnerConfig.model_validate(eff_dict)

    bank = memory_bank if memory_bank is not None else MemoryBank(frozen=False)
    env = CyberImmuneEnv(
        topology_config=topo,
        layers_config=layers,
        split=split,
        memory_bank=bank,
        mask_memory=(not use_memory),
        reward_weights=RewardWeights(),
        record_verified_memory=use_memory,
        default_seed=seed,
    )
    t0 = time.perf_counter()
    if existing_model is None:
        model = build_ppo_model(eff_cfg, env, verbose=0)
    else:
        model = existing_model
        model.set_env(env)
    model.learn(total_timesteps=timesteps, progress_bar=False)
    elapsed = round(time.perf_counter() - t0, 3)
    mem_after = proc.memory_info().rss / (1024 * 1024)
    env.close()
    return model, bank, elapsed, round(max(mem_before, mem_after), 2)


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

    manifest = write_split_manifest(exp_dir / "manifest.json", base_seed=seeds[0], episodes_per_split=eval_episodes)

    per_seed_rows: list[dict[str, Any]] = []
    cond_buckets: dict[str, list[dict[str, Any]]] = {
        "A_rules": [],
        "B_ppo_no_memory": [],
        "C_ppo_with_memory": [],
        "C_off_masked_inference": [],
    }

    total_eval_episodes_completed = 0

    for seed in seeds:
        known_seeds = [seed + 300_000 + i for i in range(eval_episodes)]
        novel_seeds = [seed + 400_000 + i for i in range(eval_episodes)]

        # Train B (memory masked) and C (memory enabled) with identical architecture, budget, reward, seed
        model_b, _bank_b, time_b, ram_b = _train_ppo(
            topo=topo, layers=layers, model_cfg=base_model_cfg,
            seed=seed, timesteps=train_timesteps, use_memory=False,
        )
        model_c, bank_c, time_c, ram_c = _train_ppo(
            topo=topo, layers=layers, model_cfg=base_model_cfg,
            seed=seed, timesteps=train_timesteps, use_memory=True,
        )
        bank_c.frozen = True  # Strictly freeze before test splits

        eval_specs = [
            ("A_rules", "rules", None, MemoryBank(frozen=True), True, 0.0, 0.0),
            ("B_ppo_no_memory", "ppo", model_b, MemoryBank(frozen=True), True, time_b, ram_b),
            ("C_ppo_with_memory", "ppo", model_c, bank_c, False, time_c, ram_c),
            ("C_off_masked_inference", "ppo", model_c, bank_c, True, time_c, ram_c),
        ]

        for cond_name, mode, mdl, mbank, mask_mem, tr_sec, peak_ram in eval_specs:
            m_known = evaluate_policy_on_episodes(
                topology_config=topo,
                layers_config=layers,
                split="test_known_variant",
                episode_seeds=known_seeds,
                mode=mode,
                ppo_model=mdl,
                memory_bank=mbank,
                mask_memory=mask_mem,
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
                max_ticks_override=max_ticks,
            )
            total_eval_episodes_completed += int(m_known["episodes_completed"])

            row = {
                "seed": seed,
                "condition": cond_name,
                "episodes_known": m_known["episodes_completed"],
                "episodes_novel": m_novel["episodes_completed"],
                "f1": m_known["f1"],
                "precision": m_known["precision"],
                "recall": m_known["recall"],
                "fpr": m_known["fpr"],
                "mean_availability": m_known["mean_availability"],
                "miss_rate": m_known["miss_rate"],
                "memory_hit_rate": m_known["memory_hit_rate"],
                "approval_required_rate": m_known["approval_required_rate"],
                "resource_cost": m_known["resource_cost"],
                "mean_ttd_ticks": m_known["mean_ttd_ticks"],
                "mean_ttr_ticks": m_known["mean_ttr_ticks"],
                "inference_p50_ms": m_known["inference_latency_p50_ms"],
                "inference_p95_ms": m_known["inference_latency_p95_ms"],
                "novel_f1": m_novel["f1"],
                "novel_availability": m_novel["mean_availability"],
                "train_seconds": tr_sec,
                "peak_ram_mb": peak_ram,
            }
            per_seed_rows.append(row)
            cond_buckets[cond_name].append(row)

    # Aggregate mean/std and paired differences (C - B, C - A, C - C_off)
    conditions_summary: dict[str, Any] = {}
    metric_fields = [
        "f1", "precision", "recall", "fpr", "mean_availability", "miss_rate",
        "memory_hit_rate", "approval_required_rate", "resource_cost", "novel_f1",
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
            agg[f"{mf}_mean"] = m
            agg[f"{mf}_std"] = s
        conditions_summary[cond_name] = agg

    def _paired_diff(cond_x: str, cond_y: str, key: str) -> dict[str, Any]:
        diffs: list[float] = []
        for rx, ry in zip(cond_buckets[cond_x], cond_buckets[cond_y], strict=True):
            vx, vy = rx.get(key), ry.get(key)
            if vx is not None and vy is not None:
                diffs.append(round(float(vx) - float(vy), 4))
        m, s = _agg_stats(diffs)
        return {"per_seed": diffs, "mean": m, "std": s}

    paired_diffs = {
        "C_minus_B_f1": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "f1"),
        "C_minus_B_availability": _paired_diff("C_ppo_with_memory", "B_ppo_no_memory", "mean_availability"),
        "C_minus_A_f1": _paired_diff("C_ppo_with_memory", "A_rules", "f1"),
        "C_minus_C_off_f1_note_distribution_shift": _paired_diff(
            "C_ppo_with_memory", "C_off_masked_inference", "f1"
        ),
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
        "exp_id": exp_id,
        "suite": "abc",
        "profile": profile_name,
        "mode_label": "Simulation",
        "git_commit": get_git_commit(),
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "seeds": seeds,
        "train_timesteps": train_timesteps,
        "eval_episodes_per_seed_per_split": eval_episodes,
        "episodes_completed_total_known": total_eval_episodes_completed,
        "split_overlap_passed": manifest["overlap_check"]["passed"],
        "conditions": conditions_summary,
        "paired_differences": paired_diffs,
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
        "| Điều kiện | F1 (Known) | Availability | Miss Rate | Memory Hit | F1 (Novel) |",
        "|---|---|---|---|---|---|",
    ]
    for cname, ci in conditions_summary.items():
        md_lines.append(
            f"| {cname} | {ci.get('f1_mean')} ± {ci.get('f1_std')} | {ci.get('mean_availability_mean')} | {ci.get('miss_rate_mean')} | {ci.get('memory_hit_rate_mean')} | {ci.get('novel_f1_mean')} |"
        )
    md_lines.append("")
    md_lines.append("## Chênh lệch theo cặp (Paired Differences)")
    md_lines.append(f"```json\n{json.dumps(paired_diffs, indent=2, ensure_ascii=False)}\n```")
    (exp_dir / "report.md").write_text("\n".join(md_lines), encoding="utf-8")

    return summary


def run_arch_suite(
    *,
    profile_name: str = "smoke",
    output_root: Path | None = None,
    train_timesteps_override: int | None = None,
    eval_episodes_override: int | None = None,
) -> dict[str, Any]:
    """
    Compare Small [32,32], Base [64,64], Deep [128,64,32] with identical data, seed, memory setting, and budget (AC36).
    """
    topo, layers, base_model_cfg = _load_default_configs()
    prof = _load_profile(profile_name)
    seed = int(prof["seeds"][0])
    train_timesteps = train_timesteps_override if train_timesteps_override is not None else int(prof["train_timesteps"])
    eval_episodes = eval_episodes_override if eval_episodes_override is not None else min(20, int(prof["eval_episodes"]))
    max_ticks = int(prof.get("max_ticks", 40))
    layers.l1_simulation.max_ticks = max_ticks

    exp_id = f"arch-{profile_name}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    exp_dir = (output_root or get_settings().experiments_dir) / exp_id
    exp_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = exp_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    eval_seeds = [seed + 300_000 + i for i in range(eval_episodes)]
    rows: list[dict[str, Any]] = []

    for preset_name, arch in MODEL_PRESETS.items():
        cfg_dict = base_model_cfg.model_dump()
        cfg_dict["actor_hidden"] = arch["actor_hidden"]
        cfg_dict["critic_hidden"] = arch["critic_hidden"]
        cfg_dict["seed"] = seed
        m_cfg = ModelInnerConfig.model_validate(cfg_dict)

        model, bank, train_sec, peak_ram = _train_ppo(
            topo=topo, layers=layers, model_cfg=m_cfg,
            seed=seed, timesteps=train_timesteps, use_memory=True,
        )
        inspection = inspect_ppo_model(model, m_cfg)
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
            max_ticks_override=max_ticks,
        )
        rows.append(
            {
                "preset": preset_name,
                "actor_hidden": arch["actor_hidden"],
                "critic_hidden": arch["critic_hidden"],
                "trainable_params": inspection["parameter_counts"]["model_parameters_trainable"],
                "train_seconds": train_sec,
                "peak_ram_mb": peak_ram,
                "inference_p50_ms": metrics["inference_latency_p50_ms"],
                "inference_p95_ms": metrics["inference_latency_p95_ms"],
                "f1": metrics["f1"],
                "mean_availability": metrics["mean_availability"],
                "episodes_completed": metrics["episodes_completed"],
            }
        )

    svg_text = render_comparison_bar_svg(
        title=f"So sánh kiến trúc Small / Base / Deep ({profile_name})",
        subtitle=f"Cùng dữ liệu, seed={seed}, timesteps={train_timesteps}, bộ nhớ cố định=Bật",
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

    summary = {
        "exp_id": exp_id,
        "suite": "arch",
        "profile": profile_name,
        "seed": seed,
        "train_timesteps": train_timesteps,
        "eval_episodes": eval_episodes,
        "memory_setting_fixed": True,
        "results": rows,
        "artifact_dir": str(exp_dir),
        "figures": [str(svg_path)],
    }
    (exp_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def run_forgetting_suite(
    *,
    profile_name: str = "smoke",
    output_root: Path | None = None,
    train_timesteps_override: int | None = None,
) -> dict[str, Any]:
    """
    Evaluate retention / catastrophic forgetting (AC37):
    1) Train on train split, evaluate on validation split per family.
    2) Continue training on test_novel family stream.
    3) Re-evaluate on the EXACT same validation split and report per-family delta (keeping negative results).
    """
    topo, layers, base_model_cfg = _load_default_configs()
    prof = _load_profile(profile_name)
    seed = int(prof["seeds"][0])
    steps = train_timesteps_override if train_timesteps_override is not None else int(prof["train_timesteps"])
    eval_eps = min(15, int(prof["eval_episodes"]))
    max_ticks = int(prof.get("max_ticks", 40))
    layers.l1_simulation.max_ticks = max_ticks

    exp_id = f"forgetting-{profile_name}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    exp_dir = (output_root or get_settings().experiments_dir) / exp_id
    exp_dir.mkdir(parents=True, exist_ok=True)

    val_seeds = [seed + 200_000 + i for i in range(eval_eps)]

    model, bank, t1, _ = _train_ppo(
        topo=topo, layers=layers, model_cfg=base_model_cfg,
        seed=seed, timesteps=steps, use_memory=True, split="train",
    )
    before = evaluate_policy_on_episodes(
        topology_config=topo, layers_config=layers, split="validation",
        episode_seeds=val_seeds, mode="ppo", ppo_model=model,
        memory_bank=bank, mask_memory=False, max_ticks_override=max_ticks,
    )

    # Continue training on novel family stream
    bank.frozen = False
    model, bank, t2, _ = _train_ppo(
        topo=topo, layers=layers, model_cfg=base_model_cfg,
        seed=seed + 1, timesteps=max(256, steps // 2), use_memory=True,
        split="test_novel", existing_model=model, memory_bank=bank,
    )
    after = evaluate_policy_on_episodes(
        topology_config=topo, layers_config=layers, split="validation",
        episode_seeds=val_seeds, mode="ppo", ppo_model=model,
        memory_bank=bank, mask_memory=False, max_ticks_override=max_ticks,
    )

    f1_before = before["f1"] or 0.0
    f1_after = after["f1"] or 0.0
    fam_deltas: dict[str, Any] = {}
    all_fams = sorted(set(before["per_family_containment"].keys()) | set(after["per_family_containment"].keys()))
    for fam in all_fams:
        rb = (before["per_family_containment"].get(fam) or {}).get("containment_rate")
        ra = (after["per_family_containment"].get(fam) or {}).get("containment_rate")
        delta = round(ra - rb, 4) if (rb is not None and ra is not None) else None
        fam_deltas[fam] = {"before": rb, "after": ra, "delta": delta}

    summary = {
        "exp_id": exp_id,
        "suite": "forgetting",
        "profile": profile_name,
        "seed": seed,
        "eval_episodes": eval_eps,
        "phase1_train_seconds": t1,
        "phase2_adapt_seconds": t2,
        "f1_before": before["f1"],
        "f1_after": after["f1"],
        "f1_delta": round(f1_after - f1_before, 4),
        "availability_before": before["mean_availability"],
        "availability_after": after["mean_availability"],
        "per_family_delta": fam_deltas,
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
        seeds = [int(summary.get("seed", 42))]
        ep_completed = int(summary.get("eval_episodes", 0)) * len(summary.get("results", []))
    else:
        seeds = [int(summary.get("seed", 42))]
        ep_completed = int(summary.get("eval_episodes", 0))

    row = ExperimentRun(
        id=str(summary["exp_id"]),
        suite=suite,
        profile=profile,
        status="completed",
        seeds=seeds,
        episodes_completed=ep_completed,
        config_hashes={"git_commit": summary.get("git_commit", "")},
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
    args = parser.parse_args()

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
            profile_name=args.profile,
            train_timesteps_override=args.timesteps,
        )
    persist_experiment_summary(res, suite=args.suite, profile=args.profile, created_by="cli")
    print(json.dumps(res, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
