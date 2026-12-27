"""Reproducible real-checkpoint PPO promotion gate diagnostic (AC20).

Evaluates why real PPO checkpoints pass or fail DEFAULT_PROMOTION_CRITERIA
without altering any threshold.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import uuid
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import sessionmaker

from app.defense.reward import RewardWeights
from app.defense.rules import BlueProposal, propose_rules_action
from app.defense.signals import SignalPolicy
from app.domain.enums import ActionType, DecisionSource, ModelStatus
from app.experiments.metrics import evaluate_policy_on_episodes
from app.experiments.provenance import EXPERIMENT_SCHEMA_VERSION, build_provenance_record
from app.experiments.report import get_git_commit
from app.experiments.runner import (
    _collect_host_resource_meta,
    _f1_missing_reason,
    _load_default_configs,
    _load_profile,
    _train_ppo,
)
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MemoryBank
from app.persistence.db import Base, build_engine
from app.persistence.models import ModelCheckpoint
from app.policy.checkpoint import load_verified_checkpoint, save_checkpoint
from app.policy.promotion import (
    DEFAULT_PROMOTION_CRITERIA,
    eligible_for_simulation,
    promote_model_checkpoint,
    validation_gate,
)
from app.settings import get_settings
from app.simulation.engine import SimulationEngine
from app.simulation.splits import episode_seed
from app.simulation.topology import NetworkTopologyConfig


def _measure_l7_availability_causes(
    *,
    topo: NetworkTopologyConfig,
    layers: SystemLayersConfig,
    episode_seeds: list[int],
    mode: str,
    ppo_model: Any | None = None,
    memory_bank: MemoryBank | None = None,
    mask_memory: bool = False,
    reward_weights: RewardWeights | None = None,
) -> dict[str, Any]:
    """Measure per-L7-service capacity and asset health/restriction/isolation rates on validation."""
    eff_layers = layers.model_copy(deep=True)
    if mask_memory:
        eff_layers.l4_memory.enabled = False
    bank = memory_bank if memory_bank is not None else MemoryBank(frozen=True)
    prev_frozen = bank.frozen
    bank.frozen = True

    service_cap_sum: dict[str, float] = {svc.id: 0.0 for svc in topo.l7_services}
    service_down_ticks: Counter[str] = Counter()
    service_degraded_ticks: Counter[str] = Counter()
    asset_unhealthy_ticks: Counter[str] = Counter()
    asset_restricted_ticks: Counter[str] = Counter()
    asset_isolated_ticks: Counter[str] = Counter()
    total_ticks = 0

    try:
        for ep_idx, ep_seed in enumerate(episode_seeds, start=1):
            engine = SimulationEngine(
                topology_config=topo,
                layers_config=eff_layers,
                seed=int(ep_seed),
                split="validation",
                memory_bank=bank,
                reward_weights=reward_weights or RewardWeights(),
                use_simulated_approver=True,
                episode=ep_idx,
            )
            obs = engine.build_observation(mask_memory=mask_memory)
            while True:
                if mode == "ppo" and ppo_model is not None:
                    act_idx, _ = ppo_model.predict(obs, deterministic=True)
                    aid, act_enum = engine.decode_gym_action(int(act_idx))
                    if aid is None:
                        aid = engine.topology.asset_ids[0]
                        act_enum = ActionType.MONITOR
                    proposal = BlueProposal(
                        asset_id=aid,
                        action=act_enum,
                        confidence=1.0,
                        source=DecisionSource.PPO,
                        reason="gate-diagnostic",
                    )
                else:
                    proposal = propose_rules_action(
                        assets=engine.assets,
                        tick=engine.tick,
                        detection_threshold=eff_layers.l3_detection.threshold,
                        memory_result=None if mask_memory else engine._last_memory_result,
                        focus_asset_id=engine._last_events[0].asset_id if engine._last_events else None,
                    )
                out = engine.step(
                    override_proposal=proposal,
                    mask_memory_in_obs=mask_memory,
                    record_verified_memory=False,
                )
                obs = out.observation
                total_ticks += 1

                health_map = {aid: st.health for aid, st in engine.assets.items()}
                isolated = {aid for aid, st in engine.assets.items() if st.is_isolated(engine.tick)}
                restricted = {aid for aid, st in engine.assets.items() if st.is_restricted(engine.tick)}
                avail_info = engine.topology.evaluate_service_availability(health_map, isolated, restricted)

                for sid, sinfo in avail_info["services"].items():
                    service_cap_sum[sid] += float(sinfo["capacity"])
                    if sinfo["status"] == "down":
                        service_down_ticks[sid] += 1
                    elif sinfo["status"] == "degraded":
                        service_degraded_ticks[sid] += 1

                for aid, st in engine.assets.items():
                    if st.health < 0.5:
                        asset_unhealthy_ticks[aid] += 1
                    if aid in restricted:
                        asset_restricted_ticks[aid] += 1
                    if aid in isolated:
                        asset_isolated_ticks[aid] += 1

                if out.terminated or out.truncated:
                    break
    finally:
        bank.frozen = prev_frozen

    denom = max(1, total_ticks)
    asset_id_set = {a.id for a in topo.assets}
    return {
        "total_ticks": total_ticks,
        "services": {
            svc.id: {
                "weight": svc.weight,
                "mean_capacity": round(service_cap_sum[svc.id] / denom, 4),
                "down_rate": round(service_down_ticks[svc.id] / denom, 4),
                "degraded_rate": round(service_degraded_ticks[svc.id] / denom, 4),
            }
            for svc in topo.l7_services
        },
        "key_assets": {
            aid: {
                "unhealthy_rate": round(asset_unhealthy_ticks[aid] / denom, 4),
                "restricted_rate": round(asset_restricted_ticks[aid] / denom, 4),
                "isolated_rate": round(asset_isolated_ticks[aid] / denom, 4),
            }
            for aid in ("db-01", "api-01", "file-01", "web-01", "siem-01")
            if aid in asset_id_set
        },
    }


def run_gate_diagnostic(
    *,
    profile_name: str = "smoke",
    output_root: Path | None = None,
    seeds_override: list[int] | None = None,
    train_timesteps_override: int | None = None,
    eval_episodes_override: int | None = None,
    reward_w_disrupt_override: float | None = None,
    warm_only: bool = False,
) -> dict[str, Any]:
    """Train & verify real PPO checkpoints against unmodified DEFAULT_PROMOTION_CRITERIA."""
    topo, layers, base_model_cfg = _load_default_configs()
    prof = _load_profile(profile_name)
    weights = RewardWeights(**prof.get("reward_weights", {}))
    if reward_w_disrupt_override is not None:
        if not math.isfinite(reward_w_disrupt_override) or reward_w_disrupt_override < 0:
            raise ValueError("reward_w_disrupt_override must be non-negative")
        weights = RewardWeights(**{**asdict(weights), "w_disrupt": float(reward_w_disrupt_override)})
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
    default_val_eps = 5 if profile_name == "smoke" else min(20, int(prof.get("eval_episodes", 20)))
    eval_eps = eval_episodes_override if eval_episodes_override is not None else default_val_eps
    max_ticks = int(prof.get("max_ticks", 40))
    layers.l1_simulation.max_ticks = max_ticks

    exp_id = f"gate-{profile_name}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    exp_dir = (output_root or get_settings().experiments_dir) / exp_id
    exp_dir.mkdir(parents=True, exist_ok=True)
    ckpt_root = exp_dir / "checkpoints"
    ckpt_root.mkdir(parents=True, exist_ok=True)

    val_seeds = [episode_seed("validation", 0, i) for i in range(eval_eps)]

    # 1. Measure reference baselines on the exact same canonical validation split (single pass)
    baseline_rules = evaluate_policy_on_episodes(
        topology_config=topo,
        layers_config=layers,
        split="validation",
        episode_seeds=val_seeds,
        mode="rules",
        memory_bank=MemoryBank(frozen=True),
        mask_memory=True,
        reward_weights=weights,
        max_ticks_override=max_ticks,
        collect_l7_diagnostics=True,
    )
    baseline_l7 = baseline_rules["l7_availability_causes"]
    rank_metrics = evaluate_policy_on_episodes(
        topology_config=topo,
        layers_config=layers,
        split="validation",
        episode_seeds=val_seeds,
        mode="ppo",
        ppo_model=SignalPolicy(ranked=True),
        memory_bank=MemoryBank(frozen=True),
        mask_memory=True,
        reward_weights=weights,
        max_ticks_override=max_ticks,
        collect_l7_diagnostics=True,
    )
    rank_l7 = rank_metrics["l7_availability_causes"]

    # Isolated SQLite DB to test real promote_model_checkpoint enforcement cleanly
    db_url = f"sqlite:///{(exp_dir / 'gate_verification.sqlite3').as_posix()}"
    db_engine = build_engine(db_url)
    Base.metadata.create_all(bind=db_engine)
    SessionLocal = sessionmaker(bind=db_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    regimes: list[tuple[str, bool, bool]] = [
        ("cold_no_memory", False, False),
        ("cold_with_memory", True, False),
        ("warm_imitate_rank", True, True),
    ]
    if warm_only:
        regimes = [regime for regime in regimes if regime[0] == "warm_imitate_rank"]

    checkpoint_rows: list[dict[str, Any]] = []
    passed_count = 0
    try:
        for seed in seeds:
            for regime_name, use_memory, imitate_flag in regimes:
                m_cfg = base_model_cfg.model_copy(update={"seed": seed, "imitate_rank": imitate_flag})
                res_meta: dict[str, Any] = {}
                model, bank, train_sec, peak_ram = _train_ppo(
                    topo=topo,
                    layers=layers,
                    model_cfg=m_cfg,
                    seed=seed,
                    timesteps=train_timesteps,
                    use_memory=use_memory,
                    split="train",
                    reward_weights=weights,
                    condition=f"gate-{regime_name}",
                    resource_out=res_meta,
                )
                bank.frozen = True
                model_id = f"gate-{regime_name}-s{seed}"
                ppo_metrics = evaluate_policy_on_episodes(
                    topology_config=topo,
                    layers_config=layers,
                    split="validation",
                    episode_seeds=val_seeds,
                    mode="ppo",
                    ppo_model=model,
                    memory_bank=bank,
                    mask_memory=(not use_memory),
                    reward_weights=weights,
                    max_ticks_override=max_ticks,
                    collect_l7_diagnostics=True,
                )
                l7_diag = ppo_metrics["l7_availability_causes"]
                gate = validation_gate(ppo_metrics, baseline_rules)
                val_summary = {
                    **gate,
                    "train_seconds": train_sec,
                    "validation_seeds": val_seeds,
                    "reward_weights": asdict(weights),
                    "memory_items": len(bank.items) if use_memory else 0,
                    "ppo": ppo_metrics,
                    "baseline_rules": baseline_rules,
                }
                meta = save_checkpoint(
                    model_id=model_id,
                    model=model,
                    model_cfg=m_cfg.for_job(seed=seed, total_timesteps=max(256, train_timesteps)),
                    seed=seed,
                    use_memory=use_memory,
                    memory_bank=bank if use_memory else None,
                    validation_metrics=val_summary,
                    checkpoints_root=ckpt_root,
                )
                # Verify deterministic checksum & reload integrity of the saved real checkpoint
                restored_bank = MemoryBank(frozen=False)
                reloaded_model, _ = load_verified_checkpoint(
                    model_id,
                    expected_checksum=meta["checksum"],
                    restore_memory=restored_bank,
                    checkpoints_root=ckpt_root,
                )
                probe_engine = SimulationEngine(
                    topology_config=topo,
                    layers_config=layers,
                    seed=int(val_seeds[0]),
                    split="validation",
                    memory_bank=restored_bank if use_memory else MemoryBank(frozen=True),
                    reward_weights=weights,
                    use_simulated_approver=True,
                )
                probe_obs = probe_engine.build_observation(mask_memory=(not use_memory))
                act_orig, _ = model.predict(probe_obs, deterministic=True)
                act_reloaded, _ = reloaded_model.predict(probe_obs, deterministic=True)
                if int(act_orig) != int(act_reloaded):
                    raise RuntimeError(f"Non-deterministic reload detected for checkpoint {model_id}")

                ckpt_status = (
                    ModelStatus.VALIDATED.value
                    if gate["passed"]
                    else ModelStatus.REJECTED_VALIDATION.value
                )
                promotion_verified = ""
                with SessionLocal() as db:
                    row_db = ModelCheckpoint(
                        id=model_id,
                        name=f"GateDiagnostic ({regime_name}, seed={seed})",
                        status=ckpt_status,
                        algorithm=m_cfg.algorithm,
                        seed=seed,
                        use_memory=use_memory,
                        checksum=meta["checksum"],
                        feature_schema_hash=meta["feature_schema_hash"],
                        obs_signature=meta["obs_signature"],
                        action_signature=meta["action_signature"],
                        model_config_payload=meta["model_config"],
                        library_versions=meta["library_versions"],
                        validation_metrics=val_summary,
                    )
                    db.add(row_db)
                    db.commit()
                    if gate["passed"]:
                        promoted = promote_model_checkpoint(
                            db,
                            model_id=model_id,
                            actor="admin1",
                            reason=f"Real checkpoint {model_id} passed unmodified AC20 gate",
                            trace_id=f"gate-{model_id}",
                        )
                        assert eligible_for_simulation(promoted)
                        promotion_verified = "promoted_active"
                        passed_count += 1
                    else:
                        try:
                            promote_model_checkpoint(
                                db,
                                model_id=model_id,
                                actor="admin1",
                                reason="Negative verification: must reject",
                                trace_id=f"gate-{model_id}",
                            )
                            raise AssertionError("Rejected checkpoint unexpectedly promoted")
                        except ValueError:
                            promotion_verified = "blocked_by_gate"

                failed_checks = [k for k, ok in gate["checks"].items() if ok is not True]
                checkpoint_rows.append(
                    {
                        "model_id": model_id,
                        "regime": regime_name,
                        "seed": seed,
                        "use_memory": use_memory,
                        "imitate_rank": imitate_flag,
                        "train_seconds": train_sec,
                        "peak_ram_mb": peak_ram,
                        "rss_delta_peak_mb": res_meta.get("rss_delta_peak_mb"),
                        "f1": ppo_metrics["f1"],
                        "f1_missing_reason": _f1_missing_reason(ppo_metrics),
                        "precision": ppo_metrics["precision"],
                        "recall": ppo_metrics["recall"],
                        "fpr": ppo_metrics["fpr"],
                        "miss_rate": ppo_metrics["miss_rate"],
                        "mean_availability": ppo_metrics["mean_availability"],
                        "resource_cost": ppo_metrics["resource_cost"],
                        "repeat_rate": ppo_metrics["repeat_rate"],
                        "gate_passed": gate["passed"],
                        "check_min_f1": gate["checks"]["min_f1"],
                        "check_min_availability": gate["checks"]["min_availability"],
                        "check_max_f1_drop": gate["checks"]["max_f1_drop_vs_baseline"],
                        "failed_checks": failed_checks,
                        "promotion_verification": promotion_verified,
                        "checksum": meta["checksum"],
                        "proposals": ppo_metrics["diagnostics"]["proposals"],
                        "l7_availability_causes": l7_diag,
                    }
                )
    finally:
        db_engine.dispose()

    # Write flat CSV
    csv_fields = [
        "model_id", "regime", "seed", "use_memory", "imitate_rank",
        "train_seconds", "peak_ram_mb", "rss_delta_peak_mb",
        "f1", "f1_missing_reason", "fpr", "miss_rate", "mean_availability",
        "resource_cost", "repeat_rate", "gate_passed",
        "check_min_f1", "check_min_availability", "check_max_f1_drop",
        "promotion_verification",
    ]
    with (exp_dir / "per_checkpoint.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=csv_fields)
        writer.writeheader()
        for r in checkpoint_rows:
            writer.writerow({k: r[k] for k in csv_fields})

    by_regime: dict[str, dict[str, Any]] = {}
    for regime_name, _, _ in regimes:
        sub = [r for r in checkpoint_rows if r["regime"] == regime_name]
        by_regime[regime_name] = {
            "total": len(sub),
            "passed_gate": sum(1 for r in sub if r["gate_passed"]),
            "passed_min_f1": sum(1 for r in sub if r["check_min_f1"] is True),
            "passed_min_availability": sum(1 for r in sub if r["check_min_availability"] is True),
            "passed_max_f1_drop": sum(1 for r in sub if r["check_max_f1_drop"] is True),
            "f1_missing_seeds": [r["seed"] for r in sub if r["f1"] is None],
            "mean_f1": round(
                sum(float(r["f1"]) for r in sub if r["f1"] is not None)
                / max(1, sum(1 for r in sub if r["f1"] is not None)),
                4,
            ) if any(r["f1"] is not None for r in sub) else None,
            "mean_availability": round(sum(float(r["mean_availability"]) for r in sub) / max(1, len(sub)), 4),
            "mean_miss_rate": round(sum(float(r["miss_rate"]) for r in sub) / max(1, len(sub)), 4),
        }

    summary: dict[str, Any] = {
        "schema_version": EXPERIMENT_SCHEMA_VERSION,
        "exp_id": exp_id,
        "suite": "gate_diagnostic",
        "profile": profile_name,
        "mode_label": "Simulation",
        "git_commit": get_git_commit(),
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "criteria_unmodified": dict(DEFAULT_PROMOTION_CRITERIA),
        "reward_weights": asdict(weights),
        "reward_w_disrupt_override": reward_w_disrupt_override,
        "warm_only": warm_only,
        "seeds": seeds,
        "train_timesteps": train_timesteps,
        "validation_episodes": eval_eps,
        "validation_seeds": val_seeds,
        "passed_checkpoints_count": passed_count,
        "total_checkpoints_count": len(checkpoint_rows),
        "baselines": {
            "baseline_rules": {
                "f1": baseline_rules["f1"],
                "mean_availability": baseline_rules["mean_availability"],
                "miss_rate": baseline_rules["miss_rate"],
                "fpr": baseline_rules["fpr"],
                "self_gate": validation_gate(baseline_rules, baseline_rules),
                "l7_availability_causes": baseline_l7,
            },
            "signal_rank": {
                "f1": rank_metrics["f1"],
                "mean_availability": rank_metrics["mean_availability"],
                "miss_rate": rank_metrics["miss_rate"],
                "fpr": rank_metrics["fpr"],
                "gate_vs_rules": validation_gate(rank_metrics, baseline_rules),
                "l7_availability_causes": rank_l7,
            },
        },
        "by_regime": by_regime,
        "checkpoints": checkpoint_rows,
        "host_resources": _collect_host_resource_meta(),
        "provenance": build_provenance_record(
            exp_id=exp_id,
            suite="gate_diagnostic",
            profile=profile_name,
            seeds=seeds,
            manifest_path=None,
            command_hint=(
                f"uv run --offline python -m app.experiments.gate_diagnostic --profile {profile_name}"
                + (f" --w-disrupt {reward_w_disrupt_override}" if reward_w_disrupt_override is not None else "")
                + (" --warm-only" if warm_only else "")
            ),
            extra={"criteria_unmodified": dict(DEFAULT_PROMOTION_CRITERIA)},
        ),
        "artifact_dir": str(exp_dir),
    }
    (exp_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        f"# Chẩn đoán Cổng Duyệt Checkpoint PPO Thật ({exp_id})",
        "",
        f"- **Profile:** `{profile_name}` | **Seeds:** `{seeds}` | **Train timesteps:** `{train_timesteps}` | **Validation episodes:** `{eval_eps}`",
        f"- **Ngưỡng giữ nguyên (AC20):** `{DEFAULT_PROMOTION_CRITERIA}`",
        f"- **Kết quả tổng:** `{passed_count}/{len(checkpoint_rows)}` checkpoint thật vượt đủ 3 tiêu chí cổng duyệt.",
        "",
        "## Đối chiếu Baseline trên cùng tập Validation",
        f"- `baseline_rules (A_rules)`: F1=`{baseline_rules['f1']}`, Availability=`{baseline_rules['mean_availability']}`, Miss=`{baseline_rules['miss_rate']}`, tự kiểm tra cổng=`{summary['baselines']['baseline_rules']['self_gate']['checks']}`",
        f"- `signal_rank`: F1=`{rank_metrics['f1']}`, Availability=`{rank_metrics['mean_availability']}`, Miss=`{rank_metrics['miss_rate']}`, kiểm tra cổng=`{summary['baselines']['signal_rank']['gate_vs_rules']['checks']}`",
        "",
        "## Tóm tắt theo chế độ huấn luyện",
        "| Chế độ | Đạt tổng | Đạt min_f1 (>=0.15) | Đạt min_avail (>=0.65) | Đạt drop vs rules | F1 TB | Avail TB | Miss TB | Seed thiếu F1 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for rname, rinfo in by_regime.items():
        miss_s = ", ".join(map(str, rinfo["f1_missing_seeds"])) or "—"
        md_lines.append(
            f"| {rname} | {rinfo['passed_gate']}/{rinfo['total']} | {rinfo['passed_min_f1']}/{rinfo['total']} "
            f"| {rinfo['passed_min_availability']}/{rinfo['total']} | {rinfo['passed_max_f1_drop']}/{rinfo['total']} "
            f"| {rinfo['mean_f1'] if rinfo['mean_f1'] is not None else 'N/A'} | {rinfo['mean_availability']} "
            f"| {rinfo['mean_miss_rate']} | {miss_s} |"
        )
    md_lines.append("")
    md_lines.append("## Chi tiết từng Checkpoint thật")
    md_lines.append("| Model ID | F1 | Lý do thiếu F1 | Avail | Miss | min_f1 | min_avail | max_drop | Cổng duyệt |")
    md_lines.append("|---|---|---|---|---|---|---|---|---|")
    for r in checkpoint_rows:
        md_lines.append(
            f"| {r['model_id']} | {r['f1'] if r['f1'] is not None else 'N/A'} | {r['f1_missing_reason'] or '—'} "
            f"| {r['mean_availability']} | {r['miss_rate']} | {r['check_min_f1']} | {r['check_min_availability']} "
            f"| {r['check_max_f1_drop']} | {r['promotion_verification']} |"
        )
    (exp_dir / "report.md").write_text("\n".join(md_lines), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="CyberImmune Real-Checkpoint Promotion Gate Diagnostic")
    parser.add_argument("--profile", choices=["smoke", "research"], default="smoke")
    parser.add_argument("--timesteps", type=int, default=None)
    parser.add_argument("--eval-episodes", type=int, default=None)
    parser.add_argument("--w-disrupt", type=float, default=None, help="Override only reward weight w_disrupt")
    parser.add_argument("--warm-only", action="store_true", help="Train only the warm_imitate_rank regime")
    args = parser.parse_args()
    res = run_gate_diagnostic(
        profile_name=args.profile,
        train_timesteps_override=args.timesteps,
        eval_episodes_override=args.eval_episodes,
        reward_w_disrupt_override=args.w_disrupt,
        warm_only=args.warm_only,
    )
    print(json.dumps(res, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
