"""Paired offline PPO and Memory study."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from app.defense.signals import SignalPolicy
from app.experiments.metrics import evaluate_policy_on_episodes
from app.experiments.recall import summarize
from app.experiments.runner import _load_default_configs, _train_ppo
from app.simulation.splits import EpisodeManifest, episode_seed

_DEFAULT_EXPERIMENTS_ROOT = Path(__file__).resolve().parents[2] / "experiments"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    folder = args.output or (
        _DEFAULT_EXPERIMENTS_ROOT / "imitate" / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    )
    folder.mkdir(parents=True)
    print(folder, flush=True)
    topo, layers, cfg = _load_default_configs()
    seeds = list(range(42, 47))
    audit = EpisodeManifest(
        folder / "manifest.json", seeds, [a.id for a in topo.assets], layers.l1_simulation.max_ticks
    )
    rows = []
    names = ("C", "Warm", "Warm_off", "Rank", "Selective", "Selective_off")
    for block, seed in enumerate(seeds):
        models = {}
        for name in ("C", "Warm"):
            models[name] = _train_ppo(
                topo=topo,
                layers=layers,
                model_cfg=cfg.model_copy(update={"imitate_rank": name == "Warm"}),
                seed=seed,
                timesteps=1024,
                use_memory=True,
                manifest=audit,
                condition=name,
            )
        print(seed, [v[2] for v in models.values()], flush=True)
        for split in ("test_known_variant", "test_novel"):
            scenarios = [episode_seed(split, 710 + block, i) for i in range(20)]
            for name in names:
                model, bank, seconds, _ = models["C" if name == "C" else "Warm"]
                bank.frozen = True
                bank.selective = name.startswith("Selective")
                if name.startswith(("Rank", "Selective")):
                    model = SignalPolicy(ranked=True, selective=name.startswith("Selective"))
                metrics = evaluate_policy_on_episodes(
                    topology_config=topo,
                    layers_config=layers,
                    split=split,
                    episode_seeds=scenarios,
                    mode="ppo",
                    ppo_model=model,
                    manifest=audit,
                    memory_bank=bank,
                    mask_memory=name.endswith("_off"),
                    compare_memory=name in ("Warm", "Selective"),
                    training_seed=seed,
                    condition=name,
                )
                rows.append(
                    dict(
                        seed=seed,
                        split=split,
                        policy=name,
                        metrics=metrics,
                        training_seconds=seconds if name.startswith(("C", "Warm")) else None,
                    )
                )
    audit.finish()
    for key, data in (("results", rows), ("paired", summarize(rows, names))):
        (folder / f"{key}.json").write_text(
            json.dumps(data, indent=2, allow_nan=False), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
