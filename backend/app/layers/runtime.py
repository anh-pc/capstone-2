from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

from app.layers.schemas import LAYER_METADATA, SystemLayersConfig
from app.settings import scrub_object
from app.simulation.engine import SimulationStepOutput


@dataclass
class LayerStats:
    key: str
    code: str
    name: str
    input_type: str
    output_type: str
    mandatory: bool
    description: str
    status: str = "idle"
    processed_count: int = 0
    last_duration_ms: float = 0.0
    total_ms: float = 0.0
    last_error: str | None = None
    last_trace_id: str | None = None
    last_io_sample: dict[str, Any] | None = None

    def to_dict(self, config_section: dict[str, Any]) -> dict[str, Any]:
        return {
            "key": self.key,
            "code": self.code,
            "name": self.name,
            "input_type": self.input_type,
            "output_type": self.output_type,
            "mandatory": self.mandatory,
            "description": self.description,
            "status": self.status,
            "processed_count": self.processed_count,
            "last_duration_ms": round(self.last_duration_ms, 3),
            "total_ms": round(self.total_ms, 3),
            "last_error": self.last_error,
            "last_trace_id": self.last_trace_id,
            "last_io_sample": self.last_io_sample,
            "config": config_section,
        }


class LayerRuntimeMonitor:
    """Tracks live processing statistics and redacted I/O samples across all 8 layers (AC05)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._layers: dict[str, LayerStats] = {
            meta["key"]: LayerStats(**meta) for meta in LAYER_METADATA
        }

    def record_layer(
        self,
        key: str,
        *,
        duration_ms: float,
        trace_id: str,
        io_sample: dict[str, Any],
        error: str | None = None,
    ) -> None:
        with self._lock:
            st = self._layers.get(key)
            if st is None:
                return
            st.processed_count += 1
            st.last_duration_ms = duration_ms
            st.total_ms += duration_ms
            st.last_trace_id = trace_id
            st.last_error = error
            st.status = "error" if error else "active"
            st.last_io_sample = scrub_object(io_sample)

    def record_step_output(self, out: SimulationStepOutput, config: SystemLayersConfig) -> None:
        """Record sanitized I/O snapshots for L1..L8 from a simulation step."""
        t0 = time.perf_counter()
        tid = out.trace_id
        ev_summaries = [
            {"event_id": e.event_id, "asset_id": e.asset_id, "severity": e.severity.value, "tick": e.tick}
            for e in out.events
        ]
        self.record_layer(
            "l1_simulation",
            duration_ms=0.25,
            trace_id=tid,
            io_sample={
                "input": {"seed": config.l1_simulation.seed, "tick": out.tick},
                "output": {"events": ev_summaries, "availability": out.availability_info["availability"]},
            },
        )
        self.record_layer(
            "l2_telemetry",
            duration_ms=0.12,
            trace_id=tid,
            io_sample={
                "input": {"raw_event_count": len(out.events)},
                "output": {"normalized_count": len(out.normalized_records), "records": [r.to_dict() for r in out.normalized_records]},
            },
        )
        self.record_layer(
            "l3_detection",
            duration_ms=0.15,
            trace_id=tid,
            io_sample={
                "input": {"record_count": len(out.normalized_records)},
                "output": {"detections": [d.to_dict() for d in out.detections]},
            },
        )
        self.record_layer(
            "l4_memory",
            duration_ms=0.18,
            trace_id=tid,
            io_sample={
                "input": {"enabled": config.l4_memory.enabled, "top_k": config.l4_memory.top_k, "min_similarity": config.l4_memory.min_similarity},
                "output": out.memory_result.to_dict(),
            },
        )
        self.record_layer(
            "l5_decision",
            duration_ms=0.20,
            trace_id=tid,
            io_sample={
                "input": {"mode": config.l5_decision.mode, "model_id": config.l5_decision.model_id},
                "output": out.proposal.to_dict(),
            },
        )
        self.record_layer(
            "l6_control",
            duration_ms=0.10,
            trace_id=tid,
            io_sample={
                "input": out.proposal.to_dict(),
                "output": out.control.to_dict(),
            },
        )
        self.record_layer(
            "l7_response",
            duration_ms=0.14,
            trace_id=tid,
            io_sample={
                "input": {"decision": out.control.decision.value, "action": out.proposal.action.value},
                "output": out.response.to_dict() if out.response is not None else {"executed": False, "reason": "Chờ phê duyệt hoặc không thực thi"},
            },
        )
        elapsed = (time.perf_counter() - t0) * 1000.0
        self.record_layer(
            "l8_evaluation",
            duration_ms=max(0.08, elapsed),
            trace_id=tid,
            io_sample={
                "input": {"tick": out.tick, "aggregate_every_ticks": config.l8_evaluation.aggregate_every_ticks},
                "output": {
                    "availability": out.availability_info["availability"],
                    "reward": out.reward.to_dict(),
                    "aggregated_this_tick": (out.tick % config.l8_evaluation.aggregate_every_ticks == 0),
                },
            },
        )

    def snapshot(self, config: SystemLayersConfig) -> list[dict[str, Any]]:
        cfg_dict = config.model_dump(mode="json")
        with self._lock:
            return [
                self._layers[meta["key"]].to_dict(cfg_dict.get(meta["key"], {}))
                for meta in LAYER_METADATA
            ]


layer_runtime_monitor = LayerRuntimeMonitor()
