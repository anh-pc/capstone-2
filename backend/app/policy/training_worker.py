from __future__ import annotations

import logging
import multiprocessing
import time
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session
from stable_baselines3.common.callbacks import BaseCallback

from app.defense.reward import RewardWeights
from app.domain.enums import ConfigKind, ModelStatus, TrainingJobStatus
from app.experiments.metrics import evaluate_policy_on_episodes
from app.layers.schemas import SystemLayersConfig
from app.memory.bank import MemoryBank
from app.persistence.config_service import get_active_config
from app.persistence.db import build_engine
from app.persistence.models import ModelCheckpoint, TrainingJob, utcnow
from app.policy.builder import build_ppo_model
from app.policy.checkpoint import save_checkpoint
from app.policy.model_config import ModelInnerConfig, ModelLayerConfig
from app.policy.promotion import validation_gate
from app.settings import CONFIGS_ROOT, get_settings, scrub_secrets
from app.simulation.env import CyberImmuneEnv
from app.simulation.splits import episode_seed
from app.simulation.topology import NetworkTopologyConfig

logger = logging.getLogger(__name__)


def _load_job_profile(profile: str) -> dict[str, Any]:
    if profile not in ("smoke", "research"):
        return {}
    path = CONFIGS_ROOT / "profiles" / f"{profile}.yaml"
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return dict(data) if isinstance(data, dict) else {}

class _DBProgressCallback(BaseCallback):
    """Updates training_jobs progress in DB and honors cancel_requested cleanly."""

    def __init__(self, job_id: str, session_factory: Any, check_every: int = 128) -> None:
        super().__init__(verbose=0)
        self.job_id = job_id
        self.session_factory = session_factory
        self.check_every = check_every
        self.episodes_completed = 0
        self.model_updates = 0
        self.history: list[dict[str, Any]] = []
        self.rewards: list[float] = []
        self.rollout_complete = False

    def _record_update(self) -> None:
        if not self.rewards or not self.rollout_complete:
            return
        values = self.logger.name_to_value
        point: dict[str, Any] = {
            "steps": int(self.num_timesteps),
            "reward": round(sum(self.rewards) / len(self.rewards), 6),
        }
        for key in ("loss", "value_loss", "entropy_loss", "approx_kl"):
            value = values.get("train/" + key)
            point[key] = round(float(value), 6) if value is not None else None
        self.history.append(point)
        self.rewards.clear()
        self.rollout_complete = False
        self.model_updates += 1

    def _on_rollout_start(self) -> None:
        self._record_update()

    def _on_training_end(self) -> None:
        self._record_update()

    def _on_rollout_end(self) -> None:
        self.rollout_complete = True
        self._flush_progress()

    def _on_step(self) -> bool:
        self.rewards.extend(float(r) for r in self.locals["rewards"])
        dones = self.locals.get("dones")
        if dones is not None and any(bool(d) for d in dones):
            self.episodes_completed += 1
        if self.num_timesteps % self.check_every == 0:
            return self._flush_progress()
        return True

    def _flush_progress(self) -> bool:
        with self.session_factory() as db:
            job = db.get(TrainingJob, self.job_id)
            if job is None:
                return False
            job.current_timesteps = int(self.num_timesteps)
            job.episodes_completed = int(self.episodes_completed)
            job.model_updates = int(self.model_updates)
            job.updated_at = utcnow()
            db.commit()
            if job.cancel_requested:
                return False
        return True


def run_training_job_sync(
    job_id: str,
    database_url: str,
    checkpoints_dir_str: str | None = None,
) -> dict[str, Any]:
    """
    Top-level picklable worker target for Windows spawn multiprocessing (AC19).
    Also callable synchronously from CLI or tests.
    """
    engine = build_engine(database_url)
    from sqlalchemy.orm import sessionmaker

    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    checkpoints_root = Path(checkpoints_dir_str) if checkpoints_dir_str else get_settings().checkpoints_dir

    try:
        with session_factory() as db:
            job = db.get(TrainingJob, job_id)
            if job is None:
                return {"status": "missing"}
            job.status = TrainingJobStatus.RUNNING.value
            job.updated_at = utcnow()
            db.commit()

            net_row = get_active_config(db, ConfigKind.NETWORK)
            sys_row = get_active_config(db, ConfigKind.SYSTEM_LAYERS)
            assert net_row is not None and sys_row is not None
            topo_cfg = NetworkTopologyConfig.model_validate(net_row.payload)
            layers_cfg = SystemLayersConfig.model_validate(sys_row.payload)
            model_cfg = ModelInnerConfig.model_validate(job.model_config_snapshot)
            total_timesteps = int(job.total_timesteps)
            seed = int(job.seed)
            use_memory = bool(job.use_memory)
            profile = str(job.profile)

        prof = _load_job_profile(profile)
        reward_weights = RewardWeights(**prof.get("reward_weights", {}))
        eff_layers = layers_cfg.model_copy(deep=True)
        if "max_ticks" in prof:
            eff_layers.l1_simulation.max_ticks = int(prof["max_ticks"])

        effective_cfg = model_cfg.for_job(seed=seed, total_timesteps=total_timesteps)

        mem_bank = MemoryBank(frozen=False)
        env = CyberImmuneEnv(
            topology_config=topo_cfg,
            layers_config=eff_layers,
            split="train",
            memory_bank=mem_bank,
            mask_memory=(not use_memory),
            reward_weights=reward_weights,
            record_verified_memory=use_memory,
            default_seed=seed,
        )

        cb = _DBProgressCallback(job_id=job_id, session_factory=session_factory)
        model = build_ppo_model(effective_cfg, env, verbose=0)
        t0 = time.perf_counter()
        if effective_cfg.imitate_rank or effective_cfg.imitate_recover:
            from app.policy.imitation import imitate_rank

            imitate_rank(
                model,
                env,
                should_stop=lambda: not cb._flush_progress(),
                recover=bool(effective_cfg.imitate_recover),
            )
            with session_factory() as db:
                job = db.get(TrainingJob, job_id)
                if job is not None and job.cancel_requested:
                    env.close()
                    job.status = TrainingJobStatus.CANCELLED.value
                    job.updated_at = utcnow()
                    db.commit()
                    return {"status": "cancelled"}

        model.learn(total_timesteps=total_timesteps, callback=cb, progress_bar=False)
        train_seconds = round(time.perf_counter() - t0, 3)
        env.close()

        with session_factory() as db:
            job = db.get(TrainingJob, job_id)
            assert job is not None
            if job.cancel_requested:
                job.status = TrainingJobStatus.CANCELLED.value
                job.current_timesteps = int(cb.num_timesteps)
                job.episodes_completed = int(cb.episodes_completed)
                job.model_updates = int(cb.model_updates)
                job.updated_at = utcnow()
                db.commit()
                return {"status": "cancelled"}

        # Freeze memory bank before validation evaluation (AC33)
        mem_bank.frozen = True
        eval_eps = (
            int(prof.get("eval_episodes", 5))
            if profile == "smoke"
            else min(20, int(prof.get("eval_episodes", 20)))
        )
        val_seeds = [episode_seed("validation", 0, i) for i in range(eval_eps)]

        ppo_metrics = evaluate_policy_on_episodes(
            topology_config=topo_cfg,
            layers_config=eff_layers,
            split="validation",
            episode_seeds=val_seeds,
            mode="ppo",
            ppo_model=model,
            memory_bank=mem_bank,
            mask_memory=(not use_memory),
            reward_weights=reward_weights,
        )
        baseline_metrics = evaluate_policy_on_episodes(
            topology_config=topo_cfg,
            layers_config=eff_layers,
            split="validation",
            episode_seeds=val_seeds,
            mode="rules",
            memory_bank=MemoryBank(frozen=True),
            mask_memory=True,
            reward_weights=reward_weights,
        )

        # Evaluate declared validation criteria (AC20)
        gate = validation_gate(ppo_metrics, baseline_metrics)
        passed_validation = gate["passed"]
        validation_summary = {
            **gate,
            "train_seconds": train_seconds,
            "validation_seeds": val_seeds,
            "reward_weights": asdict(reward_weights),
            "memory_items": len(mem_bank.items) if use_memory else 0,
            "ppo": ppo_metrics,
            "baseline_rules": baseline_metrics,
            "learning_curve": cb.history,
        }

        model_id = f"ppo-{profile}-s{seed}-{uuid.uuid4().hex[:8]}"
        meta = save_checkpoint(
            memory_bank=mem_bank if use_memory else None,
            model_id=model_id,
            model=model,
            model_cfg=effective_cfg,
            seed=seed,
            use_memory=use_memory,
            validation_metrics=validation_summary,
            checkpoints_root=checkpoints_root,
        )

        ckpt_status = ModelStatus.VALIDATED.value if passed_validation else ModelStatus.REJECTED_VALIDATION.value

        with session_factory() as db:
            ckpt_row = ModelCheckpoint(
                id=model_id,
                name=f"PPO ({profile}, seed={seed}, mem={'on' if use_memory else 'off'})",
                status=ckpt_status,
                algorithm=effective_cfg.algorithm,
                seed=seed,
                use_memory=use_memory,
                checksum=meta["checksum"],
                feature_schema_hash=meta["feature_schema_hash"],
                obs_signature=meta["obs_signature"],
                action_signature=meta["action_signature"],
                model_config_payload=meta["model_config"],
                library_versions=meta["library_versions"],
                validation_metrics=validation_summary,
            )
            job = db.get(TrainingJob, job_id)
            assert job is not None
            if job.cancel_requested:
                job.status = TrainingJobStatus.CANCELLED.value
                job.updated_at = utcnow()
                db.commit()
                return {"status": "cancelled"}
            db.add(ckpt_row)
            job.status = TrainingJobStatus.COMPLETED.value
            job.current_timesteps = int(cb.num_timesteps)
            job.episodes_completed = int(cb.episodes_completed)
            job.model_updates = int(cb.model_updates)
            job.model_id = model_id
            job.validation_metrics = validation_summary
            job.updated_at = utcnow()
            db.commit()

        return {"status": "completed", "model_id": model_id, "passed_validation": passed_validation}
    except Exception as exc:
        safe_msg = scrub_secrets(str(exc))
        logger.exception("Training job %s failed: %s", job_id, safe_msg)
        with session_factory() as db:
            job = db.get(TrainingJob, job_id)
            if job is not None:
                job.status = TrainingJobStatus.FAILED.value
                job.error_message = safe_msg
                job.updated_at = utcnow()
                db.commit()
        return {"status": "failed", "error": safe_msg}
    finally:
        engine.dispose()


class TrainingManager:
    """Manages single-slot background training process outside the HTTP event loop (AC19)."""

    def __init__(self) -> None:
        self._active_proc: Any = None
        self._active_job_id: str | None = None

    def has_running_job(self, db: Session) -> bool:
        if self._active_proc is not None and not self._active_proc.is_alive():
            exitcode = getattr(self._active_proc, "exitcode", None)
            dead_job_id = self._active_job_id
            self._active_proc = None
            self._active_job_id = None
            if dead_job_id is not None:
                dead_job = db.get(TrainingJob, dead_job_id)
                if dead_job is not None and dead_job.status in (
                    TrainingJobStatus.QUEUED.value,
                    TrainingJobStatus.RUNNING.value,
                ):
                    dead_job.status = TrainingJobStatus.FAILED.value
                    dead_job.error_message = (
                        f"Tiến trình huấn luyện nền kết thúc bất thường (exit code={exitcode})"
                    )
                    dead_job.updated_at = utcnow()
                    db.commit()

        existing = db.execute(
            select(TrainingJob).where(
                TrainingJob.status.in_([TrainingJobStatus.QUEUED.value, TrainingJobStatus.RUNNING.value])
            )
        ).scalars().first()
        return existing is not None or (self._active_proc is not None and self._active_proc.is_alive())

    def start_job(
        self,
        db: Session,
        *,
        profile: str,
        seed: int,
        use_memory: bool,
        total_timesteps: int | None,
        created_by: str,
        model_config_override: dict[str, Any] | None = None,
        imitate_rank: bool | None = None,
        imitate_recover: bool | None = None,
        run_sync: bool = False,
    ) -> TrainingJob:
        if self.has_running_job(db):
            raise RuntimeError("Đang có một tiến trình huấn luyện chạy; hệ thống chỉ cho phép 1 job tại một thời điểm")

        if model_config_override is not None:
            m_cfg = ModelLayerConfig.model_validate(model_config_override).model
        else:
            active_m = get_active_config(db, ConfigKind.MODEL)
            if active_m is None:
                m_cfg = ModelInnerConfig()
            else:
                m_cfg = ModelLayerConfig.model_validate(active_m.payload).model

        if imitate_recover:
            m_cfg = m_cfg.model_copy(update={"imitate_rank": True, "imitate_recover": True})
        elif imitate_recover is False:
            m_cfg = m_cfg.model_copy(update={"imitate_recover": False})
        if imitate_rank is not None:
            m_cfg = m_cfg.model_copy(update={"imitate_rank": bool(imitate_rank)})

        if total_timesteps is not None:
            steps = total_timesteps
        elif profile == "smoke":
            steps = 512
        elif profile == "research":
            steps = int(_load_job_profile("research").get("train_timesteps", m_cfg.total_timesteps))
        else:
            steps = m_cfg.total_timesteps
        job = TrainingJob(
            status=TrainingJobStatus.QUEUED.value,
            profile=profile,
            seed=seed,
            use_memory=use_memory,
            model_config_snapshot=m_cfg.model_dump(mode="json"),
            total_timesteps=steps,
            created_by=created_by,
        )
        db.add(job)
        db.commit()
        db.refresh(job)

        bind: Any = db.get_bind()
        url_obj = bind.engine.url if hasattr(bind, "engine") else bind.url
        db_url = (
            url_obj.render_as_string(hide_password=False)
            if hasattr(url_obj, "render_as_string")
            else str(url_obj)
        )
        ckpt_root = str(get_settings().checkpoints_dir)

        if run_sync:
            run_training_job_sync(job.id, db_url, ckpt_root)
            db.refresh(job)
            return job

        ctx = multiprocessing.get_context("spawn")
        proc = ctx.Process(
            target=run_training_job_sync,
            args=(job.id, db_url, ckpt_root),
            daemon=True,
        )
        proc.start()
        self._active_proc = proc
        self._active_job_id = job.id
        return job

    def cancel_job(self, db: Session, job_id: str) -> TrainingJob | None:
        job = db.get(TrainingJob, job_id)
        if job is None:
            return None
        if job.status in (TrainingJobStatus.QUEUED.value, TrainingJobStatus.RUNNING.value):
            job.cancel_requested = True
            if job.status == TrainingJobStatus.QUEUED.value:
                job.status = TrainingJobStatus.CANCELLED.value
            job.updated_at = utcnow()
            db.commit()
            db.refresh(job)
        return job


training_manager = TrainingManager()


def verify_deterministic_reload(
    model_id: str,
    model_before: Any,
    topology_cfg: NetworkTopologyConfig,
    layers_cfg: SystemLayersConfig,
    checkpoints_root: Path | None = None,
) -> tuple[bool, list[int], list[int]]:
    """Verify reloaded checkpoint produces identical deterministic actions on a fixture observation sequence."""
    from app.policy.checkpoint import load_verified_checkpoint

    env = CyberImmuneEnv(topology_config=topology_cfg, layers_config=layers_cfg, split="validation")
    obs, _ = env.reset(seed=777)
    obs_fixture = [obs.copy()]
    for _ in range(5):
        obs, _, term, trunc, _ = env.step(0)
        obs_fixture.append(obs.copy())
        if term or trunc:
            break
    env.close()

    reloaded, _ = load_verified_checkpoint(
        model_id,
        expected_obs_shape=list(env.observation_space.shape or []),
        expected_action_n=int(getattr(env.action_space, "n", 0)),
        restore_memory=MemoryBank(),
        checkpoints_root=checkpoints_root,
    )
    preds_before = [int(model_before.predict(o, deterministic=True)[0]) for o in obs_fixture]
    preds_after = [int(reloaded.predict(o, deterministic=True)[0]) for o in obs_fixture]
    return preds_before == preds_after, preds_before, preds_after
