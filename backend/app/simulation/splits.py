from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from app.simulation.catalog import get_family_profiles_for_split

SPLIT_SEED_OFFSETS: dict[str, int] = {
    "train": 100_000,
    "validation": 200_000,
    "test_known_variant": 300_000,
    "test_novel": 400_000,
}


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
        profile_signature = {
            k: {
                "event_rate_range": list(v.event_rate_range),
                "error_rate_range": list(v.error_rate_range),
                "priv_anomaly_range": list(v.priv_anomaly_range),
                "health_delta_range": list(v.health_delta_range),
            }
            for k, v in sorted(profiles.items())
        }
        episodes: list[dict[str, Any]] = []
        for idx in range(episodes_per_split):
            ep_seed = base_seed + offset + idx
            raw = json.dumps(
                {
                    "split": split_name,
                    "episode_seed": ep_seed,
                    "families": sorted(profiles.keys()),
                    "profile_signature": profile_signature,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            sc_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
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
