from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import os
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text

from app.api.security import hash_password
from app.domain.enums import ConfigKind, ConfigStatus, DecisionSource, Role, RunStatus
from app.experiments.metrics import evaluate_policy_on_episodes
from app.experiments.pareto_audit import run_pareto_audit
from app.experiments.provenance import (
    compute_config_hashes,
    sha256_file,
    verify_experiment_artifact,
)
from app.experiments.report import get_git_commit
from app.experiments.runner import (
    persist_experiment_summary,
    run_abc_suite,
    run_arch_suite,
    run_forgetting_suite,
)
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MemoryBank
from app.persistence.audit import record_audit
from app.persistence.config_service import (
    canonicalize_payload,
    get_active_config,
    snapshot_active_configs,
    sync_network_tables_from_config,
    validate_config_payload,
)
from app.persistence.db import Base, get_engine, get_session_factory
from app.persistence.models import ConfigVersion, ModelCheckpoint, Run, User
from app.persistence.seed import seed_database
from app.policy.promotion import (
    DEFAULT_PROMOTION_CRITERIA,
    eligible_for_simulation,
    get_active_model,
)
from app.policy.training_worker import training_manager
from app.settings import CONFIGS_ROOT, PROJECT_ROOT, get_settings
from app.simulation.run_manager import run_manager
from app.simulation.splits import SPLIT_SEED_OFFSETS, episode_seed
from app.simulation.topology import NetworkTopologyConfig


def cmd_seed(_args: argparse.Namespace) -> None:
    Base.metadata.create_all(bind=get_engine())
    with get_session_factory()() as db:
        summary = seed_database(db)
    print(json.dumps({"status": "seeded", **summary}, ensure_ascii=False))
    print(
        "\nLưu ý bảo mật (AC02): Không có mật khẩu mặc định nào được commit.\n"
        "Tạo tài khoản nội bộ cho 3 vai trò (admin / analyst / viewer) bằng lệnh:\n"
        "  powershell -ExecutionPolicy Bypass -File scripts\\create-user.ps1 -Username admin1 -Role admin\n"
        "  powershell -ExecutionPolicy Bypass -File scripts\\create-user.ps1 -Username analyst1 -Role analyst\n"
        "  powershell -ExecutionPolicy Bypass -File scripts\\create-user.ps1 -Username viewer1 -Role viewer\n"
    )


def cmd_create_user(args: argparse.Namespace) -> None:
    role = Role(args.role)
    password: str
    if args.password_env:
        password = os.environ.get(args.password_env, "")
        if not password:
            print(f"Biến môi trường {args.password_env} rỗng hoặc chưa được thiết lập.", file=sys.stderr)
            sys.exit(1)
    else:
        password = getpass.getpass(f"Nhập mật khẩu cho tài khoản '{args.username}' ({role.value}): ")
        confirm = getpass.getpass("Xác nhận mật khẩu: ")
        if password != confirm:
            print("Mật khẩu xác nhận không khớp.", file=sys.stderr)
            sys.exit(1)
    if len(password) < 8:
        print("Mật khẩu phải có ít nhất 8 ký tự.", file=sys.stderr)
        sys.exit(1)

    Base.metadata.create_all(bind=get_engine())
    with get_session_factory()() as db:
        existing = db.execute(select(User).where(User.username == args.username)).scalars().first()
        if existing is not None:
            existing.password_hash = hash_password(password)
            existing.role = role.value
            existing.is_active = True
            db.commit()
            print(f"Đã cập nhật tài khoản '{args.username}' với vai trò '{role.value}'.")
        else:
            user = User(
                username=args.username,
                password_hash=hash_password(password),
                role=role.value,
                is_active=True,
            )
            db.add(user)
            db.commit()
            print(f"Đã tạo tài khoản '{args.username}' với vai trò '{role.value}'.")


def cmd_train(args: argparse.Namespace) -> None:
    Base.metadata.create_all(bind=get_engine())
    with get_session_factory()() as db:
        seed_database(db)
        job = training_manager.start_job(
            db,
            profile=args.profile,
            seed=args.seed,
            use_memory=(not args.no_memory),
            total_timesteps=args.timesteps,
            created_by="cli",
            imitate_rank=True if getattr(args, "imitate_rank", False) else None,
            imitate_recover=True if getattr(args, "imitate_recover", False) else None,
            run_sync=True,
        )
        print(
            json.dumps(
                {
                    "job_id": job.id,
                    "status": job.status,
                    "model_id": job.model_id,
                    "current_timesteps": job.current_timesteps,
                    "episodes_completed": job.episodes_completed,
                    "model_updates": job.model_updates,
                    "validation_metrics": job.validation_metrics,
                    "error_message": job.error_message,
                },
                indent=2,
                ensure_ascii=False,
            )
        )


def cmd_eval(args: argparse.Namespace) -> None:
    import yaml

    with (CONFIGS_ROOT / "network" / "default.yaml").open("r", encoding="utf-8") as fh:
        topo = NetworkTopologyConfig.model_validate(yaml.safe_load(fh))
    with (CONFIGS_ROOT / "layers" / "default.yaml").open("r", encoding="utf-8") as fh:
        layers = SystemLayersConfig.model_validate(yaml.safe_load(fh))

    block = (args.seed % 1000) if args.split in SPLIT_SEED_OFFSETS else 0
    seeds = (
        [episode_seed(args.split, block, i) for i in range(args.episodes)]
        if args.split in SPLIT_SEED_OFFSETS
        else [args.seed + 300_000 + i for i in range(args.episodes)]
    )
    ppo_model = None
    mode = "rules"
    mem_bank = MemoryBank(frozen=True)
    mask_memory = True
    if args.model_id:
        from app.policy.checkpoint import load_verified_checkpoint

        expected_checksum: str | None = None
        with contextlib.suppress(Exception), get_session_factory()() as db:
            ckpt = db.get(ModelCheckpoint, args.model_id)
            if ckpt is not None:
                expected_checksum = ckpt.checksum

        restored_bank = MemoryBank(frozen=False)
        ppo_model, meta = load_verified_checkpoint(
            args.model_id,
            expected_checksum=expected_checksum,
            restore_memory=restored_bank,
        )
        restored_bank.frozen = True
        mem_bank = restored_bank
        mask_memory = bool(getattr(args, "mask_memory", False) or not meta.get("use_memory", False))
        mode = "ppo"

    res = evaluate_policy_on_episodes(
        topology_config=topo,
        layers_config=layers,
        split=args.split,
        episode_seeds=seeds,
        mode=mode,
        ppo_model=ppo_model,
        memory_bank=mem_bank,
        mask_memory=mask_memory,
        max_ticks_override=args.max_ticks,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))


def cmd_experiment(args: argparse.Namespace) -> None:
    if args.suite == "abc":
        res = run_abc_suite(
            profile_name=args.profile,
            train_timesteps_override=args.timesteps,
            eval_episodes_override=args.eval_episodes,
        )
        db_suite = "abc"
    elif args.suite == "arch":
        res = run_arch_suite(
            profile_name=args.profile,
            train_timesteps_override=args.timesteps,
            eval_episodes_override=args.eval_episodes,
        )
        db_suite = "arch"
    elif args.suite == "pareto":
        res = run_pareto_audit(
            profile_name=args.profile,
            train_timesteps_override=args.timesteps,
            eval_episodes_override=args.eval_episodes,
        )
        db_suite = "pareto_audit"
    elif args.suite == "p1_p3":
        from app.experiments.p1_p3_study import run_p1_p3_study

        res = run_p1_p3_study(
            profile_name=args.profile,
            train_timesteps_override=args.timesteps,
            eval_episodes_override=args.eval_episodes,
        )
        db_suite = "p1_p3_upgrade"
    else:
        res = run_forgetting_suite(
            profile_name=args.profile,
            train_timesteps_override=args.timesteps,
        )
        db_suite = "forgetting"
    persist_experiment_summary(res, suite=db_suite, profile=args.profile, created_by="cli")
    print(json.dumps(res, indent=2, ensure_ascii=False))


def cmd_import_artifact(args: argparse.Namespace) -> None:
    """Verify a cyberimmune-exp-v2 artifact directory and persist it into the DB."""
    target = Path(args.dir).resolve()
    audit = verify_experiment_artifact(target, require_v2=True)
    if not audit["passed"]:
        print(
            json.dumps(
                {"status": "rejected", "mode_label": "Simulation / Mô phỏng", "audit": audit},
                indent=2,
                ensure_ascii=False,
            )
        )
        sys.exit(1)
    summary = json.loads((target / "summary.json").read_text(encoding="utf-8"))
    summary.setdefault("artifact_dir", str(target))
    db_suite = str(summary["suite"])
    profile = str(summary["profile"])
    persist_experiment_summary(
        summary,
        suite=db_suite,
        profile=profile,
        created_by=str(args.created_by),
    )
    print(
        json.dumps(
            {
                "status": "imported",
                "mode_label": "Simulation / Mô phỏng",
                "exp_id": str(summary["exp_id"]),
                "suite": db_suite,
                "profile": profile,
                "artifact_dir": str(target),
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def _resolve_sqlite_path() -> Path:
    db_url = get_settings().database_url
    if not db_url.startswith("sqlite:///"):
        raise RuntimeError("Backup/restore cục bộ chỉ hỗ trợ SQLite DATABASE_URL (sqlite:///...)")
    return Path(db_url.removeprefix("sqlite:///")).resolve()


def cmd_doctor(_args: argparse.Namespace) -> None:
    settings = get_settings()
    checks: dict[str, Any] = {}
    errors: list[str] = []
    try:
        Base.metadata.create_all(bind=get_engine())
        with get_session_factory()() as db:
            db.execute(text("SELECT 1"))
            checks["database"] = "ok"
            active_configs = {}
            for kind in (ConfigKind.NETWORK, ConfigKind.SYSTEM_LAYERS, ConfigKind.MODEL):
                row = get_active_config(db, kind)
                active_configs[kind.value] = (
                    {"version": row.version, "sha256": row.sha256} if row is not None else None
                )
            checks["active_configs"] = active_configs
            active_m = get_active_model(db)
            if active_m is not None:
                zip_path = settings.checkpoints_dir / active_m.id / "model.zip"
                on_disk = zip_path.is_file()
                checks["active_model"] = {
                    "id": active_m.id,
                    "eligible": eligible_for_simulation(active_m),
                    "on_disk": on_disk,
                }
                if not on_disk:
                    errors.append(f"Active checkpoint {active_m.id} missing {zip_path}")
            else:
                checks["active_model"] = None
    except Exception as exc:
        checks["database"] = f"error: {exc}"
        errors.append(f"Database check failed: {exc}")

    for label, dpath in (("checkpoints_dir", settings.checkpoints_dir), ("experiments_dir", settings.experiments_dir)):
        try:
            dpath.mkdir(parents=True, exist_ok=True)
            probe = dpath / ".doctor_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            checks[label] = "writable"
        except Exception as exc:
            checks[label] = f"error: {exc}"
            errors.append(f"{label} not writable: {exc}")

    report = {
        "mode_label": "Simulation / Mô phỏng",
        "healthy": len(errors) == 0,
        "git_commit": get_git_commit(),
        "promotion_criteria": dict(DEFAULT_PROMOTION_CRITERIA),
        "config_hashes": compute_config_hashes(),
        "checks": checks,
        "errors": errors,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if errors:
        sys.exit(1)


def cmd_verify_artifacts(args: argparse.Namespace) -> None:
    if args.dir:
        targets = [Path(args.dir).resolve()]
    else:
        exp_root = get_settings().experiments_dir
        targets = sorted(
            [p for p in exp_root.iterdir() if p.is_dir() and (p / "summary.json").is_file()],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )[: max(1, int(args.limit))]

    results = [verify_experiment_artifact(t, require_v2=bool(args.require_v2)) for t in targets]
    all_passed = bool(results) and all(r["passed"] for r in results)
    print(
        json.dumps(
            {
                "mode_label": "Simulation / Mô phỏng",
                "checked": len(results),
                "all_passed": all_passed,
                "results": results,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    if not all_passed:
        sys.exit(1)


def cmd_backup(args: argparse.Namespace) -> None:
    src_db = _resolve_sqlite_path()
    if not src_db.is_file():
        print(f"Không tìm thấy tệp CSDL SQLite tại {src_db}", file=sys.stderr)
        sys.exit(1)
    out_dir = (
        Path(args.output).resolve()
        if args.output
        else (PROJECT_ROOT / "artifacts" / "backups" / f"backup-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}")
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    dst_db = out_dir / "cyberimmune.db"
    with sqlite3.connect(src_db) as src_conn, sqlite3.connect(dst_db) as dst_conn:
        src_conn.backup(dst_conn)
    db_sha = sha256_file(dst_db)
    manifest = {
        "mode_label": "Simulation / Mô phỏng",
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "git_commit": get_git_commit(),
        "source_db": str(src_db),
        "backup_db": str(dst_db),
        "db_sha256": db_sha,
        "config_hashes": compute_config_hashes(),
    }
    (out_dir / "backup_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"status": "backed_up", "backup_dir": str(out_dir), "db_sha256": db_sha}, ensure_ascii=False))


def cmd_restore(args: argparse.Namespace) -> None:
    in_dir = Path(args.input).resolve()
    manifest_path = in_dir / "backup_manifest.json"
    bak_db = in_dir / "cyberimmune.db"
    if not manifest_path.is_file() or not bak_db.is_file():
        print(f"Thiếu backup_manifest.json hoặc cyberimmune.db trong {in_dir}", file=sys.stderr)
        sys.exit(1)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    actual_sha = sha256_file(bak_db)
    if actual_sha != manifest.get("db_sha256"):
        print("SHA-256 của tệp backup không khớp manifest — từ chối khôi phục.", file=sys.stderr)
        sys.exit(1)
    target_db = _resolve_sqlite_path()
    target_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(bak_db) as src_conn, sqlite3.connect(target_db) as dst_conn:
        src_conn.backup(dst_conn)
    print(json.dumps({"status": "restored", "target_db": str(target_db), "db_sha256": actual_sha}, ensure_ascii=False))


def cmd_seed_demo(_args: argparse.Namespace) -> None:
    """Populate a clean demo DB with 1 deterministic seed-42 run, 1 gate-evaluated PPO candidate, and 1 smoke ABC."""
    Base.metadata.create_all(bind=get_engine())
    with get_session_factory()() as db:
        seed_database(db)
        snap = snapshot_active_configs(db)
        demo_run = Run(
            name="Demo Hội đồng Seed 42",
            owner_username="demo_analyst",
            shared=True,
            status=RunStatus.PAUSED.value,
            mode_label="Simulation",
            seed=42,
            scenario="mixed_soc_baseline",
            max_ticks=30,
            current_tick=0,
            episode=1,
            tick_interval_ms=250,
            config_snapshot=snap,
            summary_metrics={},
        )
        db.add(demo_run)
        db.commit()
        db.refresh(demo_run)
        for _ in range(10):
            if run_manager.step_once_sync(db, demo_run) is None:
                break

        job = training_manager.start_job(
            db,
            profile="smoke",
            seed=42,
            use_memory=True,
            total_timesteps=256,
            created_by="demo_analyst",
            run_sync=True,
        )
        abc = run_abc_suite(
            profile_name="smoke",
            seeds_override=[42],
            train_timesteps_override=256,
            eval_episodes_override=2,
        )
        persist_experiment_summary(abc, suite="abc", profile="smoke", created_by="demo_analyst", db=db)

        demo_pareto_exp_id: str | None = None
        exp_root = get_settings().experiments_dir
        if exp_root.is_dir():
            pareto_candidates = sorted(
                [p for p in exp_root.iterdir() if p.is_dir() and p.name.startswith("pareto-research-")],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for cand in pareto_candidates:
                if verify_experiment_artifact(cand, require_v2=True)["passed"]:
                    p_sum = json.loads((cand / "summary.json").read_text(encoding="utf-8"))
                    p_sum.setdefault("artifact_dir", str(cand.resolve()))
                    persist_experiment_summary(
                        p_sum,
                        suite=str(p_sum["suite"]),
                        profile=str(p_sum["profile"]),
                        created_by="demo_analyst",
                        db=db,
                    )
                    demo_pareto_exp_id = str(p_sum["exp_id"])
                    break

        print(
            json.dumps(
                {
                    "status": "demo_seeded",
                    "mode_label": "Simulation / Mô phỏng",
                    "demo_run_id": demo_run.id,
                    "demo_model_id": job.model_id,
                    "demo_abc_exp_id": abc["exp_id"],
                    "demo_pareto_exp_id": demo_pareto_exp_id,
                },
                indent=2,
                ensure_ascii=False,
            )
        )


def cmd_sync_default_configs(_args: argparse.Namespace) -> None:
    """Idempotently upgrade active DB configs to match repository P1-P3 default YAMLs with audit trail."""
    import yaml

    Base.metadata.create_all(bind=get_engine())
    targets = (
        (ConfigKind.NETWORK, CONFIGS_ROOT / "network" / "default.yaml"),
        (ConfigKind.SYSTEM_LAYERS, CONFIGS_ROOT / "layers" / "default.yaml"),
        (ConfigKind.MODEL, CONFIGS_ROOT / "models" / "base.yaml"),
    )
    changes: dict[str, dict[str, Any]] = {}
    with get_session_factory()() as db:
        seed_database(db)
        now = datetime.now(UTC)
        for kind, yaml_path in targets:
            with yaml_path.open("r", encoding="utf-8") as fh:
                raw = yaml.safe_load(fh)
            validated = validate_config_payload(kind, raw)
            canonical, new_sha = canonicalize_payload(validated)
            active = get_active_config(db, kind)
            if active is not None and active.sha256 == new_sha:
                changes[kind.value] = {
                    "action": "unchanged",
                    "version": active.version,
                    "sha256": active.sha256,
                }
                continue
            prev_ver = active.version if active is not None else None
            prev_sha = active.sha256 if active is not None else None
            if active is not None:
                active.status = ConfigStatus.SUPERSEDED.value
            max_ver = db.execute(
                select(func.max(ConfigVersion.version)).where(ConfigVersion.kind == kind.value)
            ).scalar_one()
            next_ver = int(max_ver or 0) + 1
            row = ConfigVersion(
                kind=kind.value,
                version=next_ver,
                status=ConfigStatus.ACTIVE.value,
                payload=validated,
                canonical_json=canonical,
                sha256=new_sha,
                author="system",
                approver="system",
                reason=f"Đồng bộ cấu hình mặc định P1–P3 từ {yaml_path.name}",
                parent_version=prev_ver,
                created_at=now,
                approved_at=now,
                activated_at=now,
            )
            db.add(row)
            db.flush()
            if kind == ConfigKind.NETWORK:
                sync_network_tables_from_config(db, validated)
            record_audit(
                db,
                actor="system",
                action_type="config.sync_defaults",
                resource_type=kind.value,
                resource_id=row.id,
                decision_source=DecisionSource.SYSTEM.value,
                reason=f"Đồng bộ cấu hình mặc định P1–P3 từ {yaml_path.name}",
                before_state={"version": prev_ver, "sha256": prev_sha},
                after_state={"version": next_ver, "sha256": new_sha},
                trace_id=f"sync-defaults-{kind.value}-v{next_ver}",
            )
            changes[kind.value] = {
                "action": "upgraded",
                "from_version": prev_ver,
                "version": next_ver,
                "sha256": new_sha,
            }
        db.commit()
    print(
        json.dumps(
            {"status": "synced", "mode_label": "Simulation / Mô phỏng", "configs": changes},
            indent=2,
            ensure_ascii=False,
        )
    )


def main() -> None:
    if sys.platform == "win32" and not sys.stdout.isatty() and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="cyberimmune-cli", description="CyberImmune CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_seed = sub.add_parser("seed", help="Seed DB idempotently")
    p_seed.set_defaults(func=cmd_seed)

    p_user = sub.add_parser("create-user", help="Create or update a local user securely")
    p_user.add_argument("--username", required=True)
    p_user.add_argument("--role", choices=["viewer", "analyst", "admin"], required=True)
    p_user.add_argument("--password-env", default=None, help="Read password from an env var (for automated setup/tests)")
    p_user.set_defaults(func=cmd_create_user)

    p_train = sub.add_parser("train", help="Run PPO training synchronously")
    p_train.add_argument("--profile", choices=["smoke", "research", "custom"], default="smoke")
    p_train.add_argument("--seed", type=int, default=42)
    p_train.add_argument("--timesteps", type=int, default=None)
    p_train.add_argument("--no-memory", action="store_true")
    p_train.add_argument("--imitate-rank", action="store_true", help="Warm-start PPO from SignalPolicy(ranked=True)")
    p_train.add_argument("--imitate-recover", action="store_true", help="Warm-start PPO from SignalPolicy(ranked=True, recover=True) (P2)")
    p_train.set_defaults(func=cmd_train)

    p_eval = sub.add_parser("eval", help="Run standalone evaluation episodes (e.g. 1000 episodes benchmark)")
    p_eval.add_argument("--episodes", type=int, default=1000)
    p_eval.add_argument("--seed", type=int, default=42)
    p_eval.add_argument("--split", default="test_known_variant")
    p_eval.add_argument("--model-id", default=None)
    p_eval.add_argument("--mask-memory", action="store_true", help="Force masking immune memory during evaluation (e.g. C-off)")
    p_eval.add_argument("--max-ticks", type=int, default=25)
    p_eval.set_defaults(func=cmd_eval)

    p_exp = sub.add_parser("experiment", help="Run thesis experiment suites (abc, arch, forgetting, pareto, p1_p3)")
    p_exp.add_argument("--suite", choices=["abc", "arch", "forgetting", "pareto", "p1_p3"], default="abc")
    p_exp.add_argument("--profile", choices=["smoke", "research"], default="smoke")
    p_exp.add_argument("--timesteps", type=int, default=None)
    p_exp.add_argument("--eval-episodes", type=int, default=None)
    p_exp.set_defaults(func=cmd_experiment)

    p_sync = sub.add_parser("sync-default-configs", help="Idempotently upgrade active DB configs to P1-P3 default YAMLs")
    p_sync.set_defaults(func=cmd_sync_default_configs)

    p_imp = sub.add_parser("import-artifact", help="Verify a v2 experiment artifact directory and import it into DB")
    p_imp.add_argument("--dir", required=True, help="Path to the experiment artifact directory")
    p_imp.add_argument("--created-by", default="cli", help="Actor label recorded on ExperimentRun")
    p_imp.set_defaults(func=cmd_import_artifact)

    p_doc = sub.add_parser("doctor", help="Verify local DB, configs, checkpoints, and storage readiness")
    p_doc.set_defaults(func=cmd_doctor)

    p_ver = sub.add_parser("verify-artifacts", help="Audit experiment artifacts for provenance, overlap, and pairing")
    p_ver.add_argument("--dir", default=None, help="Specific experiment artifact directory to verify")
    p_ver.add_argument("--limit", type=int, default=5, help="Max recent artifacts to audit when --dir is omitted")
    p_ver.add_argument("--require-v2", action="store_true", help="Require cyberimmune-exp-v2 provenance schema")
    p_ver.set_defaults(func=cmd_verify_artifacts)

    p_bak = sub.add_parser("backup", help="Create a verified atomic SQLite backup bundle")
    p_bak.add_argument("--output", default=None)
    p_bak.set_defaults(func=cmd_backup)

    p_res = sub.add_parser("restore", help="Restore SQLite DB from a verified backup bundle")
    p_res.add_argument("--input", required=True)
    p_res.set_defaults(func=cmd_restore)

    p_demo = sub.add_parser("seed-demo", help="Seed deterministic 7-minute defense demo run, candidate, and smoke ABC")
    p_demo.set_defaults(func=cmd_seed_demo)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
