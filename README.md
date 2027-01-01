# CyberImmune – Hệ thống Phòng thủ Mạng Thích nghi (Simulation)

**CyberImmune** là đề tài Capstone 2 xây dựng hệ thống phòng thủ mạng thích nghi sử dụng **bộ nhớ miễn dịch (Immune Memory)** và **học tăng cường (PPO)** trong **môi trường mô phỏng an toàn (Simulation)**, kèm giám sát con người (Human-in-the-Loop) và cấu hình đa tầng phiên bản hóa.

> **Lưu ý phạm vi:** Red chỉ là bộ phát sự kiện tổng hợp trên trạng thái giả lập theo seed. Blue chỉ thực hiện các hành động enum mô phỏng (`MONITOR`, `FLAG`, `RESTRICT_TEMP`, `ISOLATE_LOGICAL`, `RESTORE`). Đây là **huấn luyện phòng thủ thích nghi trước kịch bản mô phỏng** (không phải co-evolution/self-play và không phải digital twin của host thật). Hệ thống không quét mạng, không khai thác và không cho LLM chạy lệnh hệ thống.

---

## 1. Yêu cầu môi trường (Windows 11 / PowerShell 5.1)

- Hệ điều hành: Windows 10/11 (khuyến nghị PowerShell 5.1 trở lên, chạy native không cần Docker/WSL).
- Công cụ bắt buộc:
  - `uv` (quản lý Python 3.11 & lockfile `backend/uv.lock`)
  - `Node.js` ≥ 20 và `npm`
- Tài nguyên tối thiểu: CPU 4 nhân (ưu tiên CPU, mặc định `TORCH_THREADS=2`), RAM ≥ 8 GB, dung lượng đĩa trống ≥ 5 GiB.

---

## 2. Cài đặt & Khởi chạy từ clone sạch (PowerShell)

```powershell
# 1. Cài đặt Python 3.11, đồng bộ dependency backend/frontend, migrate DB, seed dữ liệu và build UI
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

# (Tùy chọn) Kèm trình duyệt Chromium cho Playwright E2E
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -WithE2E

# 2. Tạo tài khoản cục bộ cho 3 vai trò (không có mật khẩu mặc định commit trong repo)
powershell -ExecutionPolicy Bypass -File scripts\create-user.ps1 -Username admin1 -Role admin
powershell -ExecutionPolicy Bypass -File scripts\create-user.ps1 -Username analyst1 -Role analyst
powershell -ExecutionPolicy Bypass -File scripts\create-user.ps1 -Username viewer1 -Role viewer

# 3. Khởi chạy hệ thống (mặc định http://127.0.0.1:8000, phục vụ cả UI + REST + WebSocket)
powershell -ExecutionPolicy Bypass -File scripts\start.ps1

# 4. Dừng an toàn (chỉ dừng đúng PID do dự án tạo trong .run\pids.json)
powershell -ExecutionPolicy Bypass -File scripts\stop.ps1
```

### Lệnh Demo nhanh 1 bước từ DB sạch (AC40)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\demo.ps1
```
Script này tự tạo CSDL sạch tại `artifacts\demo\demo.db`, seed dữ liệu, sinh mật khẩu ngẫu nhiên 1 lần cho `demo_admin`, `demo_analyst`, `demo_viewer` (chỉ in ra màn hình, không lưu vào repo), khởi chạy server, kiểm tra `/ready` và mở trình duyệt tại `http://127.0.0.1:8000`.

---

## 3. Địa chỉ truy cập & Cấu hình AI qua `.env`

- **Giao diện người dùng (UI):** `http://127.0.0.1:8000`
- **Health / Ready:** `http://127.0.0.1:8000/health` và `http://127.0.0.1:8000/ready`
- **Tài liệu OpenAPI (Swagger):** `http://127.0.0.1:8000/docs`

### Cấu hình Trợ lý AI (mặc định ngoại tuyến, không tốn phí)
File `.env` (tạo từ `.env.example`) mặc định đặt:
```dotenv
AI_ENABLED=false
AI_PROVIDER=mock
AI_BASE_URL=
AI_MODEL=
AI_API_KEY=
AI_TIMEOUT_SECONDS=15
AI_MAX_OUTPUT_TOKENS=400
AI_DAILY_REQUEST_LIMIT=20
```
- Khi `AI_ENABLED=false`, toàn bộ chức năng phòng thủ, huấn luyện, phê duyệt và giải thích theo luật ngoại tuyến vẫn hoạt động đầy đủ.
- Để bật kết nối API tương thích OpenAI Chat Completions thật, chỉ người vận hành chỉnh `.env` đặt `AI_ENABLED=true`, `AI_PROVIDER=openai_compat`, `AI_BASE_URL=https://...` (bắt buộc HTTPS), `AI_MODEL=...`, `AI_API_KEY=...`, khởi động lại backend và bấm nút **Kiểm tra kết nối** (chỉ Admin) tại trang **Trợ lý AI**.

---

## 4. Kiểm thử, Huấn luyện & Thực nghiệm

```powershell
# Chạy toàn bộ kiểm thử tự động (ruff, mypy, pytest, eslint, tsc, vitest, vite build, smoke experiment)
powershell -ExecutionPolicy Bypass -File scripts\test.ps1

# Chạy kèm Playwright E2E
powershell -ExecutionPolicy Bypass -File scripts\test.ps1 -E2E

# Smoke training PPO thật trên CPU
Set-Location backend
uv run python -m app.cli train --profile smoke

# Chạy benchmark tài nguyên & 1.000 episode đánh giá độc lập
Set-Location ..
powershell -ExecutionPolicy Bypass -File scripts\benchmark.ps1

# Chạy thực nghiệm luận án (abc / arch / forgetting / pareto) và kiểm toán/nạp artifact v2
Set-Location backend
uv run python -m app.experiments.runner --profile smoke --suite abc
uv run python -m app.experiments.runner --profile research --suite abc
uv run python -m app.experiments.runner --profile research --suite arch
uv run python -m app.experiments.runner --profile smoke --suite forgetting
uv run python -m app.cli experiment --suite pareto --profile smoke
uv run python -m app.experiments.pareto_audit --profile research
uv run python -m app.cli verify-artifacts --require-v2
uv run python -m app.cli import-artifact --dir ..\artifacts\experiments\<exp_id>
```

---

## 5. Tài liệu chuyên sâu

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) – Kiến trúc tổng thể, ERD và luồng phê duyệt (Mermaid)
- [docs/LAYERS.md](docs/LAYERS.md) – Đặc tả 8 System Layers, Model Layers, Network Layers, từ điển 96 feature, luật khả dụng và công thức reward
- [docs/API_AI.md](docs/API_AI.md) – Đặc tả AIProvider, ẩn danh hóa, quota, cache, fallback và mở rộng adapter native
- [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) – Mô hình mối đe dọa ứng dụng, RBAC, an toàn checkpoint & chống lộ khóa
- [docs/EXPERIMENTS.md](docs/EXPERIMENTS.md) – Câu hỏi nghiên cứu, phương pháp chia split, định nghĩa metric và kết quả thực nghiệm thực đo
- [docs/DEMO.md](docs/DEMO.md) – Kịch bản trình diễn hội đồng 7 phút từng bước
- [docs/LIMITATIONS.md](docs/LIMITATIONS.md) – Giới hạn mô phỏng và phân tách phần nhóm viết với thư viện mã nguồn mở
- [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) – Danh mục thư viện bên thứ ba, phiên bản khóa, URL và giấy phép
