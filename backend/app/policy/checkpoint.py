from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

import gymnasium
import numpy as np
import stable_baselines3
import torch
from stable_baselines3 import PPO

from app.memory.encoder import get_feature_schema_hash
from app.policy.model_config import ModelInnerConfig
from app.settings import get_settings

_SAFE_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,62}$")


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def current_library_versions() -> dict[str, str]:
    return {
        "python": sys.version.split()[0],
        "torch": str(torch.__version__),
        "stable_baselines3": str(stable_baselines3.__version__),
        "gymnasium": str(gymnasium.__version__),
        "numpy": str(np.__version__),
    }


def resolve_checkpoint_dir(model_id: str, checkpoints_root: Path | None = None) -> Path:
    """Strictly validate model_id and guarantee resolved directory stays inside checkpoints_root."""
    if not _SAFE_MODEL_ID_RE.match(model_id):
        raise ValueError(f"model_id không hợp lệ hoặc chứa ký tự không an toàn: {model_id!r}")
    root = (checkpoints_root or get_settings().checkpoints_dir).resolve()
    target = (root / model_id).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError("Đường dẫn checkpoint vượt ra ngoài thư mục cho phép") from exc
    return target


def save_checkpoint(
    *,
    model_id: str,
    model: PPO,
    model_cfg: ModelInnerConfig,
    seed: int,
    use_memory: bool,
    validation_metrics: dict[str, Any] | None = None,
    checkpoints_root: Path | None = None,
) -> dict[str, Any]:
    """
    Save PPO checkpoint zip + full metadata.json with SHA-256 checksum, signatures, and versions (AC10).
    """
    ckpt_dir = resolve_checkpoint_dir(model_id, checkpoints_root=checkpoints_root)
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    zip_path = ckpt_dir / "model.zip"
    model.save(str(zip_path))

    checksum = compute_file_sha256(zip_path)
    obs_sig = {
        "shape": list(model.observation_space.shape or []),
        "dtype": str(model.observation_space.dtype),
    }
    act_sig = {
        "type": model.action_space.__class__.__name__,
        "n": int(getattr(model.action_space, "n", 0)),
    }
    metadata: dict[str, Any] = {
        "model_id": model_id,
        "algorithm": model_cfg.algorithm,
        "seed": seed,
        "use_memory": use_memory,
        "checksum": checksum,
        "feature_schema_hash": get_feature_schema_hash(),
        "obs_signature": obs_sig,
        "action_signature": act_sig,
        "model_config": model_cfg.model_dump(mode="json"),
        "library_versions": current_library_versions(),
        "validation_metrics": validation_metrics or {},
    }
    meta_path = ckpt_dir / "metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    return metadata


def load_verified_checkpoint(
    model_id: str,
    *,
    expected_obs_shape: list[int] | None = None,
    expected_action_n: int | None = None,
    expected_checksum: str | None = None,
    checkpoints_root: Path | None = None,
) -> tuple[PPO, dict[str, Any]]:
    """
    Safely load a PPO checkpoint ONLY via model_id inside checkpoints_root after verifying:
    - Safe path containment
    - metadata.json existence
    - SHA-256 checksum matches metadata and DB expected_checksum
    - feature_schema_hash and obs/action signatures match current environment
    """
    ckpt_dir = resolve_checkpoint_dir(model_id, checkpoints_root=checkpoints_root)
    zip_path = ckpt_dir / "model.zip"
    meta_path = ckpt_dir / "metadata.json"
    if not zip_path.exists() or not meta_path.exists():
        raise FileNotFoundError(f"Không tìm thấy checkpoint hợp lệ cho model_id={model_id}")

    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    actual_checksum = compute_file_sha256(zip_path)
    recorded_checksum = metadata.get("checksum")
    if not recorded_checksum or actual_checksum != recorded_checksum:
        raise ValueError("Checksum SHA-256 của checkpoint không khớp metadata (có thể đã bị sửa đổi)")
    if expected_checksum and actual_checksum != expected_checksum:
        raise ValueError("Checksum SHA-256 của checkpoint không khớp bản ghi registry trong DB")

    current_schema_hash = get_feature_schema_hash()
    if metadata.get("feature_schema_hash") != current_schema_hash:
        raise ValueError("feature_schema_hash của checkpoint không tương thích với hệ thống hiện tại")

    if expected_obs_shape is not None and metadata.get("obs_signature", {}).get("shape") != expected_obs_shape:
        raise ValueError("observation_space signature của checkpoint không tương thích")
    if expected_action_n is not None and metadata.get("action_signature", {}).get("n") != expected_action_n:
        raise ValueError("action_space signature của checkpoint không tương thích")

    torch.set_num_threads(int(metadata.get("model_config", {}).get("torch_threads", 2)))
    model = PPO.load(str(zip_path), device="cpu")
    return model, metadata
