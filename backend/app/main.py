from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select, text, update

from app.ai.service import AIService
from app.api.errors import register_exception_handlers
from app.api.routers import (
    ai_router,
    approvals_memories,
    assets_topology,
    auth,
    configurations,
    experiments_audit_exports,
    models_training,
    runs_events,
    ws,
)
from app.domain.enums import ModelStatus, RunStatus, TrainingJobStatus
from app.persistence.db import Base, get_engine, get_session_factory
from app.persistence.models import ModelCheckpoint, Run, TrainingJob, utcnow
from app.persistence.seed import seed_database
from app.policy.promotion import (
    DEFAULT_PROMOTION_CRITERIA,
    eligible_for_simulation,
    get_active_model,
)
from app.settings import PROJECT_ROOT, configure_logging, get_settings


def create_app() -> FastAPI:
    configure_logging()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        Base.metadata.create_all(bind=get_engine())
        with get_session_factory()() as db:
            seed_database(db)
            now = utcnow()
            db.execute(
                update(TrainingJob)
                .where(
                    TrainingJob.status.in_(
                        [TrainingJobStatus.QUEUED.value, TrainingJobStatus.RUNNING.value]
                    )
                )
                .values(
                    status=TrainingJobStatus.FAILED.value,
                    error_message="Bị gián đoạn do khởi động lại backend",
                    updated_at=now,
                )
                .execution_options(synchronize_session=False)
            )
            db.execute(
                update(Run)
                .where(Run.status == RunStatus.RUNNING.value)
                .values(status=RunStatus.PAUSED.value, updated_at=now)
                .execution_options(synchronize_session=False)
            )
            db.commit()
        yield

    app = FastAPI(
        title="CyberImmune API",
        version="0.1.0",
        description=(
            "CyberImmune – Hệ thống phòng thủ mạng thích nghi sử dụng bộ nhớ miễn dịch và học tăng cường "
            "trong môi trường mô phỏng (Simulation)."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1:8000",
            "http://localhost:8000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def trace_id_middleware(request: Request, call_next: Any) -> Any:
        trace_id = request.headers.get("X-Trace-Id") or str(uuid.uuid4())
        request.state.trace_id = trace_id
        response = await call_next(request)
        response.headers["X-Trace-Id"] = trace_id
        return response

    register_exception_handlers(app)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "cyberimmune-backend",
            "mode_label": "Simulation",
        }

    @app.get("/ready", tags=["health"])
    def ready() -> JSONResponse:
        settings = get_settings()
        db_ok = False
        active_model_status = "Chưa huấn luyện"
        ai_status: dict[str, Any] = {}
        active_m: ModelCheckpoint | None = None
        validated_cnt = 0
        rejected_cnt = 0
        runs_cnt = 0
        try:
            with get_session_factory()() as db:
                db.execute(text("SELECT 1"))
                db_ok = True
                active_m = get_active_model(db)
                if active_m is not None:
                    active_model_status = f"Đã huấn luyện ({active_m.id})"
                validated_cnt = int(
                    db.execute(
                        select(func.count(ModelCheckpoint.id)).where(
                            ModelCheckpoint.status == ModelStatus.VALIDATED.value
                        )
                    ).scalar_one()
                )
                rejected_cnt = int(
                    db.execute(
                        select(func.count(ModelCheckpoint.id)).where(
                            ModelCheckpoint.status == ModelStatus.REJECTED_VALIDATION.value
                        )
                    ).scalar_one()
                )
                runs_cnt = int(db.execute(select(func.count(Run.id))).scalar_one())
                ai_status = AIService().get_status(db)
        except Exception:
            db_ok = False

        def _dir_writable(path: Any) -> bool:
            try:
                path.mkdir(parents=True, exist_ok=True)
                probe = path / ".ready_probe"
                probe.write_text("ok", encoding="utf-8")
                probe.unlink(missing_ok=True)
                return True
            except Exception:
                return False

        ckpt_dir_ok = _dir_writable(settings.checkpoints_dir)
        exp_dir_ok = _dir_writable(settings.experiments_dir)
        active_on_disk = bool(
            active_m is not None and (settings.checkpoints_dir / active_m.id / "model.zip").is_file()
        )
        data_warnings: list[str] = []
        if db_ok and runs_cnt == 0:
            data_warnings.append("Chưa có phiên mô phỏng nào trong CSDL.")
        if db_ok and active_m is None:
            data_warnings.append("Chưa kích hoạt checkpoint PPO — hệ thống đang dùng baseline luật an toàn.")
        if db_ok and active_m is not None and not active_on_disk:
            data_warnings.append(f"Checkpoint ACTIVE {active_m.id} thiếu tệp model.zip trên đĩa.")
        if not ckpt_dir_ok or not exp_dir_ok:
            data_warnings.append("Thư mục lưu checkpoint hoặc artifact không ghi được.")

        body = {
            "ready": db_ok and ckpt_dir_ok and exp_dir_ok,
            "database": "connected" if db_ok else "error",
            "mode_label": "Simulation",
            "model_status": active_model_status,
            "ai_status": ai_status,
            "storage": {
                "checkpoints_dir_ok": ckpt_dir_ok,
                "experiments_dir_ok": exp_dir_ok,
            },
            "gate_state": {
                "criteria": dict(DEFAULT_PROMOTION_CRITERIA),
                "active_model_id": active_m.id if active_m is not None else None,
                "active_model_eligible": eligible_for_simulation(active_m),
                "active_checkpoint_on_disk": active_on_disk,
                "validated_candidates": validated_cnt,
                "rejected_candidates": rejected_cnt,
            },
            "data_warnings": data_warnings,
            "app_env": settings.app_env,
        }
        return JSONResponse(status_code=200 if body["ready"] else 503, content=body)

    # REST /api/v1 routers (AC27)
    api_prefix = "/api/v1"
    app.include_router(auth.router, prefix=api_prefix)
    app.include_router(assets_topology.router, prefix=api_prefix)
    app.include_router(configurations.router, prefix=api_prefix)
    app.include_router(runs_events.router, prefix=api_prefix)
    app.include_router(approvals_memories.router, prefix=api_prefix)
    app.include_router(models_training.router, prefix=api_prefix)
    app.include_router(ai_router.router, prefix=api_prefix)
    app.include_router(experiments_audit_exports.router, prefix=api_prefix)
    app.include_router(ws.router)

    # Serve production frontend bundle at / when built (single-port 8000 design)
    frontend_dist = PROJECT_ROOT / "frontend" / "dist"
    if frontend_dist.exists() and (frontend_dist / "index.html").exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> FileResponse:
            candidate = (frontend_dist / full_path).resolve()
            if (
                full_path
                and candidate.exists()
                and candidate.is_file()
                and str(candidate).startswith(str(frontend_dist.resolve()))
            ):
                return FileResponse(str(candidate))
            return FileResponse(str(frontend_dist / "index.html"))

    return app


app = create_app()
