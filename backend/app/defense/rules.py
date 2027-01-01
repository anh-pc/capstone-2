from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.enums import ActionType, Criticality, DecisionSource
from app.memory.bank import MemoryQueryResult
from app.simulation.state import AssetRuntimeState


@dataclass
class BlueProposal:
    asset_id: str
    action: ActionType
    confidence: float
    source: DecisionSource
    reason: str
    memory_influence: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "action": self.action.value,
            "confidence": round(self.confidence, 4),
            "source": self.source.value,
            "reason": self.reason,
            "memory_influence": self.memory_influence,
        }


def propose_rules_action(
    *,
    assets: dict[str, AssetRuntimeState],
    tick: int,
    detection_threshold: float,
    memory_result: MemoryQueryResult | None = None,
    focus_asset_id: str | None = None,
    proactive_restore: bool = False,
) -> BlueProposal:
    """
    Deterministic baseline rule policy (Condition A / fallback when PPO is untrained).
    Uses ONLY observable asset state and memory query results (never hidden ground truth).
    """
    # 1. Recover isolated or restricted assets whose anomaly has subsided
    for asset_id, st in assets.items():
        if (st.is_isolated(tick) or st.is_restricted(tick)) and st.anomaly_score < detection_threshold * 0.5:
            return BlueProposal(
                asset_id=asset_id,
                action=ActionType.RESTORE,
                confidence=0.82,
                source=DecisionSource.RULES,
                reason=f"Điểm bất thường trên {asset_id} ({st.anomaly_score:.2f}) đã giảm dưới ngưỡng an toàn, đề xuất phục hồi.",
            )

    # 2. Pick highest-anomaly asset (prefer focus_asset_id on tie)
    target = max(
        assets.values(),
        key=lambda s: (s.anomaly_score, 1 if s.asset_id == focus_asset_id else 0, s.priv_anomaly),
    )

    # 3. Check verified immune memory match first if available
    # L4 queries the first anomaly leader. A focus/privilege tie-break can choose another asset.
    if (
        memory_result is not None
        and memory_result.enabled
        and memory_result.matches
        and target is max(assets.values(), key=lambda state: state.anomaly_score)
    ):
        top_match = memory_result.matches[0]
        if target.anomaly_score >= detection_threshold * 0.85:
            return BlueProposal(
                asset_id=target.asset_id,
                action=top_match.approved_action,
                confidence=min(0.98, 0.55 + 0.4 * top_match.similarity),
                source=DecisionSource.MEMORY_ASSISTED,
                reason=(
                    f"Khớp bộ nhớ miễn dịch {top_match.memory_id[:8]} "
                    f"(cosine={top_match.similarity:.2f}), đề xuất {top_match.approved_action.value} cho {target.asset_id}."
                ),
                memory_influence=top_match.to_dict(),
            )

    # 4. Pure static rule thresholds (with optional P2 proactive RESTORE on quiet degraded assets)
    score = target.anomaly_score
    if score < detection_threshold:
        if proactive_restore:
            quiet_degraded = [
                st
                for st in assets.values()
                if not st.is_isolated(tick)
                and not st.is_restricted(tick)
                and st.anomaly_score < detection_threshold * 0.5
                and max(st.priv_anomaly, st.error_rate) < 0.15
                and st.health < 0.85
            ]
            if quiet_degraded:
                best = min(quiet_degraded, key=lambda s: (s.health, s.asset_id))
                return BlueProposal(
                    asset_id=best.asset_id,
                    action=ActionType.RESTORE,
                    confidence=0.80,
                    source=DecisionSource.RULES,
                    reason=(
                        f"Tài sản {best.asset_id} đã yên tĩnh nhưng sức khỏe suy giảm "
                        f"({best.health:.2f} < 0.85), chủ động đề xuất RESTORE (P2)."
                    ),
                )
        return BlueProposal(
            asset_id=target.asset_id,
            action=ActionType.MONITOR,
            confidence=round(1.0 - score, 4),
            source=DecisionSource.RULES,
            reason=f"Điểm bất thường tối đa ({score:.2f} trên {target.asset_id}) thấp hơn ngưỡng {detection_threshold:.2f}; tiếp tục theo dõi.",
        )

    if score >= 0.88 and target.criticality != Criticality.CRITICAL:
        action = ActionType.ISOLATE_LOGICAL
        reason = f"Điểm bất thường rất cao ({score:.2f}) trên {target.asset_id}, đề xuất cô lập logic tạm thời."
    elif score >= detection_threshold:
        action = ActionType.RESTRICT_TEMP
        reason = f"Điểm bất thường vượt ngưỡng ({score:.2f} >= {detection_threshold:.2f}) trên {target.asset_id}, đề xuất hạn chế tạm thời."
    else:
        action = ActionType.FLAG
        reason = f"Điểm bất thường cận ngưỡng ({score:.2f}) trên {target.asset_id}, gắn cờ kiểm tra."

    return BlueProposal(
        asset_id=target.asset_id,
        action=action,
        confidence=min(0.95, score),
        source=DecisionSource.RULES,
        reason=reason,
    )
