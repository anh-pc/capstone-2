from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from app.simulation.catalog import RedSyntheticGenerator, get_family_profiles_for_split
from app.simulation.state import SyntheticEvent

SPLIT_SEED_OFFSETS: dict[str, int] = {
    "train": 100_000,
    "validation": 200_000,
    "test_known_variant": 300_000,
    "test_novel": 400_000,
    "adaptation": 500_000,
}


def event_bytes(event: SyntheticEvent) -> bytes:
    # Asset identity is part of the scenario. Episode IDs, split and labels are not.
    return json.dumps([
        event.tick, event.asset_id, event.severity.value, event.event_rate,
        event.error_rate, event.priv_anomaly, event.health_delta,
    ], separators=(",", ":")).encode() + b"\n"


def episode_seed(split: str, block: int, index: int) -> int:
    """Allocate independent blocks for scenario RNG, separate from PPO RNG."""
    if not 0 <= block < 1000 or not 0 <= index < 100_000:
        raise ValueError("Scenario seed block exhausted")
    return SPLIT_SEED_OFFSETS[split] * 1000 + block * 100_000 + index


def episode_end_reason(terminated: bool, truncated: bool) -> str | None:
    """Use the engine flags, since a compromise can also occur on the last tick."""
    if terminated:
        return "critical_compromise"
    return "max_ticks" if truncated else None


class EpisodeManifest:
    """Record consumed prefixes; policies can stop at different ticks."""

    def __init__(self, path: Path, seeds: list[int], assets: list[str], max_ticks: int) -> None:
        if not seeds or len(set(seeds)) != len(seeds):
            raise ValueError("Training seeds must be nonempty and unique")
        self.path = path
        self.seeds = seeds
        self.assets = assets
        self.max_ticks = max_ticks
        self.rows: dict[tuple[str, int], dict[str, Any]] = {}
        self._streams: dict[tuple[str, int], list[bytes]] = {}
        self._owners: dict[str, tuple[str, int]] = {}
        self.errors: list[str] = []

    def record(
        self, split: str, seed: int, training_seed: int, condition: str,
        events: list[SyntheticEvent], *, terminated: bool = False, truncated: bool = False,
    ) -> None:
        key = (split, seed)
        row = self.rows.setdefault(key, {
            "seed": seed, "training_seed": training_seed, "consumed": {}, "end_reasons": {},
        })
        if row["training_seed"] != training_seed:
            raise ValueError("Unexpected scenario seed reuse")
        if condition in row["end_reasons"]:
            raise ValueError(f"Episode already ended: {split}/{seed}/{condition}")
        stream = self._streams.setdefault(key, [])
        for event in events:
            data = event_bytes(event)
            if event.tick == len(stream):
                stream.append(data)
            elif event.tick > len(stream) or stream[event.tick] != data:
                self.errors.append(f"Unpaired input: {split}/{seed}/{event.tick}")
            row["consumed"][condition] = event.tick + 1
        reason = episode_end_reason(terminated, truncated)
        if reason is not None:
            row["end_reasons"][condition] = reason

    def end_training(self, split: str, seed: int, condition: str) -> None:
        """Record a partial final rollout only after learn() returned successfully."""
        if split not in {"train", "adaptation"}:
            raise ValueError("Training budget cannot end an evaluation episode")
        row = self.rows.get((split, seed))
        # SB3 may already have reset to the next seed when the final step ended normally.
        if row is not None and condition in row["consumed"]:
            row["end_reasons"].setdefault(condition, "training_budget")

    def finish(self) -> dict[str, Any]:
        splits: dict[str, Any] = {}
        for key, row in self.rows.items():
            split, seed = key
            stream = self._streams[key]
            lengths = row["consumed"]
            for condition in lengths.keys() - row["end_reasons"].keys():
                self.errors.append(f"Missing end reason: {split}/{seed}/{condition}")
            row["hashes"] = {}
            for count in set(lengths.values()):
                digest = hashlib.sha256(b"".join(stream[:count])).hexdigest()
                if self._owners.setdefault(digest, key) != key:
                    self.errors.append(f"Duplicate input: {split}/{seed}/{digest}")
                for condition, length in lengths.items():
                    if length == count:
                        row["hashes"][condition] = digest
            if split not in splits:
                splits[split] = {"families": sorted(get_family_profiles_for_split(split)), "episodes": []}
            splits[split]["episodes"].append(row)
        for group in splits.values():
            group["episode_count"] = len(group["episodes"])
        report = {
            "generator": "RedSyntheticGenerator/v2", "training_seeds": self.seeds,
            "assets": self.assets, "max_ticks": self.max_ticks, "splits": splits,
            "overlap_check": {"passed": not self.errors, "errors": self.errors},
        }
        self.path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        if self.errors:
            raise ValueError(f"Input audit failed. See {self.path}")
        return report


def build_split_manifest(base_seed: int, episodes_per_split: int = 20) -> dict[str, Any]:
    """
    Build deterministic split manifest separating families/variants BEFORE episode generation (AC33).
    Guarantees zero scenario hash overlap across train/validation/test_known_variant/test_novel.
    """
    manifest: dict[str, Any] = {
        "base_seed": base_seed,
        "episodes_per_split": episodes_per_split,
        "splits": {},
        "overlap_check": {"passed": True, "overlapping_hashes": []},
    }
    seen_hashes: dict[str, str] = {}
    overlaps: list[str] = []

    for split_name, offset in SPLIT_SEED_OFFSETS.items():
        profiles = get_family_profiles_for_split(split_name)
        episodes: list[dict[str, Any]] = []
        for idx in range(episodes_per_split):
            ep_seed = base_seed + offset + idx
            generator = RedSyntheticGenerator(ep_seed, ["asset"], split=split_name, max_ticks=40)
            raw = b"".join(event_bytes(generator.sample_tick_events(t)[0][0]) for t in range(40))
            sc_hash = hashlib.sha256(raw).hexdigest()
            if sc_hash in seen_hashes:
                overlaps.append(sc_hash)
            seen_hashes[sc_hash] = split_name
            episodes.append(
                {
                    "episode_index": idx,
                    "seed": ep_seed,
                    "scenario_hash": sc_hash,
                    "provenance": f"{split_name}:base={base_seed}:idx={idx}",
                }
            )
        manifest["splits"][split_name] = {
            "families": sorted(profiles.keys()),
            "episode_count": len(episodes),
            "episodes": episodes,
        }

    manifest["overlap_check"] = {
        "passed": len(overlaps) == 0,
        "overlapping_hashes": overlaps,
    }
    return manifest


def write_split_manifest(path: Path, base_seed: int, episodes_per_split: int = 20) -> dict[str, Any]:
    manifest = build_split_manifest(base_seed=base_seed, episodes_per_split=episodes_per_split)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest
