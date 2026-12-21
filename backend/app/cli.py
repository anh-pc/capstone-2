from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import os
import sys

from sqlalchemy import select

from app.api.security import hash_password
from app.domain.enums import Role
from app.experiments.metrics import evaluate_policy_on_episodes
from app.experiments.runner import (
    persist_experiment_summary,
    run_abc_suite,
    run_arch_suite,
    run_forgetting_suite,
)
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MemoryBank
from app.persistence.db import Base, get_engine, get_session_factory
from app.persistence.models import ModelCheckpoint, User
from app.persistence.seed import seed_database
from app.policy.training_worker import training_manager
from app.settings import CONFIGS_ROOT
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
    elif args.suite == "arch":
        res = run_arch_suite(
            profile_name=args.profile,
            train_timesteps_override=args.timesteps,
            eval_episodes_override=args.eval_episodes,
        )
    else:
        res = run_forgetting_suite(
            profile_name=args.profile,
            train_timesteps_override=args.timesteps,
        )
    persist_experiment_summary(res, suite=args.suite, profile=args.profile, created_by="cli")
    print(json.dumps(res, indent=2, ensure_ascii=False))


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
    p_train.set_defaults(func=cmd_train)

    p_eval = sub.add_parser("eval", help="Run standalone evaluation episodes (e.g. 1000 episodes benchmark)")
    p_eval.add_argument("--episodes", type=int, default=1000)
    p_eval.add_argument("--seed", type=int, default=42)
    p_eval.add_argument("--split", default="test_known_variant")
    p_eval.add_argument("--model-id", default=None)
    p_eval.add_argument("--mask-memory", action="store_true", help="Force masking immune memory during evaluation (e.g. C-off)")
    p_eval.add_argument("--max-ticks", type=int, default=25)
    p_eval.set_defaults(func=cmd_eval)

    p_exp = sub.add_parser("experiment", help="Run thesis experiment suites (abc, arch, forgetting)")
    p_exp.add_argument("--suite", choices=["abc", "arch", "forgetting"], default="abc")
    p_exp.add_argument("--profile", choices=["smoke", "research"], default="smoke")
    p_exp.add_argument("--timesteps", type=int, default=None)
    p_exp.add_argument("--eval-episodes", type=int, default=None)
    p_exp.set_defaults(func=cmd_experiment)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
