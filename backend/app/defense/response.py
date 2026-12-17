from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.enums import ActionType
from app.layers.schemas import L7ResponseConfig
from app.simulation.state import AssetRuntimeState


@dataclass
class ResponseResult:
    executed: bool
    action: ActionType
    asset_id: str
    skipped_reason: str | None
    before_status: dict[str, Any]
    after_status: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "executed": self.executed,
            "action": self.action.value,
            "asset_id": self.asset_id,
            "skipped_reason": self.skipped_reason,
            "before_status": self.before_status,
            "after_status": self.after_status,
        }


def execute_simulated_response(
    *,
    asset: AssetRuntimeState,
    action: ActionType,
    tick: int,
    config: L7ResponseConfig,
) -> ResponseResult:
    """
    L7 Simulation Response: applies enum action ONLY to simulated AssetRuntimeState.
    Respects isolation_duration_ticks and cooldown_ticks. Increments asset.version on state mutations.
    """
    before = asset.public_snapshot(tick)

    if action == ActionType.MONITOR:
        asset.monitored = True
        return ResponseResult(
            executed=True,
            action=action,
            asset_id=asset.asset_id,
            skipped_reason=None,
            before_status=before,
            after_status=asset.public_snapshot(tick),
        )

    if action in (ActionType.RESTRICT_TEMP, ActionType.ISOLATE_LOGICAL) and asset.in_cooldown(tick):
        return ResponseResult(
            executed=False,
            action=action,
            asset_id=asset.asset_id,
            skipped_reason=f"Tài sản {asset.asset_id} đang trong thời gian cooldown đến tick {asset.cooldown_until}",
            before_status=before,
            after_status=before,
        )

    if action == ActionType.FLAG:
        asset.flagged = True
        asset.version += 1
    elif action == ActionType.RESTRICT_TEMP:
        restrict_dur = max(1, config.isolation_duration_ticks // 2)
        asset.restricted_until = max(asset.restricted_until, tick + restrict_dur)
        asset.cooldown_until = tick + config.cooldown_ticks
        asset.flagged = True
        asset.version += 1
    elif action == ActionType.ISOLATE_LOGICAL:
        asset.isolated_until = max(asset.isolated_until, tick + config.isolation_duration_ticks)
        asset.cooldown_until = tick + config.cooldown_ticks
        asset.flagged = True
        asset.version += 1
    elif action == ActionType.RESTORE:
        asset.isolated_until = -1
        asset.restricted_until = -1
        asset.flagged = False
        asset.health = min(1.0, asset.health + 0.35)
        asset.error_rate = max(0.01, asset.error_rate * 0.4)
        asset.priv_anomaly = max(0.0, asset.priv_anomaly * 0.4)
        asset.version += 1

    return ResponseResult(
        executed=True,
        action=action,
        asset_id=asset.asset_id,
        skipped_reason=None,
        before_status=before,
        after_status=asset.public_snapshot(tick),
    )
