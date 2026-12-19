from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.enums import ACTION_COST, ActionType


@dataclass(frozen=True)
class RewardWeights:
    w_protect: float = 2.5
    w_miss: float = 2.0
    w_fp: float = 0.9
    w_disrupt: float = 1.8
    w_cost: float = 0.2
    clip_min: float = -10.0
    clip_max: float = 10.0
    cooldown_penalty: float = 0.0
    w_unresolved: float = 0.0
    w_early_loss: float = 0.0


@dataclass
class RewardBreakdown:
    protect: float
    miss: float
    false_positive: float
    disruption: float
    action_cost: float
    raw_total: float
    clipped_total: float
    unresolved: float
    early_loss: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "protect": round(self.protect, 4),
            "miss": round(self.miss, 4),
            "unresolved": round(self.unresolved, 4),
            "early_loss": round(self.early_loss, 4),
            "false_positive": round(self.false_positive, 4),
            "disruption": round(self.disruption, 4),
            "action_cost": round(self.action_cost, 4),
            "raw_total": round(self.raw_total, 4),
            "clipped_total": round(self.clipped_total, 4),
        }


def compute_step_reward(
    *,
    contained_incidents: int,
    escalations: int,
    actions_on_benign: int,
    availability: float,
    executed_actions: list[ActionType],
    invalid_slot_penalty: float = 0.0,
    cooldown_skipped: bool = False,
    unresolved_at_end: int = 0,
    lost_horizon_fraction: float = 0.0,
    weights: RewardWeights | None = None,
) -> RewardBreakdown:
    """
    Decomposed step reward formula (AC16):
      r = w_protect * contained_incidents
        - w_miss * escalations
        - w_unresolved * unresolved_at_end
        - w_early_loss * lost_horizon_fraction
        - cooldown_penalty * cooldown_skipped
        - w_fp * actions_on_benign
        - w_disrupt * (1 - availability)
        - w_cost * sum(action_cost)
        - invalid_slot_penalty
      clipped to [clip_min, clip_max] = [-10.0, 10.0].
    """
    w = weights or RewardWeights()
    protect_term = w.w_protect * float(contained_incidents)
    miss_term = -w.w_miss * float(escalations)
    fp_term = -w.w_fp * float(actions_on_benign)
    disrupt_term = -w.w_disrupt * float(max(0.0, 1.0 - availability))
    cost_sum = sum(ACTION_COST.get(a, 0.0) for a in executed_actions)
    cost_term = -w.w_cost * cost_sum - float(invalid_slot_penalty)

    if cooldown_skipped:
        cost_term -= w.cooldown_penalty
    unresolved = -w.w_unresolved * unresolved_at_end
    early_loss = -w.w_early_loss * lost_horizon_fraction
    raw_total = protect_term + miss_term + fp_term + disrupt_term + cost_term + unresolved + early_loss
    clipped_total = max(w.clip_min, min(w.clip_max, raw_total))
    return RewardBreakdown(
        protect=protect_term,
        miss=miss_term,
        unresolved=unresolved,
        early_loss=early_loss,
        false_positive=fp_term,
        disruption=disrupt_term,
        action_cost=cost_term,
        raw_total=raw_total,
        clipped_total=clipped_total,
    )
