from __future__ import annotations

import hashlib
import json

import numpy as np

from app.domain.enums import CRITICALITY_NORM, Criticality
from app.simulation.state import AssetRuntimeState

ENCODER_VERSION = "enc-v1.0"

MEMORY_FEATURE_NAMES: tuple[str, ...] = (
    "anomaly_score",
    "event_rate",
    "priv_anomaly",
    "error_rate",
    "health_deficit",
    "criticality_norm",
    "is_restricted",
    "is_isolated",
)

OBSERVATION_PER_ASSET_FEATURES: tuple[str, ...] = (
    "anomaly_score",
    "event_rate_norm",
    "priv_anomaly",
    "error_rate",
    "health",
    "is_restricted",
    "is_isolated",
    "criticality_norm",
    "slot_mask",
)

OBSERVATION_GLOBAL_FEATURES: tuple[str, ...] = (
    "tick_frac",
    "availability",
)


def encode_asset_vector(state: AssetRuntimeState, tick: int) -> np.ndarray:
    """Encode an asset's observable state (NO ground truth!) into an L2-normalized float32 vector."""
    raw = np.array(
        [
            float(state.anomaly_score),
            float(state.event_rate),
            float(state.priv_anomaly),
            float(state.error_rate),
            float(max(0.0, 1.0 - state.health)),
            float(CRITICALITY_NORM.get(state.criticality, 0.5)),
            1.0 if state.is_restricted(tick) else 0.0,
            1.0 if state.is_isolated(tick) else 0.0,
        ],
        dtype=np.float32,
    )
    norm = float(np.linalg.norm(raw))
    if norm <= 1e-8 or not np.isfinite(norm):
        return np.zeros_like(raw)
    return (raw / norm).astype(np.float32)


def encode_raw_features(
    *,
    anomaly_score: float,
    event_rate: float,
    priv_anomaly: float,
    error_rate: float,
    health: float = 1.0,
    criticality: Criticality = Criticality.MEDIUM,
    is_restricted: bool = False,
    is_isolated: bool = False,
) -> np.ndarray:
    raw = np.array(
        [
            float(anomaly_score),
            float(event_rate),
            float(priv_anomaly),
            float(error_rate),
            float(max(0.0, 1.0 - health)),
            float(CRITICALITY_NORM.get(criticality, 0.5)),
            1.0 if is_restricted else 0.0,
            1.0 if is_isolated else 0.0,
        ],
        dtype=np.float32,
    )
    norm = float(np.linalg.norm(raw))
    if norm <= 1e-8 or not np.isfinite(norm):
        return np.zeros_like(raw)
    return (raw / norm).astype(np.float32)


def get_feature_schema() -> dict[str, object]:
    """Canonical observable feature schema (strictly excludes ground-truth fields)."""
    return {
        "schema_version": "obs-v1.0",
        "encoder_version": ENCODER_VERSION,
        "max_asset_slots": 8,
        "per_asset_features": list(OBSERVATION_PER_ASSET_FEATURES),
        "global_features": list(OBSERVATION_GLOBAL_FEATURES),
        "memory_block": {
            "top_k_max": 3,
            "per_match_dims": 6,  # similarity + 5 action one-hot
            "hit_mask_dims": 3,
            "memory_enabled_dim": 1,
            "total_dims": 22,
        },
        "total_obs_dim": 8 * 9 + 2 + 22,  # 96
        "memory_feature_names": list(MEMORY_FEATURE_NAMES),
    }


def get_feature_schema_hash() -> str:
    canonical = json.dumps(get_feature_schema(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
