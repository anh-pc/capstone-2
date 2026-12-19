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

## 2. Trợ lý nghiên cứu · Simulation / Mô phỏng

**Dùng ngay khi chưa có key.** Đăng nhập Analyst hoặc Admin. Mở Trợ lý AI, chọn nguồn, bấm Phân tích ngay và tải báo cáo TXT. Để xem sự kiện riêng lẻ, mở Truy vết trong trang Mô phỏng. Viewer không thể yêu cầu phân tích. Đổi nguồn không tự gọi model. Khi bật Live, nút Gửi phân tích qua API có thể phát sinh phí.

| Nguồn | Đầu vào và cách diễn giải |
|---|---|
| So sánh ABC | Chênh lệch C trừ B, số cặp hợp lệ, số lần đổi đề xuất trên nhóm lặp lại. Gặp N/A cần kiểm tra mẫu số. Đây là phân tích kết quả, không chọn hyperparameter từ test. |
| Huấn luyện PPO | Chọn job đã hoàn tất có validation. Đối chiếu F1, bỏ sót, FPR, độ khả dụng và cấu hình job. Các gợi ý về reward và learning_rate là giả thuyết cho hai phép thử độc lập, cần người xem xét. |
| Kho bộ nhớ | Đếm trạng thái kho DB chung và hạn theo UTC. Đối chiếu cục bộ tối đa 200 bản ghi xác minh gần nhất có vector hợp lệ. Cặp khác hành động, cùng encoder và kích thước, cosine ≥ 0,95 được đề nghị xem xét. Không tự gán nhãn mâu thuẫn. Không đọc snapshot riêng của thí nghiệm. Không có bản ghi thì bỏ qua API. |
| Tổng kết phiên | Chọn một trong 30 phiên gần nhất có quyền xem. Tóm tắt đến tick hiện tại, kèm ID sự kiện gần đây. |

`GET /api/v1/ai/research-sources` liệt kê nguồn nghiên cứu. `POST /api/v1/ai/research` nhận `{"source":"memory"}` hoặc `{"source":"training","source_id":"<id>"}` hoặc `{"source":"experiment","source_id":"<id>"}`. Backend chọn trường số, không chuyển vector, ghi chú, chủ sở hữu hay đường dẫn của các nguồn nghiên cứu. Phản hồi có bảng `evidence`, danh sách `checklist` do luật cục bộ tạo và `advisory_only=true`. Nếu toàn bộ ID do model viện dẫn không hợp lệ thì chuyển sang luật. ID hợp lệ không đảm bảo nội dung kết luận đúng. Đối chiếu với bảng gốc trước mọi quyết định.

Các API tư vấn chỉ ghi lịch sử yêu cầu và cache, không thay đổi cấu hình hay khởi chạy công việc. Muốn thử một giả thuyết, người vận hành phải sử dụng các bước cấu hình, validation và phê duyệt hiện có. Không tự gửi báo cáo ra bên ngoài.

### Ba tác vụ giải thích gốc

- **Tác vụ:** `explain_event` (giải thích sự kiện), `explain_blue_decision` (giải thích lý do đề xuất của Blue), `post_run_summary` (tổng kết sau phiên).
- **Ẩn danh hóa & tối thiểu hóa:** Loại bỏ hoàn toàn `ground_truth`, `malicious`, `compromise_level`, `incident_id`; mã hóa giả danh `asset_id`, `ip`, `username`; che mọi chuỗi khóa (`sk-...`, `Bearer ...`).
- **Chống prompt injection:** Dữ liệu log được bọc trong khối `<<<BEGIN_UNTRUSTED_SIMULATION_DATA>>> ... <<<END_UNTRUSTED_SIMULATION_DATA>>>` kèm chỉ dẫn hệ thống coi log là dữ liệu không đáng tin cậy.
- **Kiểm tra JSON đầu ra:** Bắt buộc đúng lược đồ `{summary, evidence_ids, uncertainty, recommended_review}`. Mọi `evidence_id` không tồn tại trong ngữ cảnh hợp lệ bị loại bỏ.
- **Tách quyền hạn:** AI không bao giờ quyết định severity, quyền phê duyệt, nhãn thật, reward hay hành động cuối.

## 3. Hạn mức, Cache, Retry & Dự phòng ngoại tuyến

- **Retry giới hạn:** Tối đa 2 lần thử lại cho lỗi tạm thời (`429`, `5xx`, timeout), tôn trọng header `Retry-After` (chặn tối đa 10 giây). Không thử lại quá số lượt còn lại lúc bắt đầu yêu cầu. Đây là hạn mức theo lượt, không phải trần chi phí hay cơ chế đặt chỗ cho nhiều yêu cầu đồng thời. Mọi lần thử (kể cả retry) đều được cộng vào `AI_DAILY_REQUEST_LIMIT` trong bảng `ai_requests`.
- **Cache:** Khóa cache = `SHA-256(task + sanitized_payload + evidence_ids + model + prompt_version + provider + endpoint)` lưu trong bảng `ai_cache`.
- **Fallback:** Khi tắt AI, hết quota, lỗi HTTP/timeout hoặc JSON sai lược đồ, hệ thống chuyển mượt sang giải thích theo luật với nhãn rõ ràng **`Giải thích theo luật (offline)`**.

## 4. Hướng dẫn bổ sung Adapter Native (AC44)

Khi đã chọn nhà cung cấp API có giao thức riêng (không tương thích OpenAI Chat Completions, ví dụ Anthropic Messages hoặc Google Gemini native REST):
1. Tạo file mới `backend/app/ai/<provider>_native.py` triển khai protocol `AIProvider.complete(messages, max_tokens) -> AIResult` theo đúng tài liệu chính thức của nhà cung cấp (endpoint, header xác thực, giới hạn token, bảng mã lỗi và cách chọn `AI_MODEL`). Không suy đoán giao thức từ định dạng API key.
2. Đăng ký nhánh `if s.ai_provider == "<provider>":` trong `AIService._build_provider()`.
3. Bổ sung bộ contract test riêng dùng `httpx.MockTransport` kiểm tra đủ 200, 401, 429, timeout, 5xx, JSON lỗi và test canary không lộ khóa.
