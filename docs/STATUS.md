# CyberImmune – Trạng thái triển khai (STATUS)

## 02/01/2027 · Simulation / Mô phỏng · Triển khai triệt để nâng cấp P1–P3, Hiệu chuẩn Critic/Memory & Kiểm chứng 5-Seed Validation + Tập Test Khóa

Đã triển khai đồng bộ cả 3 nâng cấp **P1–P3** được duyệt cùng sửa lỗi/tối ưu toàn hệ thống (giữ nguyên tuyệt đối ngưỡng cổng AC20 `min_f1=0.15`, `min_availability=0.65`, `max_f1_drop_vs_baseline=0.35`, giữ nhãn `Simulation / Mô phỏng` và 0 gọi API AI trả phí):
- **P1 (Topology v2 tách phụ thuộc `core_api → db-01`):** Nâng cấp `configs/network/default.yaml` thành `domain_name: cyberimmune-sim-v2` (tách `core_api` khỏi `db-01`, giữ `portal 50%` phụ thuộc `db-01`), đồng thời lưu giữ nguyên bản cũ tại `configs/network/legacy_coupled_v1.yaml` (được hash song song trong `provenance.py`) và hiển thị động trọng số phụ thuộc `db-01` trên `TopologyPage.tsx`.
- **P2 (Phục hồi `RESTORE` chủ động & Hiệu chuẩn Critic/Memory cho Warm-Start Recover):** Bổ sung `l5_decision.proactive_restore: true` ở `configs/layers/default.yaml` & `defense/rules.py`; bổ sung `imitate_recover` xuyên suốt `ModelInnerConfig`, `training_worker.py`, `models_training.py`, `cli.py train --imitate-recover`, `ai/research.py`, `LayersPage.tsx` và `TrainingPage.tsx`; nâng cấp `imitate_rank` (`backend/app/policy/imitation.py`) truyền đúng `reward_weights`, hiệu chuẩn Critic bằng discounted Monte-Carlo returns `G_t` (loại bỏ cú sốc GAE rollout đầu) và hiệu chuẩn cột đầu vào bộ nhớ `obs[74:96]` bằng scratch `MemoryBank` (không làm bẩn `env.memory_bank`).
- **P3 (Siết ngưỡng L4 `0.92` & Chặn truy xuất trên tick bình thường):** Nâng `l4_memory.min_similarity: 0.92` và thêm `l4_memory.min_anomaly_for_query: 0.35` tại `configs/layers/default.yaml`, `layers/schemas.py`, `simulation/engine.py` và `LayersPage.tsx`/`MemoryPage.tsx` để chặn hiện tượng chuẩn hóa L2 trên tick bình thường bị `criticality_norm` chi phối gây khớp giả.
- **Vận hành & vệ sinh kiểm thử:** Thêm `python -m app.cli sync-default-configs` nâng cấp idempotent CSDL hiện hữu (`v1 → v2` kèm `AuditLog`), bổ sung `filterwarnings` trong `backend/pyproject.toml` loại bỏ cảnh báo `StarletteDeprecationWarning` từ `fastapi.testclient` (pytest đạt **0 cảnh báo**), và thêm bảng xem kết quả `p1_p3_upgrade` trên `ExperimentsPage.tsx`.
- **Kết quả nghiên cứu 5-seed (`p1p3-research-20270101T172217Z-d7d803`, `cyberimmune-exp-v2`, 1.800 episode = Validation + Locked Test, đạt `11/11` `verify-artifacts --require-v2`):**
  - *Validation (5 seed × 20 ep):* `ppo_warm_recover_p1_p3` đạt `F1 = 0.2141 ± 0.0214` (`5/5` đạt `min_f1`), **`Availability = 0.6115 ± 0.0199`** (`+0.0883` so với `rules_p1_p3 = 0.5232`, CI `[+0.0632, +0.1091]`; tăng `+0.0499` so với `H1` trước đó; seed 404 đạt `0.6391`, seed 101 đạt `0.6296`), `Miss = 0.3652` (`-0.1785` so với rules). Vẫn `0/5` đạt `min_availability >= 0.65` dưới cổng AC20 giữ nguyên (`5/5` nạp lại tất định, `5/5` bị chặn đúng thiết kế); checkpoint dev thật `ppo-research-s101-8e357d80` khớp bit-for-bit (`F1=0.1909, Avail=0.6296`).
  - *Locked Test (`test_known_variant` & `test_novel`, 5 seed × 50 ep):* Trên `test_known_variant`, PPO vượt rules rõ rệt (`F1 = 0.2129 vs 0.1308`, `ΔF1 = +0.0821`; `Avail = 0.5853 vs 0.5156`, `ΔAvail = +0.0697`; `Miss = 0.3645 vs 0.5131`), và lần đầu ghi nhận **`mem_on - masked` dương có ý nghĩa trên `test_known_variant`: `ΔF1 = +0.0173`, CI 95% `[+0.0012, +0.0343]`**. Trên `test_novel`, PPO tăng khả dụng lên `0.6532` (`+0.0318` so với rules) nhưng F1 thấp hơn rules (`0.2109 vs 0.2730`).
  - *Tác động P3 bộ nhớ 3 tỷ lệ (Validation):* `outcome_improved` tăng **3,7×** (`10% → 37%`, seed 101 đạt `55%`), `outcome_degraded` hạ `70% → 36%`, báo động giả mới giảm **86,2%** (`106 → 14,6`/seed; seed 101/303/404 chỉ 0–1), `mean_episode_reward_delta` dương trên **4/5 seed** (`TB +1.24`). Xem chi tiết tại [P1_P3_UPGRADE_RESULTS.md](P1_P3_UPGRADE_RESULTS.md).
- **Kiểm chứng toàn phần (`scripts/test.ps1 -E2E` exit `0`, `2m30s`):**
  - PowerShell `test-stop.ps1`: `7/7` đạt; `ruff check .`: PASS; `mypy app`: **82 file** PASS; `pytest -q`: **143 passed, 0 warnings** (`67,30s`); `eslint`: PASS; `tsc --noEmit`: PASS; `vitest run`: **5 file / 14 passed**; `vite build`: **85 module** (`2,17s`); smoke ABC v2 `abc-smoke-20270101T172628Z-e9f6b9` (`split_overlap_passed=true`); Playwright E2E: **5/5 passed** (`49,8s`, ticket `[REDACTED]`).
  - **Chưa kiểm chứng trong đợt này:** CI từ xa (working tree chưa push), Docker runtime (không cài Docker), Live AI trả phí.

## 01/01/2027 · Simulation / Mô phỏng · Đưa bằng chứng Pareto/Ceiling/Memory vào DB, API và UI

Đã nối liền mạch toàn bộ chuỗi bằng chứng nghiên cứu WP1–WP5 từ artifact xuống DB, REST API, giao diện Thí nghiệm và kịch bản demo (giữ nguyên tuyệt đối mặc định hệ thống, ngưỡng cổng AC20 và nhãn `Simulation / Mô phỏng`):
- **Backend lưu/nhập `pareto_audit` & sửa lỗi:**
  - Mở rộng `persist_experiment_summary` hỗ trợ trực tiếp `suite="pareto_audit"` (tính đúng `episodes_completed = val_ep × seeds × candidates`); bổ sung `--seeds` và `--no-persist` ở `pareto_audit.py`, tự động persist sau khi chạy; đính chính mô tả `cf_short_restriction` thành rút ngắn cả `isolation 6→2 tick, restrict 3→1 tick` (số liệu thực đo không đổi).
  - Bổ sung lệnh CLI `python -m app.cli import-artifact --dir <path>` (bắt buộc qua `verify_experiment_artifact(require_v2=True)` mới nạp vào DB, từ chối artifact giả mạo bằng exit code 1) và `experiment --suite pareto`; nâng cấp `cmd_seed_demo` tự động nạp artifact `pareto-research-*` mới nhất hợp lệ nếu có trên máy (không chạy huấn luyện pareto lại).
  - Mở rộng `POST /api/v1/experiments/run` hỗ trợ `suite="pareto"` (persist `pareto_audit`) và `GET /api/v1/experiments/{exp_id}/figure?index=0..9` phục vụ đồng thời cả hai biểu đồ SVG (giữ kiểm tra path traversal / `.svg`).
  - **Sửa lỗi thực tế (`backend/app/api/errors.py`):** trước đây mọi `ValueError` từ Pydantic v2 `@model_validator` (ví dụ `cooldown_penalty` trên suite không phải `forgetting`) gây HTTP `500 TypeError: Object of type ValueError is not JSON serializable`; đã chuyển sang `jsonable_encoder(exc.errors(), custom_encoder={Exception: str})` trước `scrub_object(...)` để trả đúng HTTP `422 VALIDATION_ERROR`.
- **Frontend & tài liệu:**
  - Bổ sung `apiRequestText` trong `frontend/src/api/client.ts` và thành phần mới `frontend/src/components/ParetoAuditResults.tsx` hiển thị trực tiếp trên `ExperimentsPage.tsx` khi chọn `PARETO_AUDIT`: nhãn `Simulation / Mô phỏng`, ngưỡng AC20 giữ nguyên, bảng 6 counterfactual trần L7, bảng Validation Pareto ghép cặp, phán quyết `H1` kèm CI 95%, bảng bộ nhớ 3 tỷ lệ + phân tầng và 2 biểu đồ SVG tải qua Bearer token (`Blob` object URL, tự `revokeObjectURL` khi unmount).
  - Ghi rõ đính chính mô tả `cf_short_restriction`, hướng dẫn xem trên UI và 3 đề xuất thiết kế chờ duyệt (**P1** tách phụ thuộc `core_api → db-01`, **P2** bật `RESTORE`/warm-start recover, **P3** siết `min_similarity 0.72→0.92` hoặc chặn đổi đề xuất trên `benign_only`) tại [VALIDATION_PARETO_AND_CEILING.md](VALIDATION_PARETO_AND_CEILING.md); cập nhật [DEMO.md](DEMO.md) và [README.md](../README.md).
- **Kiểm chứng toàn phần:**
  - Nạp artifact thật `pareto-research-20261227T161723Z-12d7e6` vào DB dev bằng `uv run --offline python -m app.cli import-artifact --dir ..\artifacts\experiments\pareto-research-20261227T161723Z-12d7e6` → `status: imported`.
  - `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E` **exit 0 (2m21s)**: PowerShell `7/7`, `ruff` PASS, `mypy app` **81 file** PASS, `pytest -q` **138 passed** (56,91s; 1 cảnh báo Starlette/httpx), `eslint` PASS, `tsc --noEmit` PASS, `vitest run` **5 file / 14 passed** (2,31s), `vite build` **85 module** (1,58s), smoke ABC `abc-smoke-20270101T165250Z-757b57` (`cyberimmune-exp-v2`, `split_overlap_passed=true`), Playwright E2E **5/5 passed** (50,5s, ticket WebSocket che `[REDACTED]`).
  - **Chưa kiểm chứng trong đợt này:** CI từ xa (máy không cài `gh` CLI và working tree chưa push), Docker runtime (không cài Docker), Live AI trả phí.

## 27/12/2026 (đợt 6) · Simulation / Mô phỏng · Triển khai triệt để `CYBERIMMUNE_UPGRADE_DIRECTION` (WP1–WP5, Validation Pareto, Phân rã trần khả dụng L7 & Bộ nhớ 3 tỷ lệ)

Đã hoàn thiện trọn bộ nâng cấp theo tài liệu định hướng `docs/CYBERIMMUNE_UPGRADE_DIRECTION.docx` trên toàn bộ WP1–WP5, Mục 4, Mục 7–8 và Mục 10 (giữ nguyên tuyệt đối cổng duyệt AC20 `min_f1=0.15`, `min_availability=0.65`, `max_f1_drop_vs_baseline=0.35`, nhãn `Simulation / Mô phỏng` và không dùng API AI trả phí):
- **WP1 & Bộ vận hành (Mục 4):** Xây dựng `backend/app/experiments/provenance.py` chuẩn bất biến `cyberimmune-exp-v2` (SHA-256 toàn bộ cấu hình YAML, `git_commit`, `manifest_sha256`, phiên bản thư viện, tài nguyên máy, trình kiểm toán `verify_experiment_artifact`) tích hợp vào `abc`, `arch` (bổ sung `EpisodeManifest`), `forgetting`, `gate_diagnostic` và `pareto_audit`; mở rộng `GET /ready` với `storage`, `gate_state` và `data_warnings`; bổ sung 5 lệnh CLI vận hành (`doctor`, `verify-artifacts`, `backup`, `restore`, `seed-demo`).
- **WP2, WP3 & Mục 10 (`backend/app/experiments/pareto_audit.py`):** Chạy nghiên cứu 5-seed chỉ trên `train` + `validation` (`seeds=[101, 202, 303, 404, 505]`, 8.192 timesteps, 20 val ep/seed = 100 ep/ứng viên; artifact `pareto-research-20261227T161723Z-12d7e6`, đạt `11/11` kiểm toán `verify-artifacts --require-v2`):
  - *Phân rã trần khả dụng L7 (6 counterfactual):* `cf_passive_monitor` (`0.5582`, 18/20 `critical_compromise`), `cf_rules_default` (`F1=0.1266`, `Avail=0.5246`), `cf_rank_default` (`F1=0.1884`, `Avail=0.5230`), `cf_rank_recover` (`F1=0.1810`, `Avail=0.6366`, tăng `+0.1136` nhờ `RESTORE`), `cf_short_restriction` (`F1=0.1881`, `Avail=0.6401`), và `cf_decoupled_core_api` (`F1=0.1792`, `Avail=0.6586`, **đạt cổng AC20**) — chứng minh nút thắt là tổ hợp hành vi phục hồi + độ ghép chặt cụm lõi `{api-01, db-01, file-01}` (chiếm 80% trọng số L7).
  - *Validation Pareto 5-seed & giả thuyết đơn `H1` (`ppo_warm_recover_H1` vs `ppo_warm_rank`):* `H1` tăng khả dụng `+0.0435 ± 0.0354` (95% bootstrap CI `[+0.0134, +0.0736]`, dương trên `5/5` seed; `Avail=0.5616 ± 0.0532`), giảm FPR `-0.0008`, giữ `F1=0.2025 ± 0.0148 >= 0.15` trên `5/5` seed, nhưng vẫn `0/5` đạt `min_availability >= 0.65` trên topology ghép chặt mặc định (`improved_availability_still_below_gate`; cổng AC20 giữ nguyên).
  - *Độ nhạy bộ nhớ 3 tỷ lệ (`min_similarity ∈ {0.60, 0.72, 0.85, 0.92}` × `top_k ∈ {1, 3}`):* Tại mặc định `top_k=3, min_similarity=0.72`, `retrieved=93,87%`, `action_changed=32,25%` (`benign_only` chiếm `44,55%` đổi đề xuất), nhưng `outcome_improved=10,0%` vs `outcome_degraded=70,0%` (`106` cảnh báo sai mới, `128` leo thang gián đoạn). Siết ngưỡng lên `0.92` giảm cảnh báo sai `106 → 3` (-97,2%) và leo thang gián đoạn `128 → 6` (-95,3%), hạ suy giảm `70% → 40%` nhưng chưa cho thấy cải thiện tổng quát. Chi tiết đầy đủ và hai hình SVG nằm tại [VALIDATION_PARETO_AND_CEILING.md](VALIDATION_PARETO_AND_CEILING.md).
- **WP4, WP5 & Mục 8 (SOC UI, Báo cáo & Demo 7 phút):** Làm giàu `GET /api/v1/events/{step_id}/trace` (`provenance` + `service_delta`) và `TracePage.tsx`; bổ sung `promotion_criteria` ở `GET /api/v1/models`, đối chiếu quan sát/ngưỡng trên `TrainingEvidence.tsx` và cột `Người duyệt / Cổng AC20` trên `TrainingPage.tsx`; hiển thị trạng thái lưu trữ, bộ đếm AC20 và `data_warnings` trên `OverviewPage.tsx`; thêm bảng **Phân rã trần khả dụng dịch vụ L7** trên `TopologyPage.tsx`; nâng cấp `experiments/report.py` với phương pháp AC20, `schema_version`, `manifest_sha256`, số cặp hợp lệ và tách bạch tỷ lệ bộ nhớ; nâng cấp `scripts/demo.ps1` (giữ UTF-8 BOM, thêm `-Empty` và mặc định chạy `cli seed-demo`) cùng kịch bản [DEMO.md](DEMO.md).

Kiểm chứng toàn phần sau nâng cấp:
- `uv run --offline python -m app.cli doctor`: exit 0 (`healthy: true`).
- `uv run --offline python -m app.cli verify-artifacts --dir artifacts/experiments/pareto-research-20261227T161723Z-12d7e6 --require-v2`: exit 0 (`11/11` kiểm tra đạt).
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E`: **exit 0 (2m38s)**:
  - PowerShell `test-stop.ps1`: `7/7` đạt.
  - Backend: `ruff check .` đạt, `mypy app` đạt **81 file**, `pytest -q` **137 passed** (tăng `133 → 137` với 4 test tích hợp mới trong `test_upgrade_direction_wp1_wp5.py`; còn 1 cảnh báo Starlette về `httpx`).
  - Frontend: `eslint .` đạt, `tsc --noEmit` đạt, `vitest run` **4 file, 13 passed**, `npm run build` đạt (`84` module trong `1,61s`).
  - Smoke ABC offline chuẩn `cyberimmune-exp-v2`: `abc-smoke-20261227T162334Z-916803` (`split_overlap_passed=true`, đã kiểm toán `verify-artifacts --require-v2` đạt).
  - Playwright E2E: **5/5 passed** (`51,2s`), ticket WebSocket được che `[REDACTED]`.
- Chưa kiểm chứng trong đợt này: CI từ xa trên working tree chưa commit/push, Docker runtime (máy chưa cài `docker`) và Live AI trả phí.

## 27/12/2026 (đợt 5) · Simulation / Mô phỏng · Tối ưu hiệu năng toàn cục, vá rò rỉ RBAC xuất dữ liệu và chuẩn hóa mã nguồn (sau `21de6e9`)

Đã kéo mã nguồn mới nhất từ `origin/main` (`21de6e9`, GitHub Actions run `52105643070` success), rà soát toàn bộ backend/frontend/tài liệu và thực hiện tối ưu kèm vá lỗi:
- **Vá lỗ hổng RBAC xuất dữ liệu & bảo mật đường dẫn**: siết quyền xem phiên riêng (`shared=false`) trên `GET /api/v1/exports/json`, `/exports/csv` và `/exports/report.md` (trả `404` khi người khác truy cập `run_id` riêng, lọc phiên riêng khỏi danh sách xuất); thoát ký tự đại diện SQL `LIKE` (`%`, `_`, `\`) trên tìm kiếm `/runs`, `/events`, `/audit`; kiểm soát biên thư mục và đuôi `.svg` ở `/experiments/{exp_id}/figure`; thoát ký tự `|` / xuống dòng trong tên phiên ở báo cáo Markdown.
- **Sửa lỗi `key_assets` rỗng & loại bỏ chạy lặp 2× ở `gate_diagnostic`**: sửa `aid in topo.assets` thành `asset_id_set = {a.id for a in topo.assets}` và thu thập `l7_availability_causes` trong cùng 1 lượt đánh giá (`collect_l7_diagnostics=True`), giảm ~50% thời gian chạy đánh giá cổng duyệt.
- **Tối ưu đường nóng backend (giữ tính tất định 100%)**: biên dịch trước đồ thị dịch vụ L7 và đường đi L3 nền trong `TopologyGraph.__init__`; thêm bộ đệm ma trận vector có khóa trạng thái trên `MemoryBank.query`; tối ưu `SimulationEngine.build_observation`/`encode_gym_action` và `SignalPolicy`; gộp truy vấn DB `Asset` theo lô và bỏ dựng quan sát thừa trong `RunManager._execute_one_tick` và `runs_events.create_run`.
- **Tối ưu frontend & vệ sinh mã nguồn**: tách mã theo tuyến (`React.lazy` + `Suspense`) cùng `manualChunks` (`vendor-react`, `vendor-xyflow`), giảm gói JS khởi tạo ban đầu từ **477,72 kB (`150,19 kB` gzip)** xuống **17,18 kB (`5,91 kB` gzip)** + `vendor-react` (`54,43 kB` gzip); chống chồng yêu cầu polling trên `TrainingPage` và `useRunStream`; bổ sung xử lý lỗi & `aria-label` trên `PresentationPage`; loại bỏ UTF-8 BOM thừa trên 8 file không phải `.ps1` (giữ nguyên BOM trên toàn bộ `scripts/*.ps1`).

Kiểm chứng toàn phần bằng `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E` đạt exit 0 (1m38s):
- PowerShell `test-stop.ps1`: 7/7 đạt.
- Backend: `ruff check .` đạt, `mypy app` đạt 79 file, `pytest -q` **133 passed** trong **35,03s** (tăng từ 128 → 133 test với 5 test hồi quy mới trong `test_codebase_optimizations_and_rbac.py`, đồng thời rút ngắn thời gian chạy ~20%; còn 1 cảnh báo Starlette về `httpx`).
- Frontend: `eslint .` đạt, `tsc --noEmit` đạt, `vitest run` **4 file, 13 passed**, `npm run build` đạt trong 1,02s với các chunk đã tách gọn.
- Smoke ABC offline: `abc-smoke-20261227T142535Z-6e272f` (`split_overlap_passed=true`, giữ nguyên tuyệt đối số liệu tất định).
- Playwright E2E: **5/5 passed** (38,5s), ticket WebSocket được che `[REDACTED]`.
- Chưa kiểm chứng lại trong lượt này: CI từ xa trên working tree mới, Docker runtime (máy chưa cài Docker) và Live AI trả phí.

## 27/12/2026 (đợt 3) · Simulation / Mô phỏng · Sweep trade-off và CI từ xa

Mở rộng `gate_diagnostic` với `--w-disrupt` và `--warm-only`; sweep cùng 5 seed × 20 validation episode tại `w_disrupt = 1.8, 3.6, 7.2`. Mức 3.6 có Availability TB cao nhất (`0.5342`) nhưng F1 `0.1841`; vẫn **0/5** đạt availability `0.65`, **0/15** checkpoint qua đủ gate. Gate AC20 không đổi. Chi tiết và lệnh tái lập trong [REWARD_SWEEP_RESULTS.md](REWARD_SWEEP_RESULTS.md).

Sau phần sweep, `scripts/test.ps1 -E2E` đạt: PowerShell 7/7, ruff, mypy 79 file, pytest **128 passed** (một cảnh báo Starlette/httpx), Vitest **13/13**, build đạt, Playwright **5/5**. Smoke ABC `abc-smoke-20261227T113317Z-170a1a` qua với `split_overlap_passed=true`. GitHub Actions run `52099525232` cho `e7ac80b` và run `52104353207` cho commit sweep `8cf5db9` đều hoàn tất success. Run mới bao gồm thay đổi sweep.

## 27/12/2026 (đợt 2) · Simulation / Mô phỏng · Thí nghiệm nghiên cứu đa seed, giá trị bộ nhớ, cổng duyệt PPO thật, tài nguyên kiến trúc và E2E đa màn hình

Đã hoàn thiện trọn bộ 5 hạng mục nâng cấp nghiên cứu, chẩn đoán và kiểm chứng môi trường:
1. **Thí nghiệm đa seed dài và tái lập (`abc-research-20261227T103838Z-54fef2`)**: 5 seed `[101, 202, 303, 404, 505]` × 8.192 timesteps × 200 ep/seed/tập = **8.000 lượt đánh giá** (`split_overlap_passed=true`), bổ sung đầy đủ F1/FPR/Miss/Availability/Cost/p50-p95 trên cả Known và Novel, số cặp hợp lệ, danh sách seed thiếu F1 kèm nguyên nhân (`no_predicted_positives`) và toàn bộ bảng chênh lệch ghép cặp.
2. **Phân tích sâu giá trị bộ nhớ (`memory_effect_breakdown`)**: bổ sung đo chuyển đổi đề xuất theo từng họ sự kiện và phân loại tác động (`helpful_target_hit`, `missed_target_caused`, `false_alarm_introduced`, `false_alarm_prevented`, `disruption_escalated`, `changed_without_hit`). Ở Research 8.192 bước, dù `memory_hit_rate=88,43%`, toàn bộ 5 seed của C sụp đổ về `repeat_rate=1.0` nên che bộ nhớ đổi `0/18.155` tick Known và `0/17.227` tick Novel (`C == C_off`); ở Smoke 512 bước (`abc-smoke-20261227T110035Z-a335cc`), 10/10 lần đổi trên Known là `false_alarm_introduced` (`MONITOR→RESTRICT_TEMP`), còn 4/4 lần đổi trên Novel là `helpful_target_hit`. Xem chi tiết tại [PPO_MEMORY_RESULTS.md](PPO_MEMORY_RESULTS.md).
3. **Chẩn đoán cổng duyệt bằng 15 checkpoint PPO thật (`gate-research-20261227T105312Z-8921ad`)**: xây dựng mô-đun tái lập `app.experiments.gate_diagnostic` giữ nguyên tuyệt đối `DEFAULT_PROMOTION_CRITERIA` (`min_f1=0.15`, `min_availability=0.65`, `max_f1_drop_vs_baseline=0.35`). Kết quả `0/15` vượt đủ 3 tiêu chí (15/15 bị `promote_model_checkpoint` chặn đúng AC20): `warm_imitate_rank` có **5/5 checkpoint vượt `min_f1>=0.15`** (F1 TB `0.1917`, giảm miss từ `0.5047` của `A_rules` xuống `0.3937`), nhưng **0/5 vượt `min_availability>=0.65`** (Avail TB `0.5281`) vì ràng buộc cấu trúc L7 (`portal` 0.5 + `core_api` 0.3 = 0.80 phụ thuộc `{api-01, db-01, file-01}`; ngay cả `A_rules` chỉ đạt `0.5246` và `signal_rank` đạt `0.5230`).
4. **Đo tài nguyên trong lúc huấn luyện Small / Base / Deep (`arch-research-20261227T104813Z-027427`)**: mở rộng `run_arch_suite` chạy đủ **5 seed** ở hồ sơ `research`, gọi `gc.collect()` trước mỗi preset và lấy mẫu RSS nền mỗi `20 ms` trên `Dell Vostro 15 3510` (i5-1135G7 4C/8T, 23,74 GiB RAM): Small `332.39 MB` (`19.15±1.14s`), Base `333.61 MB` (`14.89±1.97s`), Deep `335.30 MB` (`15.88±0.53s`), p95 `< 0.77 ms`. Tăng 4,8× tham số chỉ tốn ~2,9 MB đỉnh RSS nhưng không khắc phục được bỏ sót cao của PPO khởi đầu lạnh (`83,95%`). Chạy kèm `forgetting-research-20261227T105236Z-3e7d7e` (giữ mốc 0 do thiếu F1 ban đầu).
5. **Bằng chứng giao diện bàn phím/đa màn hình & môi trường**: bổ sung skip-link bàn phím (`Chuyển tới nội dung chính` → `#main-content`), responsive breakpoint `@media (max-width: 960px / 640px)` + class lưới đáp ứng (`.grid-1-2`, `.grid-2-1`, `.grid-sidebar-main`), và ca Playwright E2E thứ 5 kiểm chứng đăng nhập/skip-link/mở-đóng `ConfirmDialog` bằng bàn phím cùng `0` tràn ngang (`scrollWidth <= innerWidth + 1`) trên 4 kích thước (`1920×1080`, `1366×768`, `768×1024`, `390×844`) qua 5 tuyến chính.
   - **Môi trường Docker & AI Live (trung thực):** Máy đích `Dell Vostro 15 3510` không cài đặt `docker` CLI / Docker Desktop nên chưa chạy được `docker compose up` (AC41 chỉ đạt kiểm thử đơn vị Lab Adapter; môi trường trình diễn thực tế đã xác minh đầy đủ là bản native một cổng qua `scripts/start.ps1` / `scripts/demo.ps1`). Không ưu tiên tích hợp Live AI (AC44) do chưa chọn nhà cung cấp và chế độ Offline/Mock đã đáp ứng demo.

Kiểm chứng toàn phần sau nâng cấp bằng `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E` đạt exit 0 (1m53s):
- PowerShell `test-stop.ps1`: 7/7 đạt.
- Backend: `ruff check .` đạt, `mypy app` đạt **79 file**, `pytest -q` **127 passed** trong 43,87s (tăng từ 123 → 127 với 4 test tích hợp mới trong `tests/integration/test_research_diagnostics_and_gate.py`; còn 1 cảnh báo Starlette về `httpx`).
- Frontend: `eslint .` đạt, `tsc --noEmit` đạt, `vitest run` **4 file, 13 passed**, `npm run build` đạt 83 module trong 1,07s.
- Smoke ABC offline: `abc-smoke-20261227T110035Z-a335cc`.
- Playwright E2E: **5/5 passed** (42,0s), ticket WebSocket được che `[REDACTED]`.

## 27/12/2026 · Simulation / Mô phỏng · Kiểm chứng toàn bộ thay đổi workspace

Chạy `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E`: PowerShell 7/7; `ruff` đạt; `mypy app` đạt 79 file; pytest **127 passed** (một cảnh báo Starlette/httpx); ESLint, TypeScript build và Vite build đạt; Vitest **13/13**; Playwright **5/5**, gồm bàn phím và desktop/tablet/mobile. Smoke ABC `abc-smoke-20261227T104233Z-d8dd4b` hoàn tất với 12 episode Known + 12 Novel, `split_overlap_passed=true`. Đây là kiểm chứng local; không thay cho CI mới trên đúng working tree.

## 27/12/2026 · Simulation / Mô phỏng · Chẩn đoán cổng PPO trên 5 seed

Chạy `gate_diagnostic --profile research`: 15 checkpoint thật (3 chế độ × 5 seed), mỗi model học 8.192 timestep và đánh giá trên cùng 20 seed validation. Giữ nguyên AC20 (`F1 ≥ 0,15`, `availability ≥ 0,65`, mức giảm F1 tối đa 0,35 so với rules). Kết quả **0/15 qua đủ gate**. Warm-start `imitate_rank` đạt F1 ở 5/5 seed (F1 TB 0,1917) nhưng availability TB 0,5281 và 0/5 đạt 0,65; PPO lạnh không memory đạt F1 TB 0,0352; PPO lạnh có memory F1 hợp lệ TB 0,0245 (2/5 seed), availability TB 0,5770. Rules baseline F1 0,1266, availability 0,5246; `signal_rank` F1 0,1884, availability 0,5230. Mọi checkpoint bị gate từ chối và không có model nào được kích hoạt. Chi tiết phương pháp, thiếu dữ liệu và lệnh tái lập ở [GATE_DIAGNOSTIC_RESULTS.md](GATE_DIAGNOSTIC_RESULTS.md); artifact `gate-research-20261227T104423Z-ecf2d0`. Kết quả cho thấy ưu tiên tiếp theo là nghiên cứu Pareto F1–availability với reward/chi phí gián đoạn trên validation, không hạ ngưỡng sau khi xem kết quả.

## 27/12/2026 · Simulation / Mô phỏng · Hoàn thiện quy trình duyệt checkpoint, bàn phím hộp xác nhận và bằng chứng CI từ xa

Đã hoàn thiện các hạng mục còn thiếu ở nhóm tiêu chí bắt buộc AC19–20, AC29–30 và AC38:
- **Hộp xác nhận (`ConfirmDialog.tsx`)**: bổ sung đóng bằng phím `Escape`, quản lý focus khởi tạo (`initialFocus: 'cancel' | 'none'`), liên kết `aria-describedby="confirm-message"`, hỗ trợ `children` và thuộc tính `confirmDisabled` trong khi giữ tương thích ngược hoàn toàn với `ApprovalsPage` và `LayersPage`.
- **Quy trình duyệt/rollback checkpoint của Admin (`TrainingPage.tsx`)**: thay thao tác gọi API trực tiếp bằng hộp thoại xác nhận yêu cầu nhập lý do bắt buộc (tối thiểu 2 ký tự, ghi vào audit log), thông báo rõ điều kiện để mô phỏng sử dụng checkpoint (`System Layers L5` đặt `mode = ppo` và `model_id` tương ứng — `Simulation / Mô phỏng`), sửa thông báo thành công/lỗi sang tiếng Việt đầy đủ và thêm `value={m.id}` cho `<option>` chọn bằng chứng.
- **Kiểm thử tự động HTTP & UI**: bổ sung `backend/tests/integration/test_model_promotion_api.py` kiểm chứng đầy đủ RBAC (`403` cho analyst/viewer), validate lý do ngắn (`422`), chặn model bị từ chối validation (`409 PROMOTION_REJECTED`), `404 MODEL_NOT_FOUND`, duyệt `v1`/`v2`, chặn rollback sang model đang active (`409 ROLLBACK_REJECTED`), rollback sang `archived` và kiểm tra audit log; bổ sung `frontend/src/test/TrainingPage.test.tsx` (2 test) và mở rộng `frontend/src/test/App.test.tsx` (4 test).
- **Bằng chứng CI từ xa (AC38)**: GitHub Actions workflow `.github/workflows/ci.yml` trên `windows-latest` (`pytest -m "not slow"`, frontend build/test, offline smoke, Playwright E2E) đã đạt `completed/success` cho commit `c0eb6a3` ([run 51434838978](https://github.com/anh-pc/capstone-2/actions/runs/51434838978)) và các commit trước đó (`73f99a9`, `f88a133`, `61011db`, `788b1c5`).

Kiểm chứng toàn phần cục bộ bằng `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E` đạt exit 0 (1m46s):
- PowerShell `test-stop.ps1`: 7/7 đạt.
- Backend: `ruff check .` đạt, `mypy app` đạt 78 file, `pytest -q` **123 passed** trong 28,55s (tăng từ 122 → 123; còn 1 cảnh báo Starlette về `httpx` trong `fastapi/testclient.py`).
- Frontend: `eslint .` đạt, `tsc --noEmit` đạt, `vitest run` **4 file, 13 passed** (tăng từ 10 → 13), `npm run build` (`tsc -b && vite build`) đạt 83 module trong 1,46s.
- Smoke ABC offline: `abc-smoke-20261227T100603Z-56fa6f` (`git_commit=c0eb6a3`, `split_overlap_passed=true`, 12 lượt Known + 12 lượt Novel; trên Known đổi 10/64 đề xuất và 1/7 ở `repeated_anomaly`; trên Novel đổi 4/41 đề xuất; `C_minus_B_f1=0.0`, `C_minus_B_novel_f1=-0.0043`).
- Playwright E2E: **4/4 passed** (39,6s), ticket WebSocket được che `[REDACTED]`.
- Chưa kiểm chứng / giới hạn hiện tại: chưa kiểm tay giao diện trên mọi kích thước màn hình, chưa chạy Docker runtime, chưa gọi API AI trả phí thật, chưa chạy lại thí nghiệm research đa seed dài trong lượt này; ở thời điểm ghi mục này, PPO chưa vượt `min_f1 = 0.15`; research gate hoàn tất sau đó cho thấy 5/15 checkpoint warm-start đạt ngưỡng F1 nhưng 0/15 qua đủ gate vì availability. Chưa kích hoạt checkpoint; luồng duyệt/rollback được kiểm chứng bằng fixture ở API/UI.

## 24/12/2026 · Simulation / Mô phỏng · Rà soát và sửa lỗi chiến lược Blue chọn lọc, học trước Rank và khống chế duyệt tay (sau `3e479bf`, `73f99a9`)

Đã rà soát toàn bộ thay đổi ở hai commit `3e479bf` và `73f99a9` (chiến lược `rank`/`selective`/`idle`/`recover`, học trước `imitate_rank` và thí nghiệm `recall`/`imitate`) và sửa các lỗi tích hợp phát hiện được:
- **Khống chế sự cố khi Admin duyệt tay & vòng khép kín bộ nhớ chọn lọc (`selective`)**: sửa `SimulationEngine.apply_external_approved_action` để cập nhật `detected_tick`/`contained_tick`, đánh dấu `active=False` và giảm `compromise_level` cho sự cố đang hoạt động khi hành động duyệt tay `RESTRICT_TEMP`/`ISOLATE_LOGICAL` thực thi; sửa `RunManager._apply_approved_human_actions` mã hóa vector trạng thái **trước** khi áp hành động và ghi `"contained"` vào `outcome` (cả DB lẫn bank đang chạy); sửa `RunManager._execute_one_tick` đồng bộ bản ghi xác minh mới từ `engine.step()` xuống SQLite trên phiên không đóng băng và điền đúng `confidence`/`memory_influence` cho các chiến lược `rank`/`selective`/`idle`/`recover`.
- **An toàn trạng thái `MemoryBank` & API truy vấn bộ nhớ**: chuyển `selective` từ thuộc tính lớp thành tham số khởi tạo `self.selective` theo từng thực thể `MemoryBank` để tránh rò rỉ trạng thái giữa các luồng; bổ sung trường tùy chọn `selective: bool = False` trong `POST /api/memories/query`.
- **Học trước `imitate_rank` & hủy tác vụ nền**: bổ sung `should_stop` để `training_worker` hủy job sạch ngay trong giai đoạn học trước Rank; chặn `ValueError` khi `env._default_seed` không thuộc danh sách seed manifest hoặc có chỉ số `>= 200`; bật `policy.set_training_mode(True)` và `try/finally` khôi phục `False` + `zero_grad()`.
- **Đồng bộ cấu hình, so sánh run, báo cáo, trợ lý AI & đường dẫn thí nghiệm**: neo thư mục xuất mặc định của `app/experiments/{recall,imitate}.py` về `backend/experiments` kèm tùy chọn `--output` (và thêm `backend/experiments/` vào `.gitignore`); bổ sung `strategy` vào audit log tạo run, `strategy_diff` ở `GET /api/runs/compare` và hiển thị trên `ComparePage.tsx`; thêm cột `Chiến lược` ở `experiments/report.py`; thêm `imitate_rank` vào `configs/models/{small,base,deep}.yaml`, `ai/research.py` và `ResearchAssistant.tsx`; bỏ UTF-8 BOM thừa ở `frontend/src/blueStrategies.ts`.

Kiểm chứng toàn phần bằng `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E` đạt exit 0:
- PowerShell `test-stop.ps1`: 7/7 đạt.
- Backend: `ruff check .` đạt, `mypy app` đạt 78 file, `pytest -q` **122 passed** (tăng từ 118 → 122 với 4 test hồi quy mới trong `tests/integration/test_strategy_imitation_fixes.py`; còn 1 cảnh báo Starlette về `httpx` trong `fastapi/testclient.py`).
- Frontend: `eslint` đạt, `vitest run` **10 passed** (3 file test), `npm run build` (`tsc -b && vite build`) đạt trong 1,31s.
- Smoke ABC offline: `abc-smoke-20261223T204533Z-2dc4d0` (`split_overlap_passed=true`, 12 lượt Known + 12 lượt Novel; trên Known đổi 10/64 đề xuất và 1/7 ở `repeated_anomaly`; trên Novel đổi 4/41 đề xuất; `C_minus_B_f1=0.0`, `C_minus_B_novel_f1=-0.0043`).
- Playwright E2E: **4/4 passed** (38,3s), ticket WebSocket được che `[REDACTED]`.
- Chưa kiểm chứng lại trong lượt này: chạy lại thí nghiệm đa seed dài (`recall.py`, `imitate.py`, ABC research 5 seed), benchmark 1.000 episode độc lập, Docker runtime, CI từ xa và API AI trả phí thật.

## 21/12/2026 · Simulation / Mô phỏng · Đồng nhất và tối ưu mã cũ – mới (sau P0–P2 & `61011db`)

Đã rà soát và đồng nhất các điểm lệch giữa nhánh cũ (`training_worker`, `cli eval`, `run_manager`, `memory/store`, `engine`, `runner._train_ppo`, giao diện & cấu hình build) với nhánh mới P0–P2 (`ModelInnerConfig.for_job`, `ent_coef`, `repeat_rate`, chi phí cuối lượt `unresolved`/`early_loss`, checkpoint gắn `memory.json`, `splits.episode_seed` và trọng số reward theo profile):
- Backend: chuẩn hóa `_train_ppo` dùng `ModelInnerConfig.for_job`; nạp `reward_weights`/`max_ticks` theo profile và dùng `episode_seed("validation", ...)` trong `training_worker`; sửa nhánh trùng và chống treo khóa 1 job khi worker chết đột ngột; nâng cấp `cli.py eval` khôi phục `memory.json` (có `--mask-memory` cho C-off); dùng `ACTION_COST` dùng chung trong `engine.py`; sửa `expires_at_tick` theo tick gốc trong `memory/store.py`; đồng bộ bộ nhớ khi duyệt hành động con người trên phiên không đóng băng và khôi phục `tick`/thống kê trong `run_manager.py` khi resume sau restart; bổ sung `repeat_rate` và `ent_coef` trong `ai/research.py`.
- Frontend & cấu hình: bổ sung `ent_coef: 0.0` trong `configs/models/{small,base,deep}.yaml` và form `LayersPage`; thêm tùy chọn `research` ở `TrainingPage`; hiển thị `mean_availability` + `repeat_rate` và chặn `NaN` ở `TrainingEvidence`; bổ sung nhãn tiếng Việt cho `unresolved`/`early_loss`/trạng thái bộ nhớ ở `LearningResults`, `DecisionFlow` và `ResearchAssistant`; chuẩn hóa nhãn `Simulation / Mô phỏng` ở `Layout`; chặt hóa kiểu `StepRecord.payload` và chuyển `tsBuildInfoFile` vào `node_modules/.tmp/`.

Kiểm chứng toàn phần bằng `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E` đạt exit 0:
- PowerShell `test-stop.ps1`: 7/7 đạt.
- Backend: `ruff check .` đạt, `mypy app` đạt 74 file, `pytest -q` **98 passed** (tăng từ 94 → 98 với 4 test đồng bộ mới; còn 1 cảnh báo Starlette về `httpx` trong `fastapi/testclient.py`).
- Frontend: `eslint` đạt, `tsc --noEmit` đạt, `vitest run` **10 passed** (tăng từ 8 → 10), `npm run build` (`tsc -b && vite build`) đạt trong 1,31s và không làm bẩn `frontend/tsconfig*.tsbuildinfo`.
- Smoke ABC offline: `abc-smoke-20261221T085107Z-b3c9b1` (`split_overlap_passed=true`, 12 lượt Known + 12 lượt Novel; trên Known đổi 10/64 đề xuất và 1/7 ở `repeated_anomaly`; trên Novel đổi 4/41 đề xuất).
- Playwright E2E: **3/3 passed** (38,2s), ticket WebSocket được che `[REDACTED]`.
- Chưa kiểm chứng lại trong lượt này: benchmark 1.000 episode độc lập, research 5 seed dài trên tập test, Docker runtime, CI từ xa và API AI trả phí thật.

## 19/12/2026 · Simulation / Mô phỏng · Kết quả triển khai P0–P2

Đã thêm hai khoản phạt cuối lượt, cấu hình entropy PPO, tỷ lệ lặp đề xuất, giới hạn dung lượng và khôi phục bank theo checkpoint. Giữ hai khoản phạt và entropy ở 0 theo validation. Bank mặc định 256 bản ghi. [Kết quả và cách chạy lại](REWARD_PPO_MEMORY_AUDIT.md).

Bốn đối chứng dùng lại 75 kịch bản, tổng 2.100 lượt đánh giá. Chưa có biến thể giảm bỏ sót ổn định. PPO có Memory bỏ sót 89,91%, luật 49,70%. Khôi phục thành công cả ba checkpoint smoke và đồng hồ 1.024, 1.536, 2.048 tick.

Backend đạt 94 test ở workspace và 87 test khi chỉ lấy mã commit. Chênh lệch đến từ thay đổi sẵn có ngoài phạm vi commit. Ruff đạt trên 17 file Python, mypy đạt 74 file app. Còn cảnh báo Starlette về httpx. Chưa kiểm tra UI hay E2E trong đợt này.

## 19/12/2026 · Simulation / Mô phỏng · Reward, PPO, Immune Memory

Đã sửa seed và vòng điều chỉnh batch của worker, trọng số profile thí nghiệm, xử lý hết hạn xung đột, bảo vệ bank đóng băng, chuẩn hóa vector lớn và ID bằng chứng duyệt trễ. 38 test liên quan ban đầu và 49 test cuối đạt. Ruff và mypy đạt. Còn cảnh báo Starlette về httpx.

[Đối chứng 2×2 và đề xuất chờ duyệt](REWARD_PPO_MEMORY_AUDIT.md) dùng 5 seed × 4.096 bước, 525 lượt validation. C thay đổi 19/103 đề xuất khi gặp lại mẫu bất thường, tất cả ở seed 44. Bỏ sót C 89,91%, B 85,88%, luật 49,70%. Phạt cooldown 0,15 chưa cải thiện các chỉ số chính. Giữ mặc định 0. Chưa thay đổi thiết kế hoặc đưa mô hình vào sử dụng.

## 19/12/2026 · Simulation / Mô phỏng · Lý do kết thúc episode

Manifest ABC và forgetting mới có `end_reasons` cho từng điều kiện. [Phương pháp và cách đọc](EXPERIMENTS.md#episode-end-reasons). Không sửa các kết quả cũ.

Chạy hai lần các bước của `scripts/test.ps1 -E2E` trong hai bản sao mới của workspace, dùng phụ thuộc cục bộ và AI offline để giữ DB E2E cùng bản build cũ. Trước thay đổi có 66 pytest, sau thay đổi có 69 pytest. Cả hai lần đều đạt 7 ca PowerShell, 8 Vitest, 3 Playwright, Ruff, mypy, ESLint, TypeScript, build frontend và smoke ABC. Còn cảnh báo Starlette về httpx trong TestClient và cảnh báo màu log của Node. Không chạy benchmark dài, CI từ xa hay API thật.

Đợt smoke mới có 24/24 lượt đánh giá kết thúc do tài sản trọng yếu bị xâm phạm trong mô phỏng. Mẫu nhỏ, chưa suy rộng sang hồ sơ research. Đề xuất đối chiếu thời điểm kết thúc với các hành động chờ duyệt và cooldown trên validation.

## 19/12/2026 · Simulation / Mô phỏng · Giới hạn truy xuất

Thí nghiệm → Học tiếp → Giới hạn truy xuất bộ nhớ. Các lần chạy mới so sánh 1, 4, 16 và toàn bộ trên cùng mốc đã giữ. Tải CSV bộ nhớ để kiểm tra. Xem [phương pháp và kết quả](EXPERIMENTS.md#retrieval-budget). Chưa thay model ứng dụng hay giới hạn kho lưu trữ.

Kiểm thử scripts/test.ps1 -E2E đạt 59 pytest (1 cảnh báo Starlette), 6 Vitest, 3 Playwright, lint, mypy, build và smoke ABC. Sau chỉnh hàng toàn bộ để lấy trực tiếp số liệu từ mốc gốc, chạy lại ESLint, Vitest 7 và build đạt. Chưa chạy lại Playwright sau chỉnh sửa cuối.

## 19/12/2026 · Simulation / Mô phỏng · Đánh giá PPO và bộ nhớ

Kiểm tra cục bộ bằng `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E` đạt 58 pytest (1 cảnh báo Starlette), 6 Vitest, 3 Playwright, Ruff, mypy, ESLint, build và smoke ABC. Chưa kiểm chứng Docker, CI từ xa, API thật hay toàn bộ roadmap.

Trong Thí nghiệm → Học tiếp, chọn bước PPO và mức phạt, xem từng mốc rồi tải CSV. So sánh F1 của mốc giữ lại với ứng viên cuối. Chưa thay model đang chạy.

Từ backend chạy `uv run --offline python -m app.experiments.runner --suite forgetting --profile research --timesteps 4096 --cooldown-penalty 0.15` rồi đối chiếu mức 0. Hai lần thăm dò cùng 1 seed và 15 episode validation mỗi mốc trước khi bổ sung kiểm tra xung đột lặp lại. Mức 0 giữ mốc 0 với F1 0,0413 (forgetting-research-20261219T085733Z-c45589). Mức 0,15 giữ mốc 2 với F1 0,0411 (forgetting-research-20261219T085753Z-cc2af4). Khả dụng cùng 0,5465. Giữ mặc định 0. Xem artifacts/experiments/<id>/summary.json và checkpoints/round-* trên máy chạy.

Smoke abc-smoke-20261219T090356Z-f14920 ghi nhận 10/64 tick quen và 4/41 tick mới đổi đề xuất khi che bộ nhớ. F1 C trừ B trên tập quen bằng 0 với 1 cặp hợp lệ. Chưa đủ bằng chứng về hiệu quả.

## Hiện tại · Trợ lý nghiên cứu AI · Simulation / Mô phỏng

Bổ sung ba tác vụ tư vấn trên UI và API, tải báo cáo TXT, kiểm quyền phiên riêng, lọc dữ liệu và giới hạn thử lại. Xem [hướng dẫn](API_AI.md). Chưa chọn nhà cung cấp. Dùng Offline, Mock và HTTP giả lập. Không kết nối API AI thật, không thay đổi PPO hay bộ nhớ qua trợ lý. Chưa kiểm chứng API native, phí thật và hạn mức khi có nhiều yêu cầu đồng thời.

Kết quả `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E` exit 0. PowerShell 7, pytest 54 (1 cảnh báo Starlette), Vitest 5, Playwright 3. Ruff, mypy 72 file, ESLint, TypeScript, build và smoke ABC đạt. Không chạy lại benchmark độc lập hoặc research dài trong lượt trợ lý AI.

## Lịch sử 18/12/2026 · Simulation / Mô phỏng

Đã triển khai cả bốn phần theo lựa chọn D. [Kết quả, giới hạn và lệnh chạy](PPO_MEMORY_RESULTS.md). Đã chạy smoke rồi research cho ABC, forgetting và arch. Mỗi tập ABC có 1.000 seed tình huống và 4.000 lượt đánh giá. Chỉ 2/5 cặp F1 quen và 1/5 cặp F1 mới đủ hai vế khi so C với B. Giữ checkpoint gốc trong thí nghiệm học tiếp. Không thay model đang hoạt động.

`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E` exit 0. PowerShell 7, pytest 47, Vitest 5, Playwright 2. Ruff, mypy, ESLint, TypeScript và build qua. Có một cảnh báo Starlette/httpx. Smoke cuối `abc-smoke-20261218T150624Z-154bd5`. Chưa kiểm tay toàn bộ UI, clone sạch, benchmark độc lập, Docker và AI thật trong lượt này.

Ưu tiên tiếp theo là phân tích F1 thiếu, tỷ lệ bỏ sót và hành động bị chặn trên validation. Chưa dùng các tập test vừa đo để tinh chỉnh. Ghi thêm lý do kết thúc từng episode trong manifest khi mở rộng.

## Lịch sử trước nâng cấp D ngày 18/12/2026

Đã nâng cấp prompt, giữ 44 AC và thêm phép đo đề xuất PPO khi che bộ nhớ trên cùng trạng thái của C. Xem [phương pháp và kết quả](EXPERIMENTS.md#so-sanh-cung-trang-thai). Từ backend chạy `uv run --offline ruff check .`, `uv run --offline mypy app`, `uv run --offline pytest -q` đều đạt (39 test, 1 cảnh báo Starlette). Lệnh `uv run --offline python -m app.experiments.runner --profile smoke --suite abc` tạo `abc-smoke-20261218T143836Z-222b09`. Trên tập quen có 2/100 tick khớp đổi đề xuất, riêng họ lặp lại là 0/8. Chưa chạy lại research, benchmark, frontend hay E2E sau thay đổi này.

Kế tiếp kiểm tra nhãn gián tiếp AC13, sửa manifest AC33 trước khi tái lập nghiên cứu. Các vấn đề AC32–37 được ghi ở đầu AC_MATRIX. Các kết quả dưới đây thuộc phiên bản trước.

## Lịch sử khởi tạo

## Tiến độ ghi nhận trước khi nâng cấp prompt
- Đã hoàn tất triển khai toàn bộ hệ thống Backend, Frontend, CLI, PowerShell scripts (UTF-8 BOM), CI workflow, kiểm thử unit/integration/contract/Vitest/Playwright E2E, tài liệu chuyên sâu và chạy xong toàn bộ thực nghiệm luận án (`abc` 5 seed × 200 ep, `arch`, `forgetting`) + `benchmark.ps1` trực tiếp trên máy đích Dell Vostro 15 3510 (i5-1135G7, RAM 23.74 GiB).

## Lệnh đã chạy & kết quả thực
- `uv run ruff check .`: PASS (`All checks passed!`).
- `uv run mypy app`: PASS (`Success: no issues found in 71 source files`).
- `uv run pytest -q`: PASS (**36 passed**).
- `npm run lint` / `npx tsc --noEmit` / `npx vitest run` / `npm run build`: PASS (0 lỗi, 0 cảnh báo, 3/3 Vitest, build `dist/` 2.44s).
- `npx playwright test`: PASS (`1 passed`, 31.1s).
- `uv run python -m app.cli train --profile smoke --timesteps 1024`: PASS (`train_seconds=1.635s` ≈ 626.3 env-steps/s, model `ppo-smoke-s42-0d9464bb`).
- `uv run python -m app.experiments.runner --profile research --suite abc`: PASS (`abc-research-20261217T170711Z-2e32ba`, 5 seeds × 200 ep = 1.000 ep/điều kiện trên Known & Novel).
- `uv run python -m app.experiments.runner --profile research --suite arch`: PASS (`arch-research-20261217T171320Z-3c7fe4`, Small 9,673 / Base 23,401 / Deep 46,857 params).
- `uv run python -m app.experiments.runner --profile research --suite forgetting`: PASS (`forgetting-research-20261217T171405Z-4aeec8`).
- `scripts\benchmark.ps1`: PASS (`benchmark_20261217T171527Z.json`: 1.000 ep eval trong 15.999s, `.venv` 763.13 MB, `artifacts` 2.48 MB).
- Kiểm chứng bản sao clone sạch trong đường dẫn có dấu cách (`D:\cyber immune clone`): `setup.ps1` + `test.ps1` + `start.ps1`/`/ready`/`stop.ps1` + `demo.ps1 -NoBrowser`/`/ready`/`stop.ps1` đều PASS (exit 0) và đã dọn dẹp thư mục tạm.

## Đánh giá lịch sử theo prompt cũ
- Toàn bộ AC bắt buộc **AC01–AC40** đã triển khai và kiểm chứng (ghi chú rõ AC22/AC24 kiểm chứng bằng MockTransport/Offline, chưa gọi API AI trả phí thật).
- Phần nên có: **AC42**, **AC43** Đạt; **AC41** Đạt ở tầng Lab Adapter unit test, Chưa kiểm chứng Docker runtime do máy không cài Docker; **AC44** đã tài liệu hóa quy trình mở rộng native adapter (Chưa đạt vì chưa có tài liệu nhà cung cấp cụ thể).

## Kiểm tra lại ngày 18/12/2026 (Simulation / Mô phỏng)
Kết luận AC01–40 ở trên là báo cáo cũ. Lần này scripts/test.ps1 -E2E exit 0 sau khi sửa lỗi CP1252 ở runner và CLI seed. PowerShell 7 ca, pytest 36 (1 cảnh báo Starlette), Vitest 3, Playwright 1 (31,0 giây), lint, typecheck, build và abc-smoke-20261218T142906Z-326835 đều qua. Start/ready/stop cổng 18763 thành công. Chưa chạy lại clone sạch, benchmark, nghiên cứu dài, Docker, AI thật hay kiểm tay toàn bộ UI. Đã che ticket trong cả hai dòng log WebSocket của E2E. Đã bổ sung BOM và kiểm tra cú pháp setup.ps1.


## 19/12/2026 · Simulation / Mô phỏng · Chẩn đoán F1

Backend thêm diagnostics và episode_endings cho kết quả đánh giá mới. Pytest 54 → 55 đạt, 1 cảnh báo Starlette. Chưa chạy lại research. Giữ nguyên PPO và F1.

## 21/12/2026 · Simulation / Mô phỏng · Blue phản ứng sớm (offline)

Chạy từ gốc sau khi setup bằng PowerShell

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.experiments.recall
```

Không đổi mặc định ứng dụng. Base PPO 1.024 bước mỗi seed 42–46, 20 Known và 20 Novel mỗi seed, tối đa 60 tick. Mỗi nhóm chạy 200 episode, tổng 1.600, manifest đạt kiểm tra đầu vào. Trung bình đều 10 khối seed × split, mỗi khối 20 episode. Các nhánh có thể kết thúc khác tick. Không so trực tiếp với số validation cũ.

| Nhóm | Bỏ sót Known % | Novel % | Chung % | FPR % | Availability % |
|---|---:|---:|---:|---:|---:|
| A luật |53.548|36.278|44.913|0|54.359|
| B PPO |98.548|100|99.274|6.362|56.783|
| C PPO |99.838|97.114|98.476|4.102|56.356|
| C_off |99.678|97.602|98.640|3.952|56.474|
| Guard |53.214|36.096|44.655|3.077|51.028|
| H |41.348|23.980|32.664|2.108|50.589|
| H_off |53.214|35.994|44.604|3.017|50.897|
| Low |37.834|22.128|29.981|1.847|50.681|

H dùng PPO C và bank riêng từ 12 episode luật trên train mỗi seed, đóng băng trước test. Ưu tiên RESTRICT_TEMP mô phỏng từ điểm 0,60 hoặc 0,39 nếu tài sản dẫn đầu duy nhất khớp cosine ≥ 0,90. Guard giữ cùng bank và PPO, tắt riêng phản ứng sớm. H_off che toàn bộ Memory. Low che Memory và dùng 0,39 cố định. H giảm bỏ sót ở 10/10 khối so với Guard và H_off, nhưng Low tốt hơn trung bình cả ba chỉ số. C gốc chỉ giảm 0,164 điểm phần trăm so với C_off. Chưa chứng minh PPO tự học cách dùng Memory tốt hơn luật.

C đổi 190/3635 đề xuất cùng trạng thái, 76/2618 khi hit, 14/208 trên repeated_anomaly. H lần lượt 2522/6222, 2486/5775 và 80/404. Khống chế repeated_anomaly của H và Low cùng 339/404, H_off 290/370. Mẫu số khác do quỹ đạo khác. Lượt thăm dò trước dùng bank PPO và kịch bản khác, không gộp. Chỉ thử offline, chưa triển khai UI hay lưu checkpoint. Xem backend/recall-evidence/results.json và manifest.json.

## 21/12/2026 · Simulation / Mô phỏng · Ưu tiên theo điểm bất thường

Từ backend chạy .\.venv\Scripts\python.exe -m app.experiments.recall --ranked. Thay cờ bằng --signals hoặc --retry để tái lập hai thử nghiệm trước. Mỗi lần ghi lại results.json và manifest.json trong thư mục tương ứng. Các block test 200–204, 300–304 và 400–404 tách biệt. Tổng 4.000 lượt, ba manifest đạt. Mỗi nhóm 200 lượt, trung bình đều 10 khối Known/Novel × 5 seed. Chỉ so trong cùng lượt chạy.

--signals (2.000 lượt) cho Signal bỏ sót 31,817%, Low 30,135%. --retry (1.000) cho Retry 28,942%, Signal_off 28,937%. Đề xuất lại với tài sản bị hạn chế không cải thiện trung bình.

--ranked (1.000 lượt) dùng luật ưu tiên tài sản tự do theo điểm bất thường sau khi lọc bằng tín hiệu lỗi hoặc đặc quyền. Khi không có mục tiêu cấp bách, đề xuất phục hồi tài sản hạn chế có tín hiệu yếu. Ngưỡng thiết kế theo mô phỏng. Không đọc nhãn ẩn, không thay PPO hoặc mặc định ứng dụng.

| Nhóm | Bỏ sót % | FPR % | Availability % |
|---|---:|---:|---:|
| H |30.464|2.093|49.383|
| Low |28.082|1.887|49.508|
| Signal_off |28.387|0|54.779|
| Rank |26.891|0.005|54.646|
| Rank_off |26.891|0|54.646|

Rank_off giảm bỏ sót so với Low ở 7/10 khối, hòa 2, kém 1. Rank đổi 6/6544 đề xuất, 6/6071 khi khớp và 0/416 trên repeated_anomaly. Memory chưa giúp giảm bỏ sót. Chưa chứng minh khả năng tổng quát ngoài bộ sinh mô phỏng. Backend 106 test đạt trước Rank, sau Rank 9 test module đạt, Ruff và mypy module đạt. Còn cảnh báo Starlette/httpx.

## 21/12/2026 · Simulation / Mô phỏng · Phục hồi và đối chứng

Sửa luật tránh dùng kinh nghiệm của tài sản dẫn đầu nếu xử lý hòa điểm chọn tài sản khác. Tách các nhóm thí nghiệm, bỏ huấn luyện không dùng, khóa chọn một chế độ và tạo thư mục UTC mới cho mỗi lần chạy. Các đường dẫn cố định cũ chỉ còn là bằng chứng lịch sử. Từ backend chạy .\.venv\Scripts\python.exe -m app.experiments.recall --recovery hoặc --idle. Các chế độ này dùng luật, không huấn luyện PPO. Bank từ 12 lượt train mỗi block, đóng băng khi đo. Không đổi mặc định ứng dụng.

Recovery 600 lượt, Rank_off và Recover_off có availability 55,291% và 63,756%, bỏ sót 27,634% và 28,081%. Idle chạy 800 lượt độc lập trên 200 kịch bản ghép cặp mỗi nhóm, block 600–604. Cả hai manifest đạt. Trung bình 10 khối, 5 seed × Known/Novel. TTR chỉ tính sự cố đã phục hồi.

| Idle suite | Bỏ sót % | FPR % | Availability % | TTR tick |
|---|---:|---:|---:|---:|
| Rank_off |27.061|0|54.203|5.388|
| Recover_off |27.458|0|63.070|5.438|
| Idle |27.382|0.008|61.917|5.247|
| Idle_off |27.382|0|61.927|5.245|

Idle thay đổi 3/6515 đề xuất so với che Memory, 3/6134 khi khớp, 0/458 repeated_anomaly. Chưa giảm bỏ sót. Không suy rộng ngoài bộ sinh mô phỏng. scripts/test.ps1 -E2E exit 0, 110 test backend, mypy 75 file, Ruff, frontend, build, smoke, 3 E2E và 7 kiểm thử dừng tiến trình đạt. Còn cảnh báo Starlette/httpx. AI mock, chưa chạy Docker, CI từ xa hoặc AI thật.

## 21/12/2026 · Simulation / Mô phỏng · PPO học trước, Memory chọn lọc và Dashboard

Trong cấu hình Model, bật Học trước từ Rank, áp dụng phiên bản rồi tạo job mới. Mặc định imitate_rank=false. Học bắt chước trên 40 episode train với Memory bị che, 35 epoch Adam, sau đó học PPO. Không dùng nhãn ẩn làm đầu vào. Không tự kích hoạt checkpoint. Trang Mô phỏng cho chọn cấu hình đang hoạt động, Rank, Rank + Memory chọn lọc, Idle hoặc Recover. Tổng quan hiển thị chiến lược. Các luật riêng theo phiên vẫn qua L6 và L7. Chế độ chọn lọc cần L4 bật, top_k ≥ 2, kinh nghiệm đã xác minh có bằng chứng, đã khống chế, availability ≥ 0,75, ít nhất hai bản ghi khớp cosine ≥ 0,90 và mọi bản ghi khớp mạnh đều đề xuất RESTRICT_TEMP. Đây là tiêu chí kinh nghiệm, chưa phải ước lượng tác động nhân quả.

Từ backend chạy .\.venv\Scripts\python.exe -m app.experiments.imitate. Bằng chứng trong backend/experiments/imitate. Lượt 20261221T145036203326Z chỉ kiểm đồng thuận. Lượt 20261221T151128808422Z thêm lọc kết quả, dùng block mới 710–714 và là nguồn bảng dưới. Mỗi lượt 1.200 episode, 200 mỗi nhóm, 5 seed 42–46 × 2 split × 20 kịch bản. Hai manifest đạt. Trung bình đều 10 khối, 5/5 cặp trên mỗi split cho bỏ sót. PPO Base 1.024 bước mỗi seed, thêm 40 episode giáo viên cho Warm. Thời gian huấn luyện trung bình C 2,58s, Warm 4,80s trên máy này. Không so theo ngân sách tính toán bằng nhau.

| Nhóm | Bỏ sót % | FPR % | Availability % |
|---|---:|---:|---:|
| C PPO |98.080|4.037|59.130|
| Warm |41.043|0.089|57.431|
| Warm_off |40.371|0.032|57.718|
| Rank có Memory thường |27.618|0.006|57.257|
| Selective |27.618|0.003|57.257|
| Selective_off (Rank trên UI) |27.618|0|57.264|

Warm đổi 751/6252 đề xuất, 720/5894 khi khớp, 17/440 repeated_anomaly. Selective đổi 1/6269, 1/5052 khi khớp và 0/441 trên repeated_anomaly. Chưa có bằng chứng Memory giảm bỏ sót. Warm giảm bỏ sót so với C cả 10 khối nhưng thua Rank. Đánh giá dùng bộ nhớ train đóng băng, phiên Dashboard dùng dữ liệu mô phỏng trong DB. Bộ chạy nghiên cứu không xuất checkpoint triển khai. Chưa kiểm tay chu trình áp dụng phiên bản mới đến duyệt PPO.

scripts/test.ps1 -E2E exit 0, PowerShell 7, pytest 118, mypy 78 file, Vitest 10, Playwright 4, Ruff, ESLint, TypeScript, build và smoke abc-smoke-20261221T151356Z-ecd3d5 đạt. Cảnh báo Starlette/httpx. AI mock. Chưa chạy CI từ xa hoặc Docker.
