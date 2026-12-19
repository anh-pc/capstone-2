"""Offline paired PPO experiment. Simulation / Mô phỏng only."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from app.defense.reward import RewardWeights
from app.experiments.metrics import evaluate_policy_on_episodes
from app.experiments.runner import (
    _load_default_configs,
    _memory_snapshot,
    _policy_digest,
    _train_ppo,
    paired_stats,
)
from app.memory.bank import MemoryBank
from app.simulation.splits import EpisodeManifest, episode_seed

METRICS = ("f1", "miss_rate", "mean_availability", "mean_episode_reward", "fpr", "repeat_rate")


def run_experiment(
    output: Path, seeds: list[int], steps: int, episodes: int, penalty: float = 0.15,
    *, variant: str = "cooldown", entropy: float = 0.01,
) -> dict[str, Any]:
    if not 0 < penalty <= 1 or not 1 <= episodes <= 100_000 or not 256 <= steps <= 200_000:
        raise ValueError("Invalid cooldown penalty, episode count or step budget")
    if any(not 0 <= seed <= 2_147_483_647 for seed in seeds) or len(seeds) > 1000:
        raise ValueError("Invalid training seeds")
    topo, layers, cfg = _load_default_configs()
    reference = RewardWeights()
    candidates = {
        "capacity": reference,
        "entropy": reference,
        "cooldown": replace(reference, cooldown_penalty=penalty),
        "terminal": replace(reference, w_unresolved=0.5, w_early_loss=3.0),
    }
    if variant not in candidates:
        raise ValueError("Unknown experiment")
    variants = {"old": reference, "new": candidates[variant]}
    configs = {"old": cfg, "new": cfg}
    if variant == "entropy":
        configs["new"] = type(cfg).model_validate({**cfg.model_dump(), "ent_coef": entropy})
    audit = EpisodeManifest(
        output / "manifest.json", seeds, [a.id for a in topo.assets], layers.l1_simulation.max_ticks,
    )
    output.mkdir(parents=True, exist_ok=False)
    rows: dict[str, list[dict[str, Any]]] = {}

    def evaluate(
        name: str, seed: int, scenarios: list[int], model: Any, bank: MemoryBank, masked: bool,
    ) -> None:
        # One scoring rule for all arms. Never update a policy or its bank on validation.
        stats = evaluate_policy_on_episodes(
            topology_config=topo, layers_config=layers, split="validation",
            episode_seeds=scenarios, mode="rules" if model is None else "ppo",
            ppo_model=model, memory_bank=bank, mask_memory=masked, compare_memory=not masked,
            manifest=audit, training_seed=seed, condition=name, reward_weights=reference,
        )
        if stats["episodes_completed"] != episodes:
            raise RuntimeError("Incomplete validation")
        rows.setdefault(name, []).append({
            "ent_coef": model.ent_coef if model is not None else None,
            "seed": seed, "actual_steps": model.num_timesteps if model is not None else 0,
            "policy_sha256": _policy_digest(model) if model is not None else None,
            "by_end": stats["by_end"],
            "capacity": bank.capacity, "evictions": bank.evictions,
            "stored_items": len(bank.items), "same_state": stats.get("same_state_memory"),
            **{k: stats[k] for k in (*METRICS, "memory_hit_rate", "reward_per_tick",
                                   "total_ticks", "diagnostics", "confusion_matrix")},
        })

    for block, seed in enumerate(seeds):
        scenarios = [episode_seed("validation", block, i) for i in range(episodes)]
        evaluate("A", seed, scenarios, None, MemoryBank(frozen=True), True)
        for arm, weights in variants.items():
            for enabled in (False, True):
                name = arm + ("_C" if enabled else "_B")
                bank = MemoryBank(capacity=16) if variant == "capacity" and arm == "new" else MemoryBank()
                model, bank, _, _ = _train_ppo(
                    memory_bank=bank,
                    topo=topo, layers=layers, model_cfg=configs[arm], seed=seed, timesteps=steps,
                    use_memory=enabled, reward_weights=weights, manifest=audit, condition=name,
                )
                bank.frozen = True
                snapshot = _memory_snapshot(bank)
                digest = _policy_digest(model)
                evaluate(name, seed, scenarios, model, bank, not enabled)
                if enabled:
                    evaluate(name + "_off", seed, scenarios, model, bank, True)
                if snapshot != _memory_snapshot(bank) or digest != _policy_digest(model):
                    raise RuntimeError("Validation mutated the policy or memory")

    audit.finish()
    pairs = [("new_B", "old_B"), ("new_C", "old_C")]
    for prefix in variants:
        b, c = prefix + "_B", prefix + "_C"
        pairs.extend([(b, "A"), (c, b), (c, c + "_off")])
    report = {
        "mode": "Simulation / Mô phỏng", "split": "validation", "seeds": seeds,
        "requested_steps": steps, "episodes_per_seed": episodes,
        "max_ticks": layers.l1_simulation.max_ticks, "scoring": asdict(reference),
        "variant": variant,
        "model_configs": {k: c.model_dump() for k, c in configs.items()},
        "training": {name: asdict(w) for name, w in variants.items()}, "rows": rows,
        "paired": {
            f"{left}-{right}": {k: paired_stats(rows[left], rows[right], k) for k in METRICS}
            for left, right in pairs
        },
    }
    (output / "summary.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8",
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory for this run")
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    parser.add_argument("--steps", type=int, default=1024)
    parser.add_argument("--episodes", type=int, default=15)
    parser.add_argument("--penalty", type=float, default=0.15)
    parser.add_argument("--variant", choices=["cooldown", "terminal", "entropy", "capacity"], default="cooldown")
    parser.add_argument("--entropy", type=float, default=0.01)
    args = parser.parse_args()
    run_experiment(
        args.output, args.seeds, args.steps, args.episodes, args.penalty,
        variant=args.variant, entropy=args.entropy,
    )
    print(args.output / "summary.json")


if __name__ == "__main__":
    main()
