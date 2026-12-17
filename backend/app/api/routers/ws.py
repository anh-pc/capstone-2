from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.api.security import ws_ticket_store
from app.domain.enums import Role
from app.persistence.db import get_session_factory
from app.persistence.models import Run, StepRecord
from app.simulation.run_manager import run_manager

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/runs/{run_id}")
async def ws_run_stream(websocket: WebSocket, run_id: str, ticket: str = "", after_seq: int = 0) -> None:
    """
    Protected WebSocket stream per run (AC04, AC28):
    - Requires a valid single-use ticket from POST /api/v1/auth/ws-ticket.
    - Verifies run visibility according to RBAC.
    - Backfills missed events with seq > after_seq and streams live events with monotonic seq.
    """
    auth_info = ws_ticket_store.consume(ticket) if ticket else None
    if auth_info is None:
        await websocket.close(code=4401, reason="Unauthorized or expired WebSocket ticket")
        return

    username, role = auth_info
    with get_session_factory()() as db:
        run = db.get(Run, run_id)
        if run is None:
            await websocket.close(code=4404, reason="Run not found")
            return
        can_view = (
            role == Role.ADMIN.value
            or (role == Role.ANALYST.value and (run.owner_username == username or bool(run.shared)))
            or (role == Role.VIEWER.value and bool(run.shared))
        )
        if not can_view:
            await websocket.close(code=4403, reason="Forbidden")
            return
        missed = (
            db.execute(
                select(StepRecord)
                .where(StepRecord.run_id == run_id, StepRecord.seq > after_seq)
                .order_by(StepRecord.seq.asc())
                .limit(200)
            )
            .scalars()
            .all()
        )
        run_status = run.status

    await websocket.accept()
    await run_manager.hub.subscribe(run_id, websocket)
    try:
        await websocket.send_json({"type": "connected", "run_id": run_id, "status": run_status})
        for rec in missed:
            await websocket.send_json(
                {
                    "type": "step",
                    "run_id": run_id,
                    "seq": rec.seq,
                    "step": {
                        "id": rec.id,
                        "run_id": rec.run_id,
                        "episode": rec.episode,
                        "tick": rec.tick,
                        "seq": rec.seq,
                        "event_id": rec.event_id,
                        "trace_id": rec.trace_id,
                        "severity": rec.severity,
                        "family": rec.family,
                        "asset_id": rec.asset_id,
                        "payload": rec.payload,
                        "created_at": rec.created_at.isoformat(),
                    },
                }
            )
        while True:
            # Keep connection alive; accept ping messages from client
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        run_manager.hub.unsubscribe(run_id, websocket)
