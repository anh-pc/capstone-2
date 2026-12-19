from __future__ import annotations

import json
import time

from app.ai.provider import AIResult


class MockAIProvider:
    """Deterministic offline AI provider for tests and no-key demo (AC21)."""

    name = "mock"

    def __init__(self, model_name: str = "mock-cyberimmune-v1") -> None:
        self.model_name = model_name

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 400,
    ) -> AIResult:
        t0 = time.perf_counter()
        user_content = messages[-1]["content"] if messages else ""
        sys_content = messages[0]["content"] if messages else ""

        # Extract allowed evidence_ids from system prompt if present
        allowed_ids: list[str] = []
        marker = "danh sách hợp lệ: "
        if marker in sys_content:
            raw_list = sys_content.split(marker, 1)[1].strip().rstrip(".")
            try:
                parsed = json.loads(raw_list)
                if isinstance(parsed, list):
                    allowed_ids = [str(x) for x in parsed[:3]]
            except Exception:
                allowed_ids = []

        if user_content.startswith("Tác vụ: review_"):
            summary = "[Mock AI] Đối chiếu số liệu mô phỏng và danh sách kiểm tra trước khi đề xuất thay đổi."
            recommended = True
            uncertainty = "high"
        elif "explain_blue_decision" in user_content:
            summary = (
                "[Mock AI] Đề xuất của Blue dựa trên điểm bất thường quan sát được và ngữ cảnh bộ nhớ miễn dịch mô phỏng. "
                "Người vận hành nên đối chiếu tác động khả dụng dịch vụ L7 trước khi phê duyệt."
            )
            recommended = True
            uncertainty = "medium"
        elif "post_run_summary" in user_content:
            summary = (
                "[Mock AI] Tổng kết phiên mô phỏng: hệ thống đã ghi nhận chuỗi sự kiện tổng hợp, phản ứng mô phỏng "
                "và các quyết định phê duyệt theo đúng cấu hình layer đã chụp."
            )
            recommended = False
            uncertainty = "low"
        elif "test_connection" in user_content:
            summary = "[Mock AI] Kết nối kiểm tra bằng dữ liệu tổng hợp thành công ở chế độ Mock ngoại tuyến."
            recommended = False
            uncertainty = "low"
        else:
            summary = (
                "[Mock AI] Sự kiện mô phỏng ghi nhận tín hiệu bất thường về tỷ lệ lỗi hoặc sai lệch quyền giả lập. "
                "Khuyến nghị kiểm tra chéo log thu thập và đồ thị phụ thuộc dịch vụ."
            )
            recommended = True
            uncertainty = "medium"

        payload = {
            "summary": summary,
            "evidence_ids": allowed_ids,
            "uncertainty": uncertainty,
            "recommended_review": recommended,
        }
        latency_ms = max(0.5, (time.perf_counter() - t0) * 1000.0)
        return AIResult(
            text=json.dumps(payload, ensure_ascii=False),
            model=self.model_name,
            latency_ms=round(latency_ms, 3),
            usage=None,
            attempt_count=1,
        )
