from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class L1SimulationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: Literal[True] = Field(
        default=True,
        description="Lớp L1 Mô phỏng bắt buộc luôn bật",
    )
    seed: int = Field(default=42, ge=0, le=2_147_483_647, description="Seed sinh sự kiện giả lập (đơn vị: số nguyên)")
    max_ticks: int = Field(default=60, ge=5, le=1000, description="Số tick tối đa mỗi episode (đơn vị: tick)")
    profile: Literal["demo", "smoke", "research"] = Field(
        default="demo",
        description="Hồ sơ chạy mô phỏng (demo/smoke/research)",
    )
    scenario: str = Field(
        default="mixed_soc_baseline",
        min_length=1,
        max_length=64,
        description="Tên kịch bản sự kiện tổng hợp",
    )


class L2TelemetryConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(default=True, description="Bật/tắt bộ lọc loại trùng thu thập telemetry")
    batch_size: int = Field(default=4, ge=1, le=32, description="Kích thước lô bản ghi xử lý mỗi nhịp (đơn vị: sự kiện)")
    dedup_window_ticks: int = Field(
        default=2,
        ge=0,
        le=20,
        description="Cửa sổ loại trùng sự kiện cùng loại trên cùng tài sản (đơn vị: tick)",
    )


class L3DetectionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(default=True, description="Bật/tắt tính điểm bất thường trượt")
    window_size: int = Field(default=5, ge=2, le=50, description="Kích thước cửa sổ trượt EWMA/z-score (đơn vị: tick)")
    threshold: float = Field(
        default=0.6,
        ge=0.05,
        le=0.99,
        description="Ngưỡng điểm bất thường kích hoạt cảnh báo (đơn vị: điểm 0–1)",
    )


class L4MemoryConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(default=True, description="Bật/tắt truy xuất bộ nhớ miễn dịch")
    top_k: int = Field(default=3, ge=1, le=3, description="Số kinh nghiệm tương đồng cao nhất trả về (1–3)")
    min_similarity: float = Field(
        default=0.92,
        ge=0.1,
        le=0.99,
        description="Ngưỡng độ tương đồng cosine tối thiểu để khớp (đơn vị: cosine 0.1–0.99)",
    )
    min_anomaly_for_query: float = Field(
        default=0.35,
        ge=0.0,
        le=0.99,
        description="Ngưỡng điểm bất thường tối thiểu trên tài sản tiêu điểm để kích hoạt truy xuất L4, chặn nhiễu trên tick bình thường (P3)",
    )
    ttl_ticks: int = Field(
        default=200,
        ge=10,
        le=10000,
        description="Thời hạn hiệu lực của bản ghi bộ nhớ (đơn vị: tick)",
    )


class L5DecisionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: Literal[True] = Field(default=True, description="Lớp L5 Quyết định bắt buộc luôn bật")
    mode: Literal["rules", "ppo"] = Field(
        default="rules",
        description="Chế độ suy luận của Blue (rules = baseline luật tĩnh, ppo = chính sách học tăng cường)",
    )
    model_id: str | None = Field(
        default=None,
        description="Mã checkpoint PPO đang dùng (null nếu chưa chọn hoặc đang chạy rules)",
    )
    proactive_restore: bool = Field(
        default=True,
        description="Chủ động đề xuất RESTORE trên tài sản suy giảm đã yên tĩnh khi không có cảnh báo khẩn (P2)",
    )
    ai_explain_mode: Literal["off", "on_demand", "auto"] = Field(
        default="on_demand",
        description="Chế độ gọi AI giải thích (off/on_demand/auto)",
    )


class L6ControlConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: Literal[True] = Field(
        default=True,
        description="Lớp L6 Kiểm soát & Phê duyệt bắt buộc, không thể tắt",
    )
    approval_risk_threshold: float = Field(
        default=0.7,
        ge=0.1,
        le=0.99,
        description="Ngưỡng điểm rủi ro yêu cầu con người phê duyệt (đơn vị: 0.1–0.99)",
    )
    approval_ttl_seconds: int = Field(
        default=300,
        ge=10,
        le=3600,
        description="Thời hạn hiệu lực yêu cầu phê duyệt (đơn vị: giây)",
    )


class L7ResponseConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: Literal[True] = Field(default=True, description="Lớp L7 Phản ứng mô phỏng bắt buộc luôn bật")
    isolation_duration_ticks: int = Field(
        default=6,
        ge=1,
        le=100,
        description="Thời lượng cô lập logic mô phỏng (đơn vị: tick)",
    )
    cooldown_ticks: int = Field(
        default=2,
        ge=0,
        le=50,
        description="Thời gian nghỉ tối thiểu giữa hai hành động can thiệp liên tiếp trên cùng tài sản (đơn vị: tick)",
    )


class L8EvaluationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: Literal[True] = Field(
        default=True,
        description="Lớp L8 Đánh giá & Audit bắt buộc, không thể tắt",
    )
    aggregate_every_ticks: int = Field(
        default=5,
        ge=1,
        le=100,
        description="Chu kỳ tổng hợp chỉ số trực tiếp (đơn vị: tick)",
    )
    chart_window: int = Field(
        default=60,
        ge=10,
        le=500,
        description="Số điểm gần nhất hiển thị trên biểu đồ (đơn vị: tick)",
    )


class SystemLayersConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    l1_simulation: L1SimulationConfig = Field(default_factory=L1SimulationConfig)
    l2_telemetry: L2TelemetryConfig = Field(default_factory=L2TelemetryConfig)
    l3_detection: L3DetectionConfig = Field(default_factory=L3DetectionConfig)
    l4_memory: L4MemoryConfig = Field(default_factory=L4MemoryConfig)
    l5_decision: L5DecisionConfig = Field(default_factory=L5DecisionConfig)
    l6_control: L6ControlConfig = Field(default_factory=L6ControlConfig)
    l7_response: L7ResponseConfig = Field(default_factory=L7ResponseConfig)
    l8_evaluation: L8EvaluationConfig = Field(default_factory=L8EvaluationConfig)


LAYER_METADATA: list[dict[str, Any]] = [
    {
        "key": "l1_simulation",
        "code": "L1",
        "name": "Mô phỏng",
        "input_type": "TopologyConfig + Seed",
        "output_type": "SimulationTickState + SyntheticEvents",
        "mandatory": True,
        "description": "Sinh sự kiện giả lập từ catalog nội bộ và cập nhật trạng thái tài sản theo tick xác định.",
    },
    {
        "key": "l2_telemetry",
        "code": "L2",
        "name": "Thu thập",
        "input_type": "list[SyntheticEvent]",
        "output_type": "list[NormalizedRecord]",
        "mandatory": False,
        "description": "Chuẩn hóa bản ghi, gom lô theo batch_size và loại trùng trong cửa sổ dedup_window_ticks.",
    },
    {
        "key": "l3_detection",
        "code": "L3",
        "name": "Phát hiện",
        "input_type": "list[NormalizedRecord]",
        "output_type": "DetectionResult (anomaly_score, alerts)",
        "mandatory": False,
        "description": "Tính điểm bất thường bằng cửa sổ trượt EWMA/z-score và gắn cờ cảnh báo vượt ngưỡng.",
    },
    {
        "key": "l4_memory",
        "code": "L4",
        "name": "Bộ nhớ",
        "input_type": "FeatureVector",
        "output_type": "MemoryRetrievalResult (matches, similarity)",
        "mandatory": False,
        "description": "Truy xuất kinh nghiệm đã xác minh bằng cosine similarity với top_k, min_similarity và TTL.",
    },
    {
        "key": "l5_decision",
        "code": "L5",
        "name": "Quyết định",
        "input_type": "Observation + MemoryContext",
        "output_type": "BlueProposal (asset_id, action, confidence)",
        "mandatory": True,
        "description": "Đề xuất hành động phòng thủ Blue theo baseline luật tĩnh hoặc chính sách PPO đã nạp.",
    },
    {
        "key": "l6_control",
        "code": "L6",
        "name": "Kiểm soát",
        "input_type": "BlueProposal + AssetContext",
        "output_type": "ControlOutcome (allow / pending_approval / deny)",
        "mandatory": True,
        "description": "Kiểm soát rủi ro và phê duyệt con người; không thể tắt; luôn chặn hành động trên tài sản trọng yếu.",
    },
    {
        "key": "l7_response",
        "code": "L7",
        "name": "Phản ứng",
        "input_type": "AuthorizedAction",
        "output_type": "UpdatedAssetState + ServiceAvailability",
        "mandatory": True,
        "description": "Thực thi hành động mô phỏng hợp lệ với thời lượng cô lập và thời gian cooldown.",
    },
    {
        "key": "l8_evaluation",
        "code": "L8",
        "name": "Đánh giá",
        "input_type": "StepOutcome",
        "output_type": "AggregatedMetrics + AuditEntry",
        "mandatory": True,
        "description": "Tổng hợp chỉ số vận hành, ghi nhật ký kiểm toán bất biến; không thể tắt.",
    },
]
