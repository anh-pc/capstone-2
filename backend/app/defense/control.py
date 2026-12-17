from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.defense.rules import BlueProposal
from app.domain.enums import ActionType, ControlDecision, Criticality, DecisionSource
from app.layers.schemas import L6ControlConfig
from app.simulation.state import AssetRuntimeState


@dataclass
class ControlOutcome:
    decision: ControlDecision
    risk_score: float
    requires_human_approval: bool
    reason: str
    expected_impact: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision.value,
            "risk_score": round(self.risk_score, 4),
            "requires_human_approval": self.requires_human_approval,
            "reason": self.reason,
            "expected_impact": self.expected_impact,
        }


def compute_action_risk(
    action: ActionType,
    asset: AssetRuntimeState,
    availability_drop: float,
) -> float:
    action_base = {
        ActionType.MONITOR: 0.05,
        ActionType.FLAG: 0.15,
        ActionType.RESTORE: 0.25,
        ActionType.RESTRICT_TEMP: 0.55,
        ActionType.ISOLATE_LOGICAL: 0.90,
    }[action]
    crit_bonus = {
        Criticality.LOW: 0.0,
        Criticality.MEDIUM: 0.10,
        Criticality.HIGH: 0.20,
        Criticality.CRITICAL: 0.35,
    }[asset.criticality]
    return round(min(1.0, action_base + crit_bonus + 0.4 * max(0.0, availability_drop)), 4)


def evaluate_control_policy(
    *,
    proposal: BlueProposal,
    asset: AssetRuntimeState,
    control_config: L6ControlConfig,
    impact: dict[str, Any],
) -> ControlOutcome:
    """
    L6 Control Gate (mandatory, cannot be disabled - AC25):
    - MONITOR and FLAG on non-critical assets are auto-allowed.
    - ANY non-MONITOR action on a CRITICAL asset ALWAYS requires human approval.
    - ISOLATE_LOGICAL ALWAYS requires human approval regardless of policy/memory.
    - Any action whose risk_score >= approval_risk_threshold requires human approval.
    """
    if proposal.action == ActionType.MONITOR:
        return ControlOutcome(
            decision=ControlDecision.ALLOW,
            risk_score=0.05,
            requires_human_approval=False,
            reason="Hành động theo dõi không gây gián đoạn dịch vụ.",
            expected_impact=impact,
        )

    avail_drop = float(impact.get("availability_drop", 0.0))
    risk = compute_action_risk(proposal.action, asset, avail_drop)

    if asset.criticality == Criticality.CRITICAL:
        return ControlOutcome(
            decision=ControlDecision.PENDING_APPROVAL,
            risk_score=max(risk, 0.9),
            requires_human_approval=True,
            reason=f"Tài sản trọng yếu ({asset.asset_id}) bắt buộc chờ người vận hành phê duyệt mọi can thiệp.",
            expected_impact=impact,
        )

    if proposal.action == ActionType.ISOLATE_LOGICAL:
        return ControlOutcome(
            decision=ControlDecision.PENDING_APPROVAL,
            risk_score=max(risk, 0.85),
            requires_human_approval=True,
            reason=f"Hành động cô lập logic trên {asset.asset_id} có rủi ro gián đoạn cao, bắt buộc phê duyệt.",
            expected_impact=impact,
        )

    if risk >= control_config.approval_risk_threshold:
        return ControlOutcome(
            decision=ControlDecision.PENDING_APPROVAL,
            risk_score=risk,
            requires_human_approval=True,
            reason=(
                f"Điểm rủi ro ({risk:.2f}) >= ngưỡng phê duyệt ({control_config.approval_risk_threshold:.2f}) "
                f"cho {proposal.action.value} trên {asset.asset_id}."
            ),
            expected_impact=impact,
        )

    return ControlOutcome(
        decision=ControlDecision.ALLOW,
        risk_score=risk,
        requires_human_approval=False,
        reason=f"Hành động {proposal.action.value} trên {asset.asset_id} nằm dưới ngưỡng rủi ro ({risk:.2f} < {control_config.approval_risk_threshold:.2f}).",
        expected_impact=impact,
    )


class SimulatedApprover:
    """
    Deterministic simulated approver used ONLY in offline training & benchmarks (AC26).
    Clearly separated from human approvals via DecisionSource.SIMULATED_APPROVER.
    """

    def __init__(self, anomaly_threshold: float = 0.62, delay_ticks: int = 1) -> None:
        self.anomaly_threshold = anomaly_threshold
        self.delay_ticks = max(0, delay_ticks)
        self.decision_source = DecisionSource.SIMULATED_APPROVER

    def decide(self, asset: AssetRuntimeState, action: ActionType) -> tuple[bool, str]:
        if action == ActionType.RESTORE:
            return True, "SimulatedApprover chấp thuận phục hồi dịch vụ."
        if asset.anomaly_score >= self.anomaly_threshold:
            return (
                True,
                f"SimulatedApprover chấp thuận {action.value} vì anomaly_score={asset.anomaly_score:.2f} >= {self.anomaly_threshold:.2f}.",
            )
        return (
            False,
            f"SimulatedApprover từ chối {action.value} vì anomaly_score={asset.anomaly_score:.2f} < {self.anomaly_threshold:.2f}.",
        )
