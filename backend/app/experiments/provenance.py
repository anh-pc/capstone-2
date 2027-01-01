"""Immutable experiment provenance & artifact quality gate (WP1, Section 4.1)."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil
import torch

from app.experiments.report import get_git_commit
from app.settings import CONFIGS_ROOT

EXPERIMENT_SCHEMA_VERSION = "cyberimmune-exp-v2"

_CONFIG_FILES: tuple[tuple[str, str], ...] = (
    ("network_default", "network/default.yaml"),
    ("network_legacy_v1", "network/legacy_coupled_v1.yaml"),
    ("layers_default", "layers/default.yaml"),
    ("model_small", "models/small.yaml"),
    ("model_base", "models/base.yaml"),
    ("model_deep", "models/deep.yaml"),
    ("profile_smoke", "profiles/smoke.yaml"),
    ("profile_research", "profiles/research.yaml"),
    ("profile_demo", "profiles/demo.yaml"),
)

_LIB_PACKAGES: tuple[str, ...] = (
    "numpy",
    "torch",
    "stable-baselines3",
    "gymnasium",
    "fastapi",
    "sqlalchemy",
    "pydantic",
    "networkx",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_config_hashes() -> dict[str, str]:
    hashes: dict[str, str] = {}
    for key, rel in _CONFIG_FILES:
        p = CONFIGS_ROOT / rel
        if p.is_file():
            hashes[key] = sha256_file(p)
    return hashes


def collect_library_versions() -> dict[str, str]:
    versions: dict[str, str] = {"python": platform.python_version()}
    for pkg in _LIB_PACKAGES:
        try:
            versions[pkg.replace("-", "_")] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            versions[pkg.replace("-", "_")] = "unknown"
    return versions


def collect_host_resources() -> dict[str, Any]:
    vm = psutil.virtual_memory()
    return {
        "platform": platform.platform(),
        "processor": platform.processor(),
        "python_version": platform.python_version(),
        "cpu_count_logical": psutil.cpu_count(logical=True),
        "cpu_count_physical": psutil.cpu_count(logical=False),
        "total_system_ram_mb": round(vm.total / (1024 * 1024), 1),
        "torch_num_threads": int(torch.get_num_threads()),
    }


def build_provenance_record(
    *,
    exp_id: str,
    suite: str,
    profile: str,
    seeds: list[int],
    manifest_path: Path | None,
    command_hint: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    manifest_sha = sha256_file(manifest_path) if manifest_path is not None and manifest_path.is_file() else None
    record: dict[str, Any] = {
        "schema_version": EXPERIMENT_SCHEMA_VERSION,
        "exp_id": exp_id,
        "suite": suite,
        "profile": profile,
        "mode_label": "Simulation / Mô phỏng",
        "git_commit": get_git_commit(),
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "seeds": [int(s) for s in seeds],
        "config_hashes": compute_config_hashes(),
        "manifest_sha256": manifest_sha,
        "library_versions": collect_library_versions(),
        "host_resources": collect_host_resources(),
        "command_hint": command_hint,
    }
    if extra:
        record["extra"] = extra
    return record


def verify_experiment_artifact(
    exp_dir: Path,
    *,
    require_v2: bool = False,
) -> dict[str, Any]:
    """Audit an experiment artifact folder for schema, provenance, split overlap, and pairing integrity."""
    errors: list[str] = []
    checks: dict[str, bool] = {}

    summary_path = exp_dir / "summary.json"
    if not summary_path.is_file():
        return {
            "passed": False,
            "exp_id": exp_dir.name,
            "suite": None,
            "schema_version": None,
            "checks": {"summary_exists": False},
            "errors": [f"Missing summary.json in {exp_dir}"],
        }
    checks["summary_exists"] = True

    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "passed": False,
            "exp_id": exp_dir.name,
            "suite": None,
            "schema_version": None,
            "checks": {"summary_exists": True, "summary_valid_json": False},
            "errors": [f"Invalid summary.json: {exc}"],
        }
    checks["summary_valid_json"] = True

    exp_id = summary.get("exp_id")
    suite = summary.get("suite")
    profile = summary.get("profile")
    mode_label = str(summary.get("mode_label") or "")
    if not exp_id or not suite or not profile:
        errors.append("summary.json missing required identity fields (exp_id/suite/profile)")
    if "Simulation" not in mode_label:
        errors.append(f"mode_label must declare Simulation (got {mode_label!r})")
    checks["identity_and_mode_label"] = bool(exp_id and suite and profile and "Simulation" in mode_label)

    provenance = summary.get("provenance")
    schema_ver = summary.get("schema_version") or (
        provenance.get("schema_version") if isinstance(provenance, dict) else None
    )
    if require_v2 or provenance is not None:
        prov_ok = (
            isinstance(provenance, dict)
            and schema_ver == EXPERIMENT_SCHEMA_VERSION
            and bool(provenance.get("config_hashes"))
            and bool(provenance.get("git_commit"))
            and bool(provenance.get("library_versions"))
        )
        checks["provenance_v2"] = prov_ok
        if not prov_ok:
            errors.append(
                f"Provenance check failed (expected schema_version={EXPERIMENT_SCHEMA_VERSION}, config_hashes, git_commit, library_versions)"
            )
    else:
        checks["provenance_v2"] = False

    if summary.get("split_overlap_passed") is False:
        checks["summary_split_overlap"] = False
        errors.append("summary.json reports split_overlap_passed=False")

    manifest_path = exp_dir / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"Invalid manifest.json: {exc}")
            checks["manifest_valid"] = False
        else:
            checks["manifest_valid"] = True
            if isinstance(provenance, dict) and provenance.get("manifest_sha256"):
                actual_sha = sha256_file(manifest_path)
                sha_ok = actual_sha == provenance["manifest_sha256"]
                checks["manifest_sha256_match"] = sha_ok
                if not sha_ok:
                    errors.append(
                        f"manifest.json SHA-256 mismatch: expected {provenance['manifest_sha256']}, got {actual_sha}"
                    )

            overlap = manifest.get("overlap_check") or {}
            overlap_ok = overlap.get("passed") is True and not overlap.get("errors")
            checks["split_overlap_passed"] = overlap_ok
            if not overlap_ok:
                errors.append(f"Manifest overlap_check failed: {overlap.get('errors')}")

            splits = manifest.get("splits") or {}
            dup_found = False
            pairing_ok = True
            end_reason_ok = True
            allowed_eval_reasons = {"critical_compromise", "max_ticks"}
            for split_name, group in splits.items():
                episodes = group.get("episodes") or []
                seen_seeds: set[int] = set()
                expected_conds: set[str] | None = None
                for ep in episodes:
                    ep_seed = int(ep["seed"])
                    if ep_seed in seen_seeds:
                        dup_found = True
                        errors.append(f"Duplicate episode seed {ep_seed} in split {split_name}")
                    seen_seeds.add(ep_seed)
                    consumed_conds = set((ep.get("consumed") or {}).keys())
                    end_reasons = ep.get("end_reasons") or {}
                    if split_name in {"validation", "test_known_variant", "test_novel"}:
                        if expected_conds is None:
                            expected_conds = consumed_conds
                        elif consumed_conds != expected_conds:
                            pairing_ok = False
                            errors.append(
                                f"Unpaired conditions in {split_name} seed {ep_seed}: {sorted(consumed_conds)} != {sorted(expected_conds)}"
                            )
                        if not set(end_reasons.values()) <= allowed_eval_reasons:
                            end_reason_ok = False
                            errors.append(
                                f"Invalid evaluation end_reasons in {split_name} seed {ep_seed}: {end_reasons}"
                            )
            checks["no_duplicate_episodes"] = not dup_found
            checks["paired_eval_conditions"] = pairing_ok
            checks["valid_eval_end_reasons"] = end_reason_ok

    paired = summary.get("paired_differences")
    if isinstance(paired, dict):
        pairs_ok = True
        for key, stats in paired.items():
            if not isinstance(stats, dict):
                continue
            valid_p = int(stats.get("valid_pairs", 0))
            total_p = int(stats.get("total_pairs", 0))
            missing_s = stats.get("missing_seeds") or []
            if valid_p + len(missing_s) != total_p:
                pairs_ok = False
                errors.append(f"Paired counts inconsistent for {key}: {valid_p} + {len(missing_s)} != {total_p}")
            if valid_p == 0 and stats.get("mean") is not None:
                pairs_ok = False
                errors.append(f"Paired diff {key} replaced missing mean with {stats.get('mean')} instead of None")
        checks["paired_missingness_integrity"] = pairs_ok

    return {
        "passed": len(errors) == 0,
        "exp_id": exp_id,
        "suite": suite,
        "schema_version": schema_ver,
        "checks": checks,
        "errors": errors,
    }
