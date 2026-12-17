# Đặc tả Tích hợp API AI (`API_AI.md`)

## 1. Thiết kế `AIProvider` & Chế độ hoạt động

Hệ thống định nghĩa giao thức `AIProvider` tại `backend/app/ai/provider.py` với hai adapter chạy được:
1. **`MockAIProvider`** (`backend/app/ai/mock.py`): Xác định, chạy ngoại tuyến, dùng cho test, CI và demo không có khóa API.
2. **`OpenAICompatProvider`** (`backend/app/ai/openai_compat.py`): Gửi POST tới `{AI_BASE_URL}/chat/completions` cho các nhà cung cấp tương thích chuẩn Chat Completions.

Mọi biến cấu hình chỉ đọc tại backend từ `.env` (không bao giờ truyền URL hoặc API key từ trình duyệt):
- `AI_ENABLED=false` (mặc định tắt)
- `AI_PROVIDER=mock` (`mock` | `openai_compat`)
- `AI_BASE_URL=` (bắt buộc `https://` khi dùng `openai_compat`)
- `AI_MODEL=`
- `AI_API_KEY=`
- `AI_TIMEOUT_SECONDS=15`
- `AI_MAX_OUTPUT_TOKENS=400`
- `AI_DAILY_REQUEST_LIMIT=20`
- `AI_INPUT_COST_PER_1K=` / `AI_OUTPUT_COST_PER_1K=` (tùy chọn; nếu để trống hoặc nhà cung cấp không trả `usage`, hệ thống trả `estimated_cost_usd=null`, không tự bịa chi phí).

## 2. Ba tác vụ hỗ trợ & Ràng buộc an toàn

- **Tác vụ:** `explain_event` (giải thích sự kiện), `explain_blue_decision` (giải thích lý do đề xuất của Blue), `post_run_summary` (tổng kết sau phiên).
- **Ẩn danh hóa & tối thiểu hóa:** Loại bỏ hoàn toàn `ground_truth`, `malicious`, `compromise_level`, `incident_id`; mã hóa giả danh `asset_id`, `ip`, `username`; che mọi chuỗi khóa (`sk-...`, `Bearer ...`).
- **Chống prompt injection:** Dữ liệu log được bọc trong khối `<<<BEGIN_UNTRUSTED_SIMULATION_DATA>>> ... <<<END_UNTRUSTED_SIMULATION_DATA>>>` kèm chỉ dẫn hệ thống coi log là dữ liệu không đáng tin cậy.
- **Kiểm tra JSON đầu ra:** Bắt buộc đúng lược đồ `{summary, evidence_ids, uncertainty, recommended_review}`. Mọi `evidence_id` không tồn tại trong ngữ cảnh hợp lệ bị loại bỏ.
- **Tách quyền hạn:** AI không bao giờ quyết định severity, quyền phê duyệt, nhãn thật, reward hay hành động cuối.

## 3. Hạn mức, Cache, Retry & Dự phòng ngoại tuyến

- **Retry giới hạn:** Tối đa 2 lần thử lại cho lỗi tạm thời (`429`, `5xx`, timeout), tôn trọng header `Retry-After` (chặn tối đa 10 giây). Mọi lần thử (kể cả retry) đều được cộng vào `AI_DAILY_REQUEST_LIMIT` trong bảng `ai_requests`.
- **Cache:** Khóa cache = `SHA-256(task + sanitized_payload + evidence_ids + model + prompt_version + provider)` lưu trong bảng `ai_cache`.
- **Fallback:** Khi tắt AI, hết quota, lỗi HTTP/timeout hoặc JSON sai lược đồ, hệ thống chuyển mượt sang giải thích theo luật với nhãn rõ ràng **`Giải thích theo luật (offline)`**.

## 4. Hướng dẫn bổ sung Adapter Native (AC44)

Khi đã chọn nhà cung cấp API có giao thức riêng (không tương thích OpenAI Chat Completions, ví dụ Anthropic Messages hoặc Google Gemini native REST):
1. Tạo file mới `backend/app/ai/<provider>_native.py` triển khai protocol `AIProvider.complete(messages, max_tokens) -> AIResult` theo đúng tài liệu chính thức của nhà cung cấp (endpoint, header xác thực, giới hạn token, bảng mã lỗi và cách chọn `AI_MODEL`). Không suy đoán giao thức từ định dạng API key.
2. Đăng ký nhánh `if s.ai_provider == "<provider>":` trong `AIService._build_provider()`.
3. Bổ sung bộ contract test riêng dùng `httpx.MockTransport` kiểm tra đủ 200, 401, 429, timeout, 5xx, JSON lỗi và test canary không lộ khóa.
