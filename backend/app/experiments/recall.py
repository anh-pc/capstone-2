"""Offline simulation only. Keep the original PPO and ABC baselines unchanged."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from app.domain.enums import ACTION_ORDER, ActionType
from app.experiments.metrics import evaluate_policy_on_episodes
from app.experiments.runner import _load_default_configs, _train_ppo, paired_stats
from app.memory.bank import MemoryBank
from app.simulation.engine import SimulationEngine
from app.simulation.splits import EpisodeManifest, episode_seed


class RecallPolicy:
    """Single-observation PPO adapter for the offline evaluator."""

    def __init__(self, model: Any, threshold: float, *, recall: bool = True):
        self.model = model
        self.threshold = threshold
        self.recall = recall

    def predict(self, obs: np.ndarray, deterministic: bool = True) -> tuple[int, Any]:
        choice, state = self.model.predict(obs, deterministic=deterministic)
        slots = obs[:72].reshape(8, 9)
        eligible = (slots[:, 8] == 1) & (slots[:, 5] == 0) & (slots[:, 6] == 0)
        if not eligible.any():
            return int(choice), state
        target = int(np.argmax(np.where(eligible, slots[:, 0], -1)))
        score = float(slots[target, 0])
        memory = obs[74:]
        # Only the overall anomaly leader was queried by the engine.
        matched = (
            self.recall
            and memory[21] == 1
            and memory[18] == 1
            and memory[0] >= 0.90
            and target == int(np.argmax(slots[:, 0]))
            and np.count_nonzero(slots[:, 0] == score) == 1
        )
        if score >= self.threshold or (matched and score >= self.threshold * 0.65):
            return target * len(ACTION_ORDER) + ACTION_ORDER.index(ActionType.RESTRICT_TEMP), state
        return int(choice), state


class SignalPolicy:
    """Observable telemetry only. Calibrated for the synthetic environment."""

    def __init__(
        self,
        *,
        retry: bool = False,
        ranked: bool = False,
        recover: bool = False,
        idle: bool = False,
    ):
        self.retry = retry
        self.ranked = ranked or recover or idle
        self.recover = recover
        self.idle = idle

    def predict(self, obs: np.ndarray, deterministic: bool = True) -> tuple[int, None]:
        slots = obs[:72].reshape(8, 9)
        live = slots[:, 8] == 1
        restricted = slots[:, 5] == 1
        free = live & ~restricted & (slots[:, 6] == 0)
        strength = np.maximum(slots[:, 2], slots[:, 3])
        risk = strength + 0.25 * slots[:, 0]
        focus = int(np.argmax(slots[:, 0]))
        memory = obs[74:]
        threshold = np.full(8, 0.45)
        if (
            memory[21] == 1
            and memory[18] == 1
            and memory[0] >= 0.90
            and np.count_nonzero(slots[:, 0] == slots[focus, 0]) == 1
        ):
            threshold[focus] = 0.30
        urgent = free & (strength >= threshold)
        stable = live & restricted & (slots[:, 6] == 0) & (strength < 0.40)
        if self.ranked:
            risk = slots[:, 0]
            urgent = free & (strength >= 0.15) & ((risk >= 0.39) | (strength >= threshold))
        if self.recover or (self.idle and not stable.any()):
            # Repair residual damage after restrictions expire, only on quiet assets.
            quiet = free & (strength < 0.15) & (slots[:, 0] < 0.30)
            stable |= quiet & (slots[:, 4] < 0.85)
        if urgent.any():
            target = int(np.argmax(np.where(urgent, risk, -1)))
            action = ActionType.RESTRICT_TEMP
        elif (
            self.retry and (live & restricted & (slots[:, 6] == 0) & (strength >= threshold)).any()
        ):
            candidates = live & restricted & (slots[:, 6] == 0) & (strength >= threshold)
            target = int(np.argmax(np.where(candidates, risk, -1)))
            action = ActionType.RESTRICT_TEMP
        elif stable.any():
            priority = slots[:, 4] if self.recover else risk
            target = int(np.argmin(np.where(stable, priority, np.inf)))
            action = ActionType.RESTORE
        else:
            target = int(np.argmax(np.where(live, risk, -1)))
            action = ActionType.MONITOR
        return target * len(ACTION_ORDER) + ACTION_ORDER.index(action), None


# Scenario block and policy names are coupled to preserve previous experiments.
BASE = ("A", "B", "C", "C_off", "Guard", "H", "H_off", "Low")
COMPACT = ("H", "Low", "Signal_off")
SUITES = {
    "recall": (100, BASE),
    "signals": (200, (*BASE, "Signal", "Signal_off")),
    "retry": (300, (*COMPACT, "Retry", "Retry_off")),
    "ranked": (400, (*COMPACT, "Rank", "Rank_off")),
    "idle": (600, ("Rank_off", "Recover_off", "Idle", "Idle_off")),
    "recovery": (500, ("Rank_off", "Recover", "Recover_off")),
}


def summarize(rows: list[dict[str, Any]], names: tuple[str, ...]) -> dict[str, Any]:
    comparisons = {}
    for split in sorted({r["split"] for r in rows}):
        groups = {
            name: [
                dict(seed=r["seed"], **r["metrics"])
                for r in rows
                if r["split"] == split and r["policy"] == name
            ]
            for name in names
        }
        comparisons[split] = {
            f"{name} minus {baseline}": {
                key: paired_stats(groups[name], groups[baseline], key)
                for key in ("miss_rate", "fpr", "mean_availability", "f1", "mean_ttr_ticks")
            }
            for name in names
            for baseline in names
            if baseline != name and baseline in (names[0], name + "_off", "Low")
        }
    return comparisons


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    for label in SUITES:
        modes.add_argument("--" + label, dest="suite", action="store_const", const=label)
    parser.set_defaults(suite="recall")
    args = parser.parse_args()
    offset, names = SUITES[args.suite]
    topo, layers, cfg = _load_default_configs()
    seeds = list(range(42, 47))
    folder = Path("experiments") / args.suite / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    folder.mkdir(parents=True, exist_ok=False)
    print(folder, flush=True)
    audit = EpisodeManifest(
        folder / "manifest.json", seeds, [a.id for a in topo.assets], layers.l1_simulation.max_ticks
    )
    results = []
    for block, seed in enumerate(seeds):
        policies: dict[str, Any] = {
            "A": None,
            "Signal": SignalPolicy(),
            "Retry": SignalPolicy(retry=True),
            "Rank": SignalPolicy(ranked=True),
            "Recover": SignalPolicy(recover=True),
            "Idle": SignalPolicy(idle=True),
        }
        bank = MemoryBank(frozen=True)
        for flag in (False, True):
            if not flag and "B" not in names:
                continue
            if flag and not {"C", "H", "Guard", "Low"}.intersection(names):
                continue
            model, trained, _, _ = _train_ppo(
                topo=topo,
                layers=layers,
                model_cfg=cfg,
                seed=seed,
                timesteps=1024,
                use_memory=flag,
                manifest=audit,
            )
            if not flag:
                policies["B"] = model
                continue
            bank = trained
            bank.frozen = True
            threshold = layers.l3_detection.threshold
            policies.update(
                C=model,
                H=RecallPolicy(model, threshold),
                Guard=RecallPolicy(model, threshold, recall=False),
                Low=RecallPolicy(model, threshold * 0.65, recall=False),
            )
        warm = MemoryBank()
        for i in range(12):
            scenario = episode_seed("train", 100 + block, i)
            engine = SimulationEngine(
                topology_config=topo,
                layers_config=layers,
                seed=scenario,
                split="train",
                memory_bank=warm,
                use_simulated_approver=True,
                episode=i + 1,
            )
            while True:
                out = engine.step()
                audit.record(
                    "train",
                    scenario,
                    seed,
                    "warm",
                    out.events,
                    terminated=out.terminated,
                    truncated=out.truncated,
                )
                if out.terminated or out.truncated:
                    break
        warm.frozen = True
        for split in ("test_known_variant", "test_novel"):
            scenarios = [episode_seed(split, offset + block, i) for i in range(20)]
            for name in names:
                base = name.removesuffix("_off")
                policy = policies[base]
                masked = name.endswith("_off") or name in ("A", "B", "Low")
                metrics = evaluate_policy_on_episodes(
                    topology_config=topo,
                    layers_config=layers,
                    split=split,
                    episode_seeds=scenarios,
                    mode="rules" if policy is None else "ppo",
                    ppo_model=policy,
                    manifest=audit,
                    memory_bank=None if masked else (bank if base == "C" else warm),
                    mask_memory=masked,
                    compare_memory=name + "_off" in names,
                    training_seed=seed,
                    condition=name,
                )
                results.append(dict(seed=seed, split=split, policy=name, metrics=metrics))
    audit.finish()
    for filename, data in (("results", results), ("paired", summarize(results, names))):
        (folder / f"{filename}.json").write_text(
            json.dumps(data, indent=2, allow_nan=False), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
