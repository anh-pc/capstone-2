# Thông báo Thư viện Mã nguồn Mở Bên thứ Ba (`THIRD_PARTY_NOTICES.md`)

Tài liệu này liệt kê các thư viện mã nguồn mở được khóa chính xác theo `backend/uv.lock` và `frontend/package-lock.json`, giấy phép, chức năng tái sử dụng trực tiếp và ranh giới với phần do nhóm CyberImmune tự phát triển.

---

## 1. Thư viện lõi ưu tiên tích hợp (Backend & Frontend)

| Thư viện | Phiên bản khóa | URL chính thức | Giấy phép | Chức năng tái sử dụng trong dự án |
|---|---|---|---|---|
| **Gymnasium** | `1.4.0` | https://github.com/Farama-Foundation/Gymnasium | MIT | Chuẩn môi trường RL `reset(seed)`/`step`, không gian `Box`/`Discrete`, kiểm chứng bằng `gymnasium.utils.env_checker.check_env`. |
| **NetworkX** | `3.7` (lock) / `3.6.1` (venv) | https://github.com/networkx/networkx | BSD-3-Clause | Đồ thị có hướng L3/L7 tính đường đi khả dụng và tác động gián đoạn dịch vụ khi cô lập/hạn chế tài sản. |
| **Stable-Baselines3** | `2.9.2` | https://github.com/DLR-RM/stable-baselines3 | MIT | Thuật toán PPO (`MlpPolicy`) cấu hình riêng hai nhánh `policy_kwargs.net_arch={"pi", "vf"}`, lưu/nạp policy và `BaseCallback`. |
| **PyTorch** | `2.16.0` | https://github.com/pytorch/pytorch | BSD-3-Clause | Mạng nơ-ron MLP trên CPU (`torch.set_num_threads`), kiểm tra lớp `nn.Linear`/`nn.Tanh`/`nn.ReLU`, shape, thiết bị và tổng `model.parameters()`. |
| **React Flow (`@xyflow/react`)** | `12.12.1` | https://github.com/xyflow/xyflow | MIT | Giao diện topology tương tác đa góc nhìn L2/L3/L7 nhận trạng thái thực từ backend. |

---

## 2. Thư viện hạ tầng & kiểm thử khác

### Backend (`backend/uv.lock` – Python 3.11.15)
| Thư viện | Phiên bản khóa | URL | Giấy phép | Vai trò |
|---|---|---|---|---|
| FastAPI | `0.168.2` | https://github.com/fastapi/fastapi | MIT | REST `/api/v1`, WebSocket `/ws`, OpenAPI `/docs` |
| Uvicorn | `0.58.0` | https://github.com/encode/uvicorn | BSD-3-Clause | Máy chủ ASGI chạy local trên cổng 8000 |
| Pydantic / pydantic-settings | `2.14.4` / `2.16.4` | https://github.com/pydantic/pydantic | MIT | Schema validation nghiêm ngặt (`extra="forbid"`), đọc biến môi trường |
| SQLAlchemy | `2.1.10` | https://github.com/sqlalchemy/sqlalchemy | MIT | ORM SQLite WAL / profile mở rộng PostgreSQL |
| Alembic | `1.20.1` | https://github.com/sqlalchemy/alembic | MIT | Quản lý migration CSDL (`0001_initial`) |
| NumPy | `2.5.5` (lock) / `2.4.6` (venv) | https://github.com/numpy/numpy | BSD-3-Clause | Truy xuất cosine bộ nhớ miễn dịch và sinh số ngẫu nhiên theo seed (`Generator`) |
| PyYAML | `6.0.5` | https://github.com/yaml/pyyaml | MIT | Đọc cấu hình YAML an toàn bằng `yaml.safe_load` |
| httpx | `0.29.0` | https://github.com/encode/httpx | BSD-3-Clause | Client HTTPS cho `OpenAICompatProvider`, `LabHealthSnapshotAdapter` và `MockTransport` test |
| PyJWT | `2.15.1` | https://github.com/jpadilla/pyjwt | MIT | Tạo và xác thực JWT HS256 có thời hạn |
| argon2-cffi | `25.1.0` | https://github.com/hynek/argon2-cffi | MIT | Băm mật khẩu người dùng cục bộ an toàn |
| psutil | `7.2.2` | https://github.com/giampaolo/psutil | BSD-3-Clause | Đo RAM đỉnh (RSS) khi huấn luyện và chạy benchmark |
| pytest / ruff / mypy | `9.2.0` / `0.17.7` / `1.20.2` | https://docs.pytest.org / https://docs.astral.sh/ruff / https://mypy-lang.org | MIT / MIT / MIT | Kiểm thử tự động, lint và kiểm tra kiểu tĩnh |

### Frontend (`frontend/package-lock.json`)
| Thư viện | Phiên bản khóa | URL | Giấy phép | Vai trò |
|---|---|---|---|---|
| React / React DOM | `18.3.1` | https://github.com/facebook/react | MIT | Khung giao diện người dùng SPA |
| React Router DOM | `6.30.6` | https://github.com/remix-run/react-router | MIT | Điều hướng giữa 13 trang SOC tiếng Việt |
| Vite | `6.4.6` | https://github.com/vitejs/vite | MIT | Build production bundle phục vụ tĩnh qua FastAPI |
| TypeScript | `5.6.3` | https://github.com/microsoft/TypeScript | Apache-2.0 | Kiểm tra kiểu tĩnh phía frontend |
| Vitest | `2.1.9` | https://github.com/vitest-dev/vitest | MIT | Unit test component frontend |
| Playwright (`@playwright/test`) | `1.66.0` | https://github.com/microsoft/playwright | Apache-2.0 | Kiểm thử E2E trình duyệt Chromium ở độ phân giải 1366×768 |
| ESLint | `9.39.5` | https://github.com/eslint/eslint | MIT | Lint mã nguồn TypeScript/React |

---

## 3. Phần do nhóm tự phát triển (không sao chép nguyên repo)

- **Mô phỏng & Tách dữ liệu (`app/simulation/`):** `SimulationEngine` xác định không đọc đồng hồ thật, `RedSyntheticGenerator` catalog 6 họ sự kiện tổng hợp, tách tập train/val/test_known_variant/test_novel kèm manifest kiểm tra trùng hash, luật tính độ khả dụng dịch vụ L7 trên đồ thị NetworkX.
- **8 Lớp hệ thống & Phiên bản hóa (`app/layers/`, `app/persistence/config_service.py`):** Schema tiếng Việt cho L1–L8, thống kê runtime & I/O đã che, quy trình `Draft → Validate → Diff → Approve → Activate → Rollback`, khóa lạc quan `base_version`, chụp cấu hình bất biến theo từng run.
- **Phòng thủ & Phê duyệt (`app/defense/`):** Baseline luật tĩnh, công thức reward 5 thành phần tách biệt, cổng kiểm soát L6 bắt buộc, phê duyệt đồng thời chống tranh chấp bằng `UPDATE` điều kiện nguyên tử, kiểm tra phiên bản tài sản `stale`, `SimulatedApprover` tách biệt với quyết định người thật.
- **Bộ nhớ miễn dịch (`app/memory/`):** Bộ mã hóa đặc trưng 8 chiều (tách nhãn thật), `MemoryBank` cosine với xác minh thành công, loại trùng (`≥ 0.999`), phát hiện mâu thuẫn (`≥ 0.95`), TTL, thu hồi, đóng băng khi test và khối 22 chiều cố định có mask.
- **Quản lý mô hình & Huấn luyện (`app/policy/`):** Kiểm tra kiến trúc độc lập `(in + 1) × out`, cổng bảo mật nạp checkpoint theo `model_id` + `SHA-256` + signature, worker huấn luyện `multiprocessing` (spawn) 1 job/lần có tiến độ & hủy, quy trình promotion chống suy giảm.
- **Trợ lý AI an toàn (`app/ai/`):** `AIProvider`, ẩn danh hóa định danh + lọc khóa bí mật + bọc dữ liệu không tin cậy chống prompt injection, cache theo hash, đếm retry vào hạn mức ngày, lọc `evidence_id` ảo và dự phòng giải thích theo luật ngoại tuyến.
- **Thực nghiệm, Xuất báo cáo & UI (`app/experiments/`, `frontend/src/`, `scripts/`):** Harness đánh giá A/B/C/C-off, Small/Base/Deep, Forgetting, biểu đồ SVG thuần không dùng thư viện đồ họa ngoài, bảo vệ CSV formula injection, 13 trang UI tiếng Việt, bộ script PowerShell 5.1 UTF-8 BOM và Lab Adapter chỉ đọc (AC41).
