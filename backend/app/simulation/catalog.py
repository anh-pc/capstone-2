from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from app.domain.enums import Severity
from app.simulation.state import GroundTruthRecord, SyntheticEvent


@dataclass(frozen=True)
class FamilyProfile:
    family: str
    malicious: bool
    severity: Severity
    event_rate_range: tuple[float, float]
    error_rate_range: tuple[float, float]
    priv_anomaly_range: tuple[float, float]
    health_delta_range: tuple[float, float]
    target_pool: tuple[str, ...]
    description_vi: str


# Range A (train), Range A' (validation), Range B (test_known_variant), Range N (test_novel)
TRAIN_FAMILIES: dict[str, FamilyProfile] = {
    "normal_activity": FamilyProfile(
        family="normal_activity",
        malicious=False,
        severity=Severity.INFO,
        event_rate_range=(0.08, 0.25),
        error_rate_range=(0.0, 0.04),
        priv_anomaly_range=(0.0, 0.05),
        health_delta_range=(0.0, 0.02),
        target_pool=("ws-01", "ws-02", "web-01", "api-01", "file-01", "siem-01"),
        description_vi="Lưu lượng tác vụ hợp lệ bình thường trong mô phỏng",
    ),
    "load_spike": FamilyProfile(
        family="load_spike",
        malicious=False,
        severity=Severity.LOW,
        event_rate_range=(0.65, 0.88),
        error_rate_range=(0.02, 0.12),
        priv_anomaly_range=(0.0, 0.08),
        health_delta_range=(-0.04, 0.0),
        target_pool=("web-01", "api-01", "file-01"),
        description_vi="Tải truy cập hợp lệ tăng đột biến trong giờ cao điểm mô phỏng",
    ),
    "privilege_drift": FamilyProfile(
        family="privilege_drift",
        malicious=True,
        severity=Severity.HIGH,
        event_rate_range=(0.45, 0.72),
        error_rate_range=(0.20, 0.45),
        priv_anomaly_range=(0.72, 0.96),
        health_delta_range=(-0.18, -0.08),
        target_pool=("api-01", "db-01", "ws-01"),
        description_vi="Sai lệch quyền truy cập giả lập vượt chuẩn mô phỏng",
    ),
    "service_degradation": FamilyProfile(
        family="service_degradation",
        malicious=True,
        severity=Severity.MEDIUM,
        event_rate_range=(0.50, 0.80),
        error_rate_range=(0.48, 0.78),
        priv_anomaly_range=(0.15, 0.40),
        health_delta_range=(-0.22, -0.10),
        target_pool=("web-01", "api-01", "file-01"),
        description_vi="Suy giảm chất lượng dịch vụ do bất thường mô phỏng",
    ),
    "repeated_anomaly": FamilyProfile(
        family="repeated_anomaly",
        malicious=True,
        severity=Severity.CRITICAL,
        event_rate_range=(0.75, 0.96),
        error_rate_range=(0.38, 0.68),
        priv_anomaly_range=(0.78, 0.98),
        health_delta_range=(-0.26, -0.14),
        target_pool=("api-01", "db-01", "web-01"),
        description_vi="Chuỗi bất thường lặp lại cường độ cao trong mô phỏng",
    ),
}

NOVEL_FAMILY = FamilyProfile(
    family="novel_burst",
    malicious=True,
    severity=Severity.HIGH,
    event_rate_range=(0.58, 0.92),
    error_rate_range=(0.55, 0.88),
    priv_anomaly_range=(0.52, 0.86),
    health_delta_range=(-0.24, -0.12),
    target_pool=("ws-02", "file-01", "db-01", "api-01"),
    description_vi="Họ biến thể bất thường mới chưa xuất hiện trong tập huấn luyện",
)


def _shift_range(bounds: tuple[float, float], shift: float, lo: float = 0.0, hi: float = 1.0) -> tuple[float, float]:
    a = max(lo, min(hi, bounds[0] + shift))
    b = max(a, min(hi, bounds[1] + shift))
    return (round(a, 4), round(b, 4))


def get_family_profiles_for_split(split: str) -> dict[str, FamilyProfile]:
    """Return family definitions per dataset split without leaking test variants into train."""
    if split == "train":
        return dict(TRAIN_FAMILIES)
    if split == "validation":
        out: dict[str, FamilyProfile] = {}
        for k, p in TRAIN_FAMILIES.items():
            out[k] = FamilyProfile(
                family=p.family,
                malicious=p.malicious,
                severity=p.severity,
                event_rate_range=_shift_range(p.event_rate_range, 0.02),
                error_rate_range=_shift_range(p.error_rate_range, 0.02),
                priv_anomaly_range=_shift_range(p.priv_anomaly_range, -0.02),
                health_delta_range=_shift_range(p.health_delta_range, -0.01, lo=-0.5, hi=0.1),
                target_pool=p.target_pool,
                description_vi=p.description_vi,
            )
        return out
    if split == "test_known_variant":
        out = {}
        for k, p in TRAIN_FAMILIES.items():
            out[k] = FamilyProfile(
                family=p.family,
                malicious=p.malicious,
                severity=p.severity,
                event_rate_range=_shift_range(p.event_rate_range, 0.06),
                error_rate_range=_shift_range(p.error_rate_range, 0.06),
                priv_anomaly_range=_shift_range(p.priv_anomaly_range, -0.05),
                health_delta_range=_shift_range(p.health_delta_range, -0.03, lo=-0.5, hi=0.1),
                target_pool=p.target_pool,
                description_vi=p.description_vi,
            )
        return out
    if split == "adaptation":
        return {
            "normal_activity": TRAIN_FAMILIES["normal_activity"],
            "load_spike": TRAIN_FAMILIES["load_spike"],
            "adaptation_drift": FamilyProfile(
                family="adaptation_drift", malicious=True, severity=Severity.HIGH,
                event_rate_range=(0.32, 0.55), error_rate_range=(0.37, 0.61),
                priv_anomaly_range=(0.68, 0.84), health_delta_range=(-0.18, -0.08),
                target_pool=("api-01", "file-01", "ws-02"),
                description_vi="Sai lệch kết hợp trong giai đoạn học thêm",
            ),
        }
    if split == "test_novel":
        return {
            "normal_activity": TRAIN_FAMILIES["normal_activity"],
            "load_spike": TRAIN_FAMILIES["load_spike"],
            "novel_burst": NOVEL_FAMILY,
        }
    # Default mixed interactive scenario
    combined = dict(TRAIN_FAMILIES)
    combined["novel_burst"] = NOVEL_FAMILY
    return combined


class RedSyntheticGenerator:
    """
    Synthetic Red event emitter (simulation-only).
    Uses deterministic np.random.Generator(seed) and a fixed difficulty ramp by tick.
    Never scans, exploits, or interacts with any real host/network.
    """

    def __init__(
        self,
        seed: int,
        asset_ids: list[str],
        split: str = "mixed",
        max_ticks: int = 60,
        start_malicious_prob: float = 0.28,
        end_malicious_prob: float = 0.62,
    ) -> None:
        self.seed = seed
        self.asset_ids = list(asset_ids)
        self.split = split
        self.max_ticks = max(1, max_ticks)
        self.start_prob = start_malicious_prob
        self.end_prob = end_malicious_prob
        self.rng = np.random.default_rng(seed)
        self.profiles = get_family_profiles_for_split(split)
        self._benign_keys = [k for k, v in self.profiles.items() if not v.malicious]
        self._malicious_keys = [k for k, v in self.profiles.items() if v.malicious]
        self._event_counter = 0
        self._incident_counter = 0

    def sample_tick_events(
        self,
        tick: int,
        episode: int = 1,
        events_per_tick: int = 1,
    ) -> tuple[list[SyntheticEvent], list[GroundTruthRecord]]:
        progress = min(1.0, tick / max(1, self.max_ticks))
        mal_prob = self.start_prob + (self.end_prob - self.start_prob) * progress

        events: list[SyntheticEvent] = []
        truths: list[GroundTruthRecord] = []

        for _ in range(max(1, events_per_tick)):
            self._event_counter += 1
            is_mal = bool(self.rng.random() < mal_prob) and bool(self._malicious_keys)
            keys = self._malicious_keys if is_mal else self._benign_keys
            fam_key = str(keys[int(self.rng.integers(0, len(keys)))])
            profile = self.profiles[fam_key]

            valid_targets = [a for a in profile.target_pool if a in self.asset_ids] or self.asset_ids
            asset_id = str(valid_targets[int(self.rng.integers(0, len(valid_targets)))])

            event_rate = float(self.rng.uniform(*profile.event_rate_range))
            error_rate = float(self.rng.uniform(*profile.error_rate_range))
            priv_anomaly = float(self.rng.uniform(*profile.priv_anomaly_range))
            health_delta = float(self.rng.uniform(*profile.health_delta_range))

            event_id = f"ep{episode}-t{tick}-e{self._event_counter}"
            incident_id: str | None = None
            if profile.malicious:
                self._incident_counter += 1
                incident_id = f"inc-{episode}-{self._incident_counter}"

            # Derive the visible hint only from the observed values.
            obs_hint = "traffic_pattern" if event_rate >= priv_anomaly else "behavioral_signal"
            ev = SyntheticEvent(
                event_id=event_id,
                tick=tick,
                asset_id=asset_id,
                family_hint=obs_hint,
                severity=profile.severity,
                event_rate=round(event_rate, 4),
                error_rate=round(error_rate, 4),
                priv_anomaly=round(priv_anomaly, 4),
                health_delta=round(health_delta, 4),
                summary=f"[Mô phỏng] {asset_id} · tải {event_rate:.2f} · lỗi {error_rate:.2f}",
                attributes={
                    "synthetic_only": True,
                    "signal_channel": obs_hint,
                },
            )
            gt = GroundTruthRecord(
                event_id=event_id,
                tick=tick,
                asset_id=asset_id,
                family=profile.family,
                malicious=profile.malicious,
                incident_id=incident_id,
            )
            events.append(ev)
            truths.append(gt)

        return events, truths

    def catalog_summary(self) -> list[dict[str, Any]]:
        return [
            {
                "family": p.family,
                "malicious": p.malicious,
                "severity": p.severity.value,
                "description_vi": p.description_vi,
            }
            for p in self.profiles.values()
        ]
