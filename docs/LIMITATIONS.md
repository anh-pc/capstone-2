# Giới hạn Hệ thống & Phân định Phạm vi (`LIMITATIONS.md`)

## 1. Giới hạn của môi trường mô phỏng
- **Dữ liệu tổng hợp (Simulation):** Toàn bộ sự kiện Red được sinh từ catalog nội bộ theo phân phối xác suất xác định theo seed (`RedSyntheticGenerator`). Hệ thống không thu thập gói tin thật, không khai thác lỗ hổng thật và không đồng bộ thiết bị sản xuất; do đó toàn bộ UI và báo cáo hiển thị nhãn **`Simulation`**, không dùng nhãn `digital twin`.
- **Chỉ Blue học (Adaptive Defense, không phải Co-evolution/Self-play):** Red có lịch độ khó cố định theo tick và không có vòng học đối kháng.
- **Đơn giản hóa topology mạng:** L2/L3/L7 mô hình hóa bằng đồ thị logic NetworkX (7 tài sản mặc định, tối đa 8 slot quan sát cố định); không mô phỏng bảng định tuyến động, trạng thái kết nối TCP hay phân mảnh gói tin.
- **Quy mô huấn luyện trên CPU laptop:** Máy đích Dell i5-1135G7 (4 nhân 8 luồng, RAM 24 GB) huấn luyện PPO hoàn toàn trên CPU (`TORCH_THREADS=2`, `n_envs=1`). Ngân sách bước học của hồ sơ nghiên cứu được chọn vừa phải để có thể tái lập trong thời gian hợp lý; kết quả thực nghiệm (kể cả khi C không vượt trội B hoặc A, hay kết quả forgetting âm) được báo cáo trung thực không tô hồng.

## 2. Ghi chú kiểm thử & ngoại lệ có tài liệu hóa
- **Kiểm thử hàm reward AC16 (`test_reward_isolate_everything_scores_lower_than_rules_baseline`):** Trong bài test đối chứng hàm reward, kịch bản "cô lập tất cả" tạm đặt ngưỡng `SimulatedApprover` về `0.0` để các lệnh cô lập thực sự được thực thi lên trạng thái giả lập, qua đó kiểm chứng trực tiếp thành phần phạt gián đoạn và cảnh báo sai của chính hàm reward.
- **Docker Compose (AC41):** Máy chạy thử không cài đặt Docker Desktop nên bộ `docker-compose.yml` được cung cấp ở dạng cấu hình tùy chọn (`Chưa kiểm chứng` runtime container); phần logic cốt lõi của `LabHealthSnapshotAdapter` (mapping ID, freshness, drift, stale, mất kết nối) đã được kiểm thử đơn vị bằng `httpx.MockTransport`.
- **API AI thật (Live):** Chưa kết nối tới nhà cung cấp LLM trả phí trong kiểm thử tự động/CI/benchmark; toàn bộ kịch bản HTTP 200/401/429/5xx/timeout/JSON lỗi/quota/prompt-injection đã được xác minh bằng `httpx.MockTransport` (Mock) và kiểm thử đối chứng khóa giả Canary.
- **Adapter Native (AC44):** Hiện hỗ trợ `mock` và `openai_compat` (HTTPS Chat Completions). Chưa bổ sung adapter native cho nhà cung cấp cụ thể vì chưa có tài liệu nhà cung cấp đầu vào; quy trình mở rộng đã tài liệu hóa tại `docs/API_AI.md`.

## 3. Phân định phần nhóm tự phát triển vs. mã nguồn mở
Xem chi tiết từng phiên bản khóa, URL và giấy phép tại [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).
- **Thư viện bên thứ ba:** Gymnasium, Stable-Baselines3, PyTorch, NetworkX, NumPy, FastAPI, SQLAlchemy, Alembic, React, React Flow, Vite, Playwright, Vitest, Pytest.
- **Phần nhóm tự thiết kế và xây dựng:** Engine mô phỏng xác định, catalog kịch bản & chia split chống rò rỉ, 8 lớp cấu hình phiên bản hóa bất biến, bộ nhớ miễn dịch cosine có kiểm soát vòng đời/xung đột, cổng phê duyệt L6 chống xung đột đồng thời, hàm reward tách thành phần, cổng kiểm tra SHA-256 checkpoint, lớp AIProvider có ẩn danh hóa/quota/fallback, harness thực nghiệm A/B/C/C-off/Arch/Forgetting và toàn bộ giao diện SOC tiếng Việt.
