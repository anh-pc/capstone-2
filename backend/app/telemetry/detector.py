from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

from app.layers.schemas import L3DetectionConfig
from app.telemetry.collector import NormalizedRecord


@dataclass
class DetectionScore:
    event_id: str
    asset_id: str
    anomaly_score: float
    baseline_ewma: float
    is_alert: bool
    threshold: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "asset_id": self.asset_id,
            "anomaly_score": round(self.anomaly_score, 4),
            "baseline_ewma": round(self.baseline_ewma, 4),
            "is_alert": self.is_alert,
            "threshold": self.threshold,
        }


class AnomalyDetector:
    """L3: Rolling window EWMA + deviation anomaly scorer."""

    def __init__(self, config: L3DetectionConfig) -> None:
        self.config = config
        self._history: dict[str, deque[float]] = {}
        self._ewma: dict[str, float] = {}

    def reset(self) -> None:
        self._history.clear()
        self._ewma.clear()

    def score(self, records: list[NormalizedRecord]) -> list[DetectionScore]:
        results: list[DetectionScore] = []
        alpha = 2.0 / (self.config.window_size + 1.0)

        for rec in records:
            # Composite raw signal (weighted heavily on priv_anomaly and error_rate;
            # benign load spikes have high event_rate but low priv_anomaly & low error_rate)
            raw_signal = (
                0.50 * rec.priv_anomaly
                + 0.35 * rec.error_rate
                + 0.15 * rec.event_rate
            )
            hist = self._history.setdefault(rec.asset_id, deque(maxlen=self.config.window_size))
            prev_ewma = self._ewma.get(rec.asset_id, 0.12)

            if not self.config.enabled:
                score_val = max(0.0, min(1.0, raw_signal))
            else:
                deviation = max(0.0, raw_signal - prev_ewma)
                # Blend absolute signal with deviation relative to rolling window
                window_mean = sum(hist) / len(hist) if hist else 0.12
                dev_window = max(0.0, raw_signal - window_mean)
                score_val = max(0.0, min(1.0, 0.70 * raw_signal + 0.15 * deviation + 0.15 * dev_window))

            hist.append(raw_signal)
            self._ewma[rec.asset_id] = alpha * raw_signal + (1.0 - alpha) * prev_ewma

            is_alert = score_val >= self.config.threshold
            results.append(
                DetectionScore(
                    event_id=rec.event_id,
                    asset_id=rec.asset_id,
                    anomaly_score=round(score_val, 4),
                    baseline_ewma=round(prev_ewma, 4),
                    is_alert=is_alert,
                    threshold=self.config.threshold,
                )
            )
        return results
