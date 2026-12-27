import numpy as np

from app.domain.enums import ACTION_ORDER, ActionType

_ACTION_INDEX: dict[ActionType, int] = {act: idx for idx, act in enumerate(ACTION_ORDER)}
_RESTRICT_COL: int = 1 + _ACTION_INDEX[ActionType.RESTRICT_TEMP]


class SignalPolicy:
    """Observable telemetry only. Calibrated for the synthetic environment."""

    def __init__(
        self,
        *,
        retry: bool = False,
        ranked: bool = False,
        recover: bool = False,
        idle: bool = False,
        selective: bool = False,
    ):
        self.retry = retry
        self.ranked = ranked or recover or idle
        self.recover = recover
        self.idle = idle
        self.selective = selective

    def predict(self, obs: np.ndarray, deterministic: bool = True) -> tuple[int, None]:
        slots = obs[:72].reshape(8, 9)
        live = slots[:, 8] == 1
        restricted = slots[:, 5] == 1
        free = live & ~restricted & (slots[:, 6] == 0)
        strength = np.maximum(slots[:, 2], slots[:, 3])
        risk = strength + 0.25 * slots[:, 0]
        focus = int(np.argmax(slots[:, 0]))
        memory = obs[74:]
        threshold = np.full(8, 0.45)
        if (
            memory[21] == 1
            and memory[18] == 1
            and memory[0] >= 0.90
            and np.count_nonzero(slots[:, 0] == slots[focus, 0]) == 1
        ):
            # Require agreement from distinct retrieved records for earlier action.
            records = memory[:18].reshape(3, 6)
            hits = (memory[18:21] == 1) & (records[:, 0] >= 0.90)
            restrict = records[:, _RESTRICT_COL] == 1
            if not self.selective or (hits.sum() >= 2 and restrict[hits].all()):
                threshold[focus] = 0.30
        urgent = free & (strength >= threshold)
        stable = live & restricted & (slots[:, 6] == 0) & (strength < 0.40)
        if self.ranked:
            risk = slots[:, 0]
            urgent = free & (strength >= 0.15) & ((risk >= 0.39) | (strength >= threshold))
        if self.recover or (self.idle and not stable.any()):
            # Repair residual damage after restrictions expire, only on quiet assets.
            quiet = free & (strength < 0.15) & (slots[:, 0] < 0.30)
            stable |= quiet & (slots[:, 4] < 0.85)
        if urgent.any():
            target = int(np.argmax(np.where(urgent, risk, -1)))
            action = ActionType.RESTRICT_TEMP
        elif (
            self.retry and (live & restricted & (slots[:, 6] == 0) & (strength >= threshold)).any()
        ):
            candidates = live & restricted & (slots[:, 6] == 0) & (strength >= threshold)
            target = int(np.argmax(np.where(candidates, risk, -1)))
            action = ActionType.RESTRICT_TEMP
        elif stable.any():
            priority = slots[:, 4] if self.recover else risk
            target = int(np.argmin(np.where(stable, priority, np.inf)))
            action = ActionType.RESTORE
        else:
            target = int(np.argmax(np.where(live, risk, -1)))
            action = ActionType.MONITOR
        return target * len(ACTION_ORDER) + _ACTION_INDEX[action], None
