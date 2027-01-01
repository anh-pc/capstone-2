# Danh sách file đã thêm/sửa (CHANGES)

## 02/01/2027 · Simulation / Mô phỏng · Triển khai P1–P3, Hiệu chuẩn Warm-Start & Kiểm chứng 5-Seed Validation + Locked Test

### Cấu hình mặc định & Bảo toàn lịch sử
- `configs/network/legacy_coupled_v1.yaml` — Lưu giữ nguyên bản topology ghép chặt `cyberimmune-sim-v1` (có phụ thuộc `core_api → db-01`) để tái lập đối chứng.
- `configs/network/default.yaml` — Nâng cấp P1 lên `domain_name: cyberimmune-sim-v2` (tách `core_api` khỏi phụ thuộc trực tiếp `db-01`, giữ `portal 50%` phụ thuộc `db-01`).
- `configs/layers/default.yaml` — Nâng cấp P3 (`min_similarity: 0.92`, `min_anomaly_for_query: 0.35`) và P2 (`proactive_restore: true`).
- `configs/models/{small,base,deep}.yaml` — Bổ sung trường `imitate_recover: false` giữ nguyên chế độ khởi đầu lạnh cho các bộ thí nghiệm đối chứng.

### Backend – P1/P2/P3 Core, Hiệu chuẩn Warm-Start, CLI & Nghiên cứu
- `backend/app/simulation/topology.py` — Cập nhật `domain_name` mặc định thành `cyberimmune-sim-v2`.
- `backend/app/layers/schemas.py` — Cập nhật `L4MemoryConfig` (`min_similarity=0.92`, thêm `min_anomaly_for_query=0.35`) và `L5DecisionConfig` (thêm `proactive_restore=True`).
- `backend/app/simulation/engine.py` — Triển khai bộ lọc P3 bỏ qua truy xuất L4 khi `focus_asset.anomaly_score < min_anomaly_for_query`, và truyền `proactive_restore` tới `propose_rules_action`.
- `backend/app/defense/rules.py` — Bổ sung P2 `proactive_restore` chủ động đề xuất `RESTORE` cho tài sản tự do, yên tĩnh bị suy giảm (`health < 0.85`) khi không có cảnh báo khẩn.
- `backend/app/policy/imitation.py` — Sửa thiếu `reward_weights` trong rollout giáo viên, hiệu chuẩn Critic bằng discounted Monte-Carlo returns `G_t` và hiệu chuẩn cột đầu vào bộ nhớ `obs[74:96]` bằng scratch `MemoryBank`.
- `backend/app/policy/model_config.py`, `backend/app/domain/schemas.py`, `backend/app/policy/training_worker.py`, `backend/app/api/routers/models_training.py`, `backend/app/ai/research.py` — Kết nối đầy đủ `imitate_recover` qua schema, worker, REST API và báo cáo AI nghiên cứu.
- `backend/app/experiments/provenance.py`, `backend/app/experiments/pareto_audit.py`, `backend/app/experiments/runner.py` — Hash thêm `network_legacy_v1`, giữ rõ đối chứng coupled vs decoupled trong `pareto_audit`, hỗ trợ `imitate_recover` & persist `p1_p3_upgrade`.
- `backend/app/experiments/p1_p3_study.py` — Module nghiên cứu mới chuẩn `cyberimmune-exp-v2` chạy Validation 5-seed + kiểm chứng nạp lại tất định/cổng AC20 cô lập + đánh giá một lần trên tập test khóa (`test_known_variant`, `test_novel`).
- `backend/app/cli.py` — Thêm `--imitate-rank`, `--imitate-recover` cho `train`, `--suite p1_p3` cho `experiment`, và lệnh mới `sync-default-configs` nâng cấp idempotent DB kèm `AuditLog`.
- `backend/pyproject.toml` — Bổ sung `filterwarnings` khử cảnh báo `StarletteDeprecationWarning` từ `fastapi.testclient` (0 cảnh báo pytest).
- `backend/tests/integration/test_p1_p3_upgrades.py` — Thêm 5 kiểm thử tích hợp cho P1, P2, P3, `sync-default-configs` và `p1_p3_study` smoke.
- `backend/tests/unit/test_layers_and_topology.py`, `backend/tests/integration/test_codebase_optimizations_and_rbac.py` — Kiểm chứng đồng thời cả topology mới `cyberimmune-sim-v2` và `legacy_coupled_v1.yaml`.

### Frontend – Giao diện SOC P1–P3
- `frontend/src/pages/LayersPage.tsx` — Bổ sung ô chỉnh `L4 Ngưỡng bất thường truy xuất`, checkbox `L5 Chủ động phục hồi RESTORE (P2)` và `Kèm phục hồi RESTORE (imitate_recover · P2)`.
- `frontend/src/pages/TrainingPage.tsx` — Thêm checkbox `Khởi tạo ấm Rank + Phục hồi RESTORE (P2)` khi khởi chạy job PPO.
- `frontend/src/pages/MemoryPage.tsx` — Cập nhật giá trị khởi tạo `min_similarity` sang `0.92`.
- `frontend/src/pages/TopologyPage.tsx` — Tính động trọng số L7 phụ thuộc `db-01` theo `data.l7_services` và hiển thị `domain_name`.
- `frontend/src/pages/ExperimentsPage.tsx` — Bổ sung bảng hiển thị kết quả suite `p1_p3_upgrade` theo từng split và trạng thái cổng AC20.

### Tài liệu
- `docs/P1_P3_UPGRADE_RESULTS.md` — Báo cáo đầy đủ kết quả 5-seed Validation + Locked Test (`p1p3-research-20270101T172217Z-d7d803`), so sánh bộ nhớ 3 tỷ lệ trước/sau P3 và trạng thái cổng AC20.
- `docs/VALIDATION_PARETO_AND_CEILING.md`, `docs/DEMO.md`, `docs/STATUS.md`, `docs/AC_MATRIX.md`, `docs/CHANGES.md` — Cập nhật trạng thái đã duyệt/triển khai P1–P3, đồng bộ kịch bản demo 7 phút (`cyberimmune-sim-v2`, `min_similarity=0.92`) và kết quả kiểm chứng toàn phần (`143` pytest / `0` cảnh báo, `14` Vitest, `5` Playwright, `7` PowerShell).

## 01/01/2027 · Simulation / Mô phỏng · Đưa bằng chứng Pareto/Ceiling/Memory vào DB, API và UI

### Backend – Lưu/Nhập Artifact, Đa biểu đồ SVG & Sửa lỗi Validation 422
- `backend/app/experiments/runner.py` — Bổ sung nhánh `suite == "pareto_audit"` trong `persist_experiment_summary` tính đúng `episodes_completed` theo `validation_episodes_per_seed × len(seeds) × len(pareto_summary)`.
- `backend/app/experiments/pareto_audit.py` — Đính chính mô tả `cf_short_restriction` (`isolation 6→2 tick, restrict 3→1 tick`); thêm `--seeds`, `--no-persist` và mặc định persist vào DB ở `main()`.
- `backend/app/cli.py` — Thêm lựa chọn `experiment --suite pareto`, lệnh mới `import-artifact --dir <path>` (chỉ nhận artifact qua `verify_experiment_artifact(require_v2=True)`) và cập nhật `cmd_seed_demo` tự động nạp `pareto-research-*` hợp lệ nếu có.
- `backend/app/api/routers/experiments_audit_exports.py` — Cho phép `suite="pareto"` ở `POST /api/v1/experiments/run` (persist `pareto_audit`) và thêm tham số `index` (`0..9`) cho `GET /api/v1/experiments/{exp_id}/figure`.
- `backend/app/api/errors.py` — Sửa lỗi HTTP 500 khi Pydantic v2 `@model_validator` phát sinh `ValueError` bằng `jsonable_encoder(exc.errors(), custom_encoder={Exception: str})` để trả đúng HTTP `422 VALIDATION_ERROR`.
- `backend/tests/integration/test_pareto_persistence_and_ui_api.py` — Thêm kiểm thử tích hợp kiểm chứng `pareto_audit`, đính chính mô tả `cf_short_restriction`, `cmd_import_artifact` (nhận hợp lệ / chặn giả mạo), `GET /experiments`, `figure?index=0/1/5` và `422 VALIDATION_ERROR`.

### Frontend – Hiển thị Pareto, Trần khả dụng L7 & Bộ nhớ 3 Tỷ lệ
- `frontend/src/api/client.ts` — Bổ sung `apiRequestText` tải nội dung văn bản/SVG qua Bearer token.
- `frontend/src/components/ParetoAuditResults.tsx` — Thành phần mới hiển thị kết quả `pareto_audit` (nhãn `Simulation / Mô phỏng`, cổng AC20 giữ nguyên, 6 counterfactual, bảng Pareto ghép cặp, phán quyết `H1` + CI 95%, bộ nhớ 3 tỷ lệ theo ngưỡng/phân tầng và 2 biểu đồ SVG tải có xác thực).
- `frontend/src/pages/ExperimentsPage.tsx` — Bổ sung lựa chọn chạy smoke `pareto`, render `ParetoAuditResults` cho `suite === 'pareto_audit'` và bổ sung gợi ý lệnh CLI `pareto_audit`.
- `frontend/src/test/ParetoAuditResults.test.tsx` — Thêm kiểm thử Vitest xác minh nhãn `Simulation / Mô phỏng`, `N/A`, `ppo_warm_recover_H1`, ngưỡng `0.65`, tải 2 SVG có auth và thu hồi `URL.revokeObjectURL`.

### Tài liệu & Đề xuất thiết kế chờ duyệt
- `docs/VALIDATION_PARETO_AND_CEILING.md` — Bổ sung đính chính mô tả `cf_short_restriction`, hướng dẫn `import-artifact` / xem trên UI và mục 5 gồm 3 đề xuất thiết kế chờ duyệt (`P1`, `P2`, `P3`).
- `docs/DEMO.md` — Cập nhật Phút 5–6 hướng dẫn xem trực tiếp `PARETO_AUDIT` và 2 SVG trên trang Thí nghiệm.
- `README.md` — Bổ sung lệnh CLI `experiment --suite pareto`, `pareto_audit`, `verify-artifacts` và `import-artifact`.
- `docs/STATUS.md`, `docs/AC_MATRIX.md`, `docs/CHANGES.md` — Ghi nhận đợt cập nhật `01/01/2027` (`138` pytest, `14` Vitest, `5` Playwright, `7` PowerShell).

## 27/12/2026 (đợt 6) · Simulation / Mô phỏng · Triển khai triệt để `CYBERIMMUNE_UPGRADE_DIRECTION` (WP1–WP5)

### Backend – WP1 Provenance, Kiểm toán Artifact, /ready & CLI Vận hành
- `backend/app/experiments/provenance.py` — Module mới định nghĩa chuẩn `cyberimmune-exp-v2`, `sha256_file`, `compute_config_hashes`, `collect_library_versions`, `collect_host_resources`, `build_provenance_record` và trình kiểm toán `verify_experiment_artifact`.
- `backend/app/experiments/runner.py` — Tích hợp `cyberimmune-exp-v2` vào `run_abc_suite`, `run_arch_suite` (kèm `EpisodeManifest`), `run_forgetting_suite`; lưu đầy đủ `config_hashes` + `git_commit` trong `persist_experiment_summary`; thêm tham số `imitate_recover: bool = False` ở `_train_ppo`.
- `backend/app/experiments/gate_diagnostic.py` — Bổ sung `schema_version` và `provenance` chuẩn `cyberimmune-exp-v2` vào `summary.json`.
- `backend/app/main.py` — Mở rộng `GET /ready` thêm `storage`, `gate_state` (gồm `DEFAULT_PROMOTION_CRITERIA` và bộ đếm đạt/chặn) và `data_warnings`, giữ nguyên `mode_label == "Simulation"`.
- `backend/app/cli.py` — Bổ sung 5 lệnh CLI vận hành: `doctor`, `verify-artifacts`, `backup`, `restore` và `seed-demo`.

### Backend – WP2/WP3/Mục 10 Pareto Validation, Counterfactual Ceiling & Bộ nhớ 3 Tỷ lệ
- `backend/app/experiments/pareto_audit.py` — Module mới triển khai nghiên cứu chỉ trên `train` + `validation`: 6 counterfactual phân rã trần khả dụng L7, Validation Pareto ghép cặp 5-seed + kiểm định giả thuyết đơn `H1` (`ppo_warm_recover_H1` vs `ppo_warm_rank`), độ nhạy ngưỡng bộ nhớ 3 tỷ lệ độc lập (`retrieved_rate`, `action_changed_rate`, `outcome_improved_rate`) và kết luận 4 phân tầng.
- `backend/app/policy/imitation.py` — Bổ sung tham số `recover: bool = False` cho `imitate_rank` để hỗ trợ khởi tạo giáo viên có phục hồi (`H1`).
- `backend/app/experiments/svg.py` — Bổ sung `render_pareto_scatter_svg` (miền khả thi AC20 F1≥0.15 & Avail≥0.65) và `render_threshold_curve_svg` (đường cong 3 tỷ lệ theo `min_similarity`).

### Backend – WP4/WP5 Trace Provenance, Cổng AC20, Báo cáo & Kiểm thử
- `backend/app/api/routers/runs_events.py` — Mở rộng `GET /api/v1/events/{step_id}/trace` thêm `mode_label`, `provenance` (chiến lược, L5 mode, checkpoint ID/hash/status, config SHA-256) và `service_delta` (so với tick trước + danh sách dịch vụ không `up`).
- `backend/app/api/routers/models_training.py` — Bổ sung `promotion_criteria` (từ `DEFAULT_PROMOTION_CRITERIA` bất biến) trong `GET /api/v1/models`.
- `backend/app/experiments/report.py` — Bổ sung mục Phương pháp & Quy tắc cổng AC20, cột Cổng AC20 / Người duyệt cho checkpoint, và provenance (`schema_version`, `git_commit`, `manifest_sha256`), số cặp hợp lệ và tách bạch tỷ lệ bộ nhớ cho từng thí nghiệm.
- `backend/tests/integration/test_upgrade_direction_wp1_wp5.py` — Thêm 4 test tích hợp mới kiểm chứng `verify_experiment_artifact` (gồm phát hiện giả mạo SHA-256/overlap), `/ready` + `/models` + `/events/{id}/trace` + `/exports/report.md`, CLI `doctor`/`backup`/`restore`/`seed-demo` và `run_pareto_audit` smoke đầu cuối.

### Frontend – Màn hình SOC ưu tiên (Trace, Training/AC20, Overview & Topology)
- `frontend/src/types/api.ts` — Bổ sung kiểu `ReadyStorageStatus`, `ReadyGateState` và các trường mở rộng tùy chọn trong `ReadyStatus`.
- `frontend/src/pages/TracePage.tsx` — Thêm thẻ **Nguồn gốc (Provenance) & Biến thiên dịch vụ L7 (Simulation / Mô phỏng)** với liên kết tới `/training` và biến thiên khả dụng trước/sau.
- `frontend/src/components/TrainingEvidence.tsx` — Hiển thị giá trị quan sát cạnh ngưỡng AC20 cho từng tiêu chí mà vẫn giữ nguyên cấu trúc nhãn kiểm thử.
- `frontend/src/pages/TrainingPage.tsx` — Hiển thị ngưỡng AC20 công bố, cột **Người duyệt / Cổng AC20** và thông tin provenance (`feature_schema_hash`, `train_seconds`, `memory_items`).
- `frontend/src/pages/OverviewPage.tsx` — Hiển thị trạng thái lưu trữ, số liệu cổng AC20 (`đạt / bị chặn`) và biểu ngữ `data_warnings`.
- `frontend/src/pages/TopologyPage.tsx` — Thêm bảng **Phân rã trần khả dụng dịch vụ L7 (Simulation / Mô phỏng)** giải thích trọng số và chuỗi phụ thuộc cụm lõi `{api-01, db-01, file-01}` (80% L7).

### Demo, Script & Tài liệu
- `scripts/demo.ps1` — Bổ sung tham số `[switch]$Empty` và tự động gọi `python -m app.cli seed-demo` để nạp sẵn phiên `seed=42`, checkpoint PPO đã chấm AC20 và smoke ABC chuẩn `v2` (giữ UTF-8 BOM và tương thích PowerShell 5.1).
- `docs/DEMO.md` — Đồng bộ kịch bản demo 7 phút với các màn hình và kết quả nâng cấp WP1–WP5.
- `docs/VALIDATION_PARETO_AND_CEILING.md` — Tài liệu báo cáo nghiên cứu mới ghi đầy đủ số liệu thực từ `pareto-research-20261227T161723Z-12d7e6` (6 counterfactual, Pareto 5-seed + `H1`, 3 tỷ lệ bộ nhớ theo ngưỡng/phân tầng và lệnh tái lập).
- `docs/STATUS.md`, `docs/AC_MATRIX.md`, `docs/CHANGES.md` — Cập nhật kết quả đợt 6 và kiểm chứng toàn phần `137 pytest` / `13 Vitest` / `5 Playwright` / `7 PowerShell`.

## 27/12/2026 (đợt 5) · Simulation / Mô phỏng · Tối ưu hiệu năng toàn cục, vá RBAC xuất dữ liệu và vệ sinh BOM

### Backend – Bảo mật API, Tối ưu đường nóng & Sửa lỗi
- `backend/app/api/routers/runs_events.py` — Thêm `escape_like` (thoát `\`, `%`, `_` cho SQL `LIKE`), `visible_run_ids_stmt` và tái sử dụng `snapshot["system_layers"]` trong `create_run` (bỏ truy vấn DB thừa).
- `backend/app/api/routers/experiments_audit_exports.py` — Áp dụng lọc quyền phiên riêng (`AC04`) cho `/exports/json`, `/exports/csv`, `/exports/report.md`; thoát wildcard tìm kiếm `/audit`; kiểm soát biên thư mục và đuôi `.svg` ở `/experiments/{exp_id}/figure`.
- `backend/app/experiments/report.py` — Hỗ trợ tham số `user` để ẩn phiên riêng theo RBAC và thoát ký tự `|` / xuống dòng trong tên run khi dựng bảng Markdown.
- `backend/app/experiments/metrics.py` — Bổ sung `collect_l7_diagnostics=True` thu thập `l7_availability_causes` (gồm `key_assets`) ngay trong một lượt `evaluate_policy_on_episodes`.
- `backend/app/experiments/gate_diagnostic.py` — Sửa lỗi `aid in topo.assets` làm rỗng `key_assets` và chuyển sang đánh giá 1 lượt bằng `collect_l7_diagnostics=True` kèm đối chiếu hành động tất định sau nạp checkpoint.
- `backend/app/simulation/topology.py` — Biên dịch trước đồ thị dịch vụ L7 và đường đi L3 nền trong `TopologyGraph.__init__`, bỏ dựng `nx.DiGraph()` và bỏ kiểm tra đồ thị L3 khi không có tài sản cô lập.
- `backend/app/memory/bank.py` — Thêm bộ đệm ma trận truy vấn có khóa trạng thái trên `MemoryBank.query` và bảng tra `_ACTION_INDEX`.
- `backend/app/simulation/engine.py` — Thêm `_asset_index`, `_ACTION_INDEX`, `_clamp01` và tùy chọn `precomputed_availability` cho `build_observation`.
- `backend/app/defense/signals.py` — Tính trước `_ACTION_INDEX` và `_RESTRICT_COL`.
- `backend/app/simulation/run_manager.py` — Chỉ dựng quan sát che bộ nhớ khi `strategy == "selective"` và gộp truy vấn bảng `Asset` theo lô mỗi tick.
- `backend/tests/integration/test_codebase_optimizations_and_rbac.py` — Thêm 5 test tích hợp kiểm chứng RBAC xuất dữ liệu, thoát SQL `LIKE`, chặn path traversal SVG, `key_assets` 1 lượt, độ chính xác cache `TopologyGraph`/`MemoryBank` và quy tắc UTF-8 BOM toàn repo.

### Frontend – Tách chunk, Chống chồng polling & Tiếp cận
- `frontend/src/App.tsx` & `frontend/vite.config.ts` — Tải lười 11 trang phụ bằng `React.lazy` + `Suspense`, cấu hình `manualChunks` tách `vendor-react` và `vendor-xyflow`.
- `frontend/src/pages/TrainingPage.tsx` — Thêm `inFlightRef`, `mountedRef` và kiểm tra `document.hidden` cho vòng polling 3 giây.
- `frontend/src/pages/PresentationPage.tsx` — Bổ sung xử lý lỗi `.catch(...)` và `aria-label` cho thanh chọn phiên và thanh trượt thời gian.
- `frontend/src/hooks/useRunStream.ts` — Thêm cờ `backfillInFlight` tránh chồng yêu cầu khi fallback polling.

### Vệ sinh UTF-8 BOM & Tài liệu
- Loại bỏ UTF-8 BOM thừa trên `backend/tests/integration/test_research_diagnostics_and_gate.py`, `frontend/src/blueStrategies.ts`, `docs/{AC_MATRIX,CHANGES,GATE_DIAGNOSTIC_RESULTS,PPO_MEMORY_RESULTS,REWARD_SWEEP_RESULTS,STATUS}.md` (giữ nguyên BOM trên toàn bộ `scripts/*.ps1`).
- `docs/STATUS.md`, `docs/AC_MATRIX.md`, `docs/CHANGES.md` — Cập nhật kết quả đợt 5 và sửa liên kết GitHub Actions run `52104353207` trên `AC_MATRIX.md`.

## 27/12/2026 (đợt 4) · Simulation / Mô phỏng · CI từ xa
- docs/STATUS.md và docs/AC_MATRIX.md — Xác nhận GitHub Actions run 52104353207 hoàn tất success cho commit 8cf5db9.

## 27/12/2026 (đợt 3) · Simulation / Mô phỏng · Sweep reward
- `backend/app/experiments/gate_diagnostic.py` — Hỗ trợ override hữu hạn/không âm cho `w_disrupt` và chỉ chạy warm-start để sweep trên validation; lưu reward weights vào summary.
- `backend/tests/integration/test_research_diagnostics_and_gate.py` — Kiểm sweep override, warm-only và giữ nguyên promotion criteria.
- `docs/REWARD_SWEEP_RESULTS.md` — Ghi protocol, kết quả 3 mức, artifact và giới hạn kết luận.
- `docs/STATUS.md`, `docs/AC_MATRIX.md`, `docs/CHANGES.md` — Cập nhật 128 pytest, smoke, CI trước sweep và kết quả trade-off.

## 27/12/2026 (đợt 2) · Simulation / Mô phỏng · Thí nghiệm đa seed, giá trị bộ nhớ, cổng duyệt PPO thật, tài nguyên kiến trúc & UI đa màn hình

### Backend – Thí nghiệm, Đo lường & Kiểm thử
- `backend/app/experiments/metrics.py` — Bổ sung `memory_effect_breakdown` (`by_family` và `transition_effects`: `helpful_target_hit`, `missed_target_caused`, `false_alarm_introduced`, `false_alarm_prevented`, `disruption_escalated`, `disruption_escalated_on_service_asset`, `disruption_reduced`, `changed_without_hit`, `action_shifts`) trong `evaluate_policy_on_episodes(..., compare_memory=True)`.
- `backend/app/experiments/runner.py` — Bổ sung `_collect_host_resource_meta`, `_f1_missing_reason`, `gc.collect()` + thống kê RSS chi tiết (`rss_before_mb`, `rss_mean_mb`, `rss_delta_peak_mb`, `rss_samples_count`, `timesteps_per_second`) trong `_train_ppo`; mở rộng `run_abc_suite` đầy đủ chỉ số Known/Novel, lý do thiếu F1 từng seed, 23 phép ghép cặp, `memory_value_analysis` và `per_family_containment`; mở rộng `run_arch_suite` hỗ trợ đa seed (mặc định 5 seed ở `research`), xuất `per_seed.csv` và `report.md`.
- `backend/app/experiments/gate_diagnostic.py` — Mô-đun mới chẩn đoán cổng duyệt bằng checkpoint PPO thật (`cold_no_memory`, `cold_with_memory`, `warm_imitate_rank`) giữ nguyên `DEFAULT_PROMOTION_CRITERIA`, kèm phân tích nguyên nhân khả dụng L7 (`portal`, `core_api`, `soc_telemetry`) và xác minh chặn/duyệt thực tế trên SQLite cô lập.
- `backend/tests/integration/test_research_diagnostics_and_gate.py` — Thêm 4 test tích hợp kiểm chứng `memory_effect_breakdown`, ABC mở rộng, Arch đa seed + đo RSS trong khi train, và `gate_diagnostic`.

### Frontend – Bàn phím, Responsive đa màn hình & E2E
- `frontend/src/components/Layout.tsx` — Thêm skip-link bàn phím (`Chuyển tới nội dung chính`) và `id="main-content" tabIndex={-1}` cho vùng nội dung chính.
- `frontend/src/styles.css` — Thêm kiểu `.skip-link`, lớp lưới đáp ứng `.grid-1-2`/`.grid-2-1`/`.grid-sidebar-main` và media queries `@media (max-width: 960px)` / `(max-width: 640px)`.
- `frontend/src/pages/TrainingPage.tsx`, `ExperimentsPage.tsx`, `SimulationPage.tsx`, `TopologyPage.tsx` — Chuyển lưới 2 cột inline cứng sang lớp CSS responsive để không tràn ngang ở tablet/mobile.
- `frontend/e2e/cyberimmune.spec.ts` — Bổ sung ca Playwright E2E thứ 5 kiểm chứng đăng nhập bàn phím, skip-link, `ConfirmDialog` (`Enter`/`Escape`) và không tràn ngang ở 4 kích thước (`1920×1080`, `1366×768`, `768×1024`, `390×844`) trên 5 tuyến chính.

### Tài liệu & Báo cáo nghiên cứu
- `docs/PPO_MEMORY_RESULTS.md` — Bổ sung toàn bộ kết quả 5 seed ngày 27/12/2026 (ABC 8.000 ep, phân tích giá trị bộ nhớ, 15 checkpoint cổng duyệt PPO thật, tài nguyên Small/Base/Deep và Forgetting).
- `docs/STATUS.md` — Ghi nhận 5 hạng mục nâng cấp, 4 artifact research và kết quả `scripts/test.ps1 -E2E` (127 pytest, 13 Vitest, 5 Playwright).
- `docs/AC_MATRIX.md` — Cập nhật bằng chứng AC20, AC29–30, AC32–37 và trạng thái môi trường AC41/AC44.
- `docs/CHANGES.md` — Cập nhật danh sách file thêm/sửa.

## 27/12/2026 · Simulation / Mô phỏng · Kiểm chứng toàn workspace
- `frontend/e2e/cyberimmune.spec.ts` — E2E keyboard và responsive desktop/tablet/mobile đạt cùng luồng đăng nhập, simulation, replay và RBAC.
- `docs/STATUS.md`, `docs/AC_MATRIX.md`, `docs/CHANGES.md` — Ghi nhận 127 pytest, 13 Vitest, 5 Playwright, lint/typecheck/build và smoke ABC mới.

### Backend – Thực nghiệm và đo lường
- `backend/app/experiments/metrics.py` — Phân tích tác động khi cùng trạng thái PPO bật/che memory theo họ sự kiện, mục tiêu, báo động sai và gián đoạn dịch vụ.
- `backend/app/experiments/runner.py` — Báo lý do F1 thiếu, số cặp/seed thiếu, containment theo họ và đo RSS trong thời gian train; mở rộng so sánh kiến trúc nhiều seed.
- `backend/app/experiments/gate_diagnostic.py` — Huấn luyện/lưu/nạp checkpoint thật và kiểm chứng promotion trên gate AC20 nguyên trạng.
- `backend/tests/integration/test_research_diagnostics_and_gate.py` — Kiểm bất biến memory breakdown, ABC, RAM đa seed và checkpoint gate.
- `backend/tests/integration/test_model_promotion_api.py` — Kiểm RBAC, validate lý do, chặn promotion/rollback và audit.

### Frontend – Responsive và thao tác
- `frontend/src/components/Layout.tsx` — Nhãn Simulation/Mô phỏng nhất quán.
- `frontend/src/pages/ExperimentsPage.tsx` — Chọn giá trị model bằng ID tường minh.
- `frontend/src/pages/SimulationPage.tsx` — Bổ sung trạng thái mô phỏng trong giao diện.
- `frontend/src/pages/TopologyPage.tsx` — Bổ sung nhãn mô phỏng trên topology.
- `frontend/src/styles.css` — Responsive desktop/tablet/mobile và cải thiện hiển thị hộp thoại.
- `frontend/e2e/cyberimmune.spec.ts` — E2E keyboard và ba viewport.
## 27/12/2026 · Simulation / Mô phỏng · Kết quả chẩn đoán gate research
- `docs/GATE_DIAGNOSTIC_RESULTS.md` — Lưu giao thức, số liệu 15 checkpoint PPO trên 5 seed × 20 validation seed, lý do gate chặn, giới hạn và lệnh tái lập.
- `docs/STATUS.md`, `docs/AC_MATRIX.md`, `docs/CHANGES.md` — Ghi nhận bằng chứng 0/15 qua gate và hướng kiểm chứng tiếp theo; giữ nguyên các tiêu chí AC20.
## 27/12/2026 · Simulation / Mô phỏng · Hoàn thiện quy trình duyệt checkpoint, bàn phím hộp xác nhận và bằng chứng CI từ xa

### Frontend – UI & Kiểm thử
- `frontend/src/components/ConfirmDialog.tsx` — Bổ sung đóng bằng phím `Escape`, quản lý `initialFocus`, `aria-describedby="confirm-message"`, `children` và `confirmDisabled` (tương thích ngược với các màn hình hiện có).
- `frontend/src/pages/TrainingPage.tsx` — Gắn hộp xác nhận yêu cầu nhập lý do audit cho thao tác duyệt kích hoạt / rollback checkpoint, ghi chú rõ điều kiện dùng PPO tại System Layers L5 (`Simulation / Mô phỏng`), Việt hóa thông báo và thêm `value={m.id}` ở danh sách chọn bằng chứng.
- `frontend/src/test/App.test.tsx` — Bổ sung kiểm thử `ConfirmDialog` cho `Escape`, `confirmDisabled`, `children` và `aria-describedby`.
- `frontend/src/test/TrainingPage.test.tsx` — Thêm 2 test mới kiểm chứng luồng xác nhận + lý do khi duyệt checkpoint và hủy bằng phím `Escape`.

### Backend – Kiểm thử HTTP API
- `backend/tests/integration/test_model_promotion_api.py` — Thêm test tích hợp HTTP cho `/api/v1/models/{id}/promote` và `/rollback` (RBAC 403, 422, 409, 404, chuyển trạng thái `active`/`archived` và audit log).

### Tài liệu
- `docs/STATUS.md` — Ghi nhận nâng cấp, kết quả `scripts/test.ps1 -E2E`, bằng chứng GitHub Actions CI và giới hạn trung thực.
- `docs/AC_MATRIX.md` — Cập nhật bảng bằng chứng AC19–20, AC29–30 và AC38 ngày 27/12/2026.
- `docs/CHANGES.md` — Cập nhật danh sách file thêm/sửa.

## 24/12/2026 · Simulation / Mô phỏng · Rà soát và sửa lỗi chiến lược Blue chọn lọc, học trước Rank và khống chế duyệt tay

### Backend – Simulation, Memory, Policy, API, Experiments & AI
- `backend/app/simulation/engine.py` — Cập nhật `apply_external_approved_action` để ghi nhận `detected_tick`/`contained_tick`, đóng sự cố (`active=False`) và giảm `compromise_level` khi hành động duyệt tay `RESTRICT_TEMP`/`ISOLATE_LOGICAL` được thực thi.
- `backend/app/simulation/run_manager.py` — Mã hóa vector trạng thái trước khi áp hành động duyệt tay và ghi `"contained"` vào `outcome`; đồng bộ bản ghi bộ nhớ xác minh mới từ `engine.step()` xuống SQLite trên phiên không đóng băng; tính `confidence` và điền `memory_influence` đúng cho chiến lược `rank`/`selective`/`idle`/`recover`.
- `backend/app/memory/bank.py` — Chuyển `selective: bool = False` từ thuộc tính lớp thành thuộc tính thực thể trong `MemoryBank.__init__`.
- `backend/app/api/routers/approvals_memories.py` — Bổ sung tham số tùy chọn `selective: bool = False` cho `MemoryQueryRequest` và áp dụng khi truy vấn bộ nhớ.
- `backend/app/api/routers/runs_events.py` — Ghi nhận `strategy` trong audit log tạo run và bổ sung `strategy_diff` trong `GET /api/runs/compare`.
- `backend/app/policy/imitation.py` — Thêm callback `should_stop`, tránh `ValueError` với seed ngoài manifest hoặc chỉ số `>= 200`, bật/tắt `policy.set_training_mode` an toàn qua `try/finally`.
- `backend/app/policy/training_worker.py` — Truyền `should_stop` cho `imitate_rank` và trả trạng thái `cancelled` ngay nếu người dùng hủy job trong giai đoạn học trước.
- `backend/app/experiments/recall.py` — Neo thư mục xuất mặc định theo `Path(__file__)` về `backend/experiments` và thêm tham số CLI `--output`.
- `backend/app/experiments/imitate.py` — Neo thư mục xuất mặc định theo `Path(__file__)` về `backend/experiments` và thêm tham số CLI `--output`.
- `backend/app/experiments/report.py` — Bổ sung cột `Chiến lược` trong bảng phiên chạy của báo cáo Markdown.
- `backend/app/ai/research.py` — Bổ sung cờ `imitate_rank` vào `config` của tóm tắt huấn luyện cho Trợ lý nghiên cứu AI.
- `backend/tests/integration/test_strategy_imitation_fixes.py` — Thêm 4 test tích hợp kiểm chứng khống chế duyệt tay + bộ nhớ chọn lọc, đồng bộ bộ nhớ tự động xuống DB, biên seed/hủy/eval mode của `imitate_rank`, và `strategy_diff`/`imitate_rank`.

### Configs, Frontend & Repo Hygiene
- `configs/models/small.yaml` — Bổ sung `imitate_rank: false` đồng nhất cấu hình mô hình.
- `configs/models/base.yaml` — Bổ sung `imitate_rank: false` đồng nhất cấu hình mô hình.
- `configs/models/deep.yaml` — Bổ sung `imitate_rank: false` đồng nhất cấu hình mô hình.
- `frontend/src/blueStrategies.ts` — Loại bỏ ký tự UTF-8 BOM thừa ở đầu tệp.
- `frontend/src/components/ResearchAssistant.tsx` — Bổ sung nhãn tiếng Việt `imitate_rank: 'Học trước từ Rank'`.
- `frontend/src/pages/ComparePage.tsx` — Hiển thị chiến lược Blue trên danh sách chọn run và khối `strategy_diff` khi so sánh hai run.
- `.gitignore` — Bỏ qua `backend/experiments/` để tránh rác trạng thái git khi chạy thí nghiệm phụ trợ cục bộ.

### Tài liệu
- `docs/STATUS.md` — Ghi nhận kết quả rà soát, sửa lỗi và chạy toàn bộ `scripts/test.ps1 -E2E`.
- `docs/AC_MATRIX.md` — Bổ sung bằng chứng kiểm chứng ngày 24/12/2026.
- `docs/CHANGES.md` — Cập nhật danh sách file thêm/sửa.

## 21/12/2026 · Simulation / Mô phỏng · Đồng nhất và tối ưu mã cũ – mới

### Backend – Policy, Experiments, CLI, Simulation, Memory & AI
- `backend/app/experiments/runner.py` — Thay vòng điều chỉnh `n_steps`/`batch_size` cũ trong `_train_ppo` bằng `ModelInnerConfig.for_job`.
- `backend/app/policy/training_worker.py` — Nạp `reward_weights`/`max_ticks` theo profile YAML, dùng `episode_seed("validation", ...)` chuẩn AC33, bổ sung `reward_weights`/`memory_items` vào `validation_summary`, khôi phục khóa 1 job khi worker nền chết bất thường và kiểm tra `restore_memory` trong `verify_deterministic_reload`.
- `backend/app/cli.py` — Nâng cấp `cmd_eval` khôi phục `memory.json` và đối chiếu checksum DB cho checkpoint PPO, thêm cờ `--mask-memory` (C-off) và dùng `episode_seed` theo split.
- `backend/app/simulation/engine.py` — Dùng `ACTION_COST` dùng chung từ `app.domain.enums` thay cho biểu thức điều kiện lặp lại.
- `backend/app/memory/store.py` — Tính `expires_at_tick` theo `origin_tick + ttl_ticks` trong `persist_verified_memory` để tránh hết hạn ngay ở tick lớn.
- `backend/app/simulation/run_manager.py` — Đồng bộ bộ nhớ vào `engine.memory_bank` khi duyệt hành động con người (trên phiên không đóng băng) và khôi phục `seq`/`tick`/chỉ số khi resume sau restart.
- `backend/app/ai/research.py` — Bổ sung `repeat_rate` và `ent_coef` vào tóm tắt validation huấn luyện.
- `backend/tests/integration/test_old_new_consistency.py` — Thêm 4 test tích hợp kiểm chứng toàn bộ các điểm đồng bộ cũ – mới.

### Configs & Build Hygiene
- `configs/models/small.yaml` — Bổ sung `ent_coef: 0.0` đồng nhất schema `ModelInnerConfig`.
- `configs/models/base.yaml` — Bổ sung `ent_coef: 0.0` đồng nhất schema `ModelInnerConfig`.
- `configs/models/deep.yaml` — Bổ sung `ent_coef: 0.0` đồng nhất schema `ModelInnerConfig`.
- `frontend/tsconfig.app.json` — Đặt `tsBuildInfoFile` vào `./node_modules/.tmp/tsconfig.app.tsbuildinfo`.
- `frontend/tsconfig.node.json` — Đặt `tsBuildInfoFile` vào `./node_modules/.tmp/tsconfig.node.tsbuildinfo`.
- `.gitignore` — Bỏ qua `*.tsbuildinfo`.

### Frontend – UI, Types & Tests
- `frontend/src/types/api.ts` — Khai báo kiểu `RewardBreakdown`, `PolicyChoice`, `PolicyDistribution` cho `StepRecord.payload`.
- `frontend/src/components/DecisionFlow.tsx` — Sửa kiểm tra strict-null cho `policy` và hiển thị `unresolved`/`early_loss` khi khác 0.
- `frontend/src/components/LearningResults.tsx` — Thêm nhãn tiếng Việt cho `unresolved`, `early_loss` và các trạng thái bộ nhớ.
- `frontend/src/components/TrainingEvidence.tsx` — Hiển thị khả dụng PPO/luật/Δ và `repeat_rate`, chặn chia 0 (`NaN`) khi `steps === 0`.
- `frontend/src/components/ResearchAssistant.tsx` — Bổ sung đầy đủ nhãn tiếng Việt cho các trường `training` (`f1`, `recall`, `fpr`, `repeat_rate`, `ent_coef`, `gamma`, `batch_size`, `n_steps`, `timesteps`, `use_memory`, `defense`).
- `frontend/src/components/Layout.tsx` — Đồng nhất nhãn topbar thành `Simulation / Mô phỏng`.
- `frontend/src/pages/TrainingPage.tsx` — Bổ sung hồ sơ `research` trong form khởi chạy job khớp `TrainingJobCreate`.
- `frontend/src/pages/LayersPage.tsx` — Thêm trường cấu hình và kiểm tra client cho `ent_coef` trong tab Model Layers.
- `frontend/src/test/TrainingEvidence.test.tsx` — Bổ sung test hiển thị khả dụng, `repeat_rate` và không sinh `NaN` khi `steps = 0`.
- `frontend/src/test/LearningResults.test.tsx` — Bổ sung test nhãn tiếng Việt cho `unresolved`, `early_loss` và trạng thái bộ nhớ.

### Tài liệu
- `docs/STATUS.md` — Ghi nhận kết quả rà soát đồng nhất và kiểm thử `scripts/test.ps1 -E2E`.
- `docs/AC_MATRIX.md` — Bổ sung bằng chứng kiểm chứng ngày 21/12/2026.
- `docs/CHANGES.md` — Cập nhật danh sách file thêm/sửa.

## 19/12/2026 · Simulation / Mô phỏng · Thực hiện P0, P1 và P2

### P0 · Reward
- backend/app/defense/reward.py — Tách phạt sự cố mở và kết thúc sớm.
- backend/app/simulation/engine.py — Tính chi phí sau phản hồi ở tick cuối.
- backend/app/experiments/metrics.py — Đo reward theo lý do dừng và tỷ lệ lặp đề xuất.
- backend/tests/unit/test_terminal_costs.py — Kiểm thử phạt, clipping và chấm điểm chung.

### P1 · PPO
- backend/app/policy/model_config.py — Kiểm tra hệ số entropy.
- backend/app/policy/builder.py — Truyền hệ số vào SB3.
- backend/tests/unit/test_exploration.py — Kiểm tra model thật và ranh giới episode.

### P2 · Immune Memory
- backend/app/memory/bank.py — Giới hạn số mẫu, loại theo trạng thái, support, thứ tự và TTL.
- backend/app/memory/store.py — Duy trì toàn bộ lịch sử DB khi kiểm tra trùng và xung đột.
- backend/app/memory/snapshot.py — Lưu và kiểm tra cấu trúc bộ nhớ có phiên bản.
- backend/app/policy/checkpoint.py — Gắn checksum của memory.json vào ZIP.
- backend/app/policy/training_worker.py — Truyền bank khi lưu model.
- backend/app/simulation/run_manager.py — Nạp và đóng băng đúng bank trước tick đầu.
- backend/app/experiments/runner.py — Khôi phục bank từ checkpoint khi học tiếp.
- backend/tests/unit/test_memory_capacity.py — Test sức chứa, TTL và giữ bằng chứng mạnh.
- backend/tests/integration/test_checkpoint_memory.py — Test khôi phục, dữ liệu lỗi và thay đổi tệp.

### Thí nghiệm và tài liệu
- backend/app/experiments/reward_memory.py — Đối chứng riêng từng yếu tố trên cùng seed.
- docs/REWARD_PPO_MEMORY_AUDIT.md — Thông số, số liệu validation và lệnh chạy lại.
- docs/CHANGES.md — Danh sách thay đổi.
- docs/AC_MATRIX.md — Đối chiếu tiêu chí liên quan.
- docs/STATUS.md — Cập nhật kết quả và giới hạn.

## 19/12/2026 · Simulation / Mô phỏng · Reward, PPO và Immune Memory

### PPO
- backend/app/policy/model_config.py — Áp dụng seed và giới hạn vòng điều chỉnh batch.
- backend/app/policy/training_worker.py — Dùng cấu hình hiệu lực của job.
- backend/tests/unit/test_job_rollout.py — Kiểm tra 5 ngân sách và seed.

### Reward và đối chứng
- backend/app/experiments/runner.py — Dùng trọng số profile và tên điều kiện độc lập.
- backend/tests/integration/test_reward_profile.py — Đối chiếu trọng số mọi tick.
- backend/app/experiments/reward_memory.py — Chạy 2×2 cùng luật và C-off.
- backend/tests/integration/test_reward_memory_experiment.py — Kiểm tra hai lần chạy, manifest và cặp hợp lệ.

### Immune Memory
- backend/app/memory/bank.py — Bảo vệ bank đóng băng, xử lý TTL và norm tràn số.
- backend/app/memory/store.py — Loại xung đột quá hạn UTC khi đọc.
- backend/app/simulation/engine.py — Gắn đúng bằng chứng khi phản hồi được duyệt trễ.
- backend/tests/integration/test_memory_expiry.py — Kiểm tra TTL, đóng băng và vector lớn.
- backend/tests/unit/test_memory_evidence.py — Tái hiện độ trễ một tick.

### Tài liệu
- docs/REWARD_PPO_MEMORY_AUDIT.md — Luồng dữ liệu, phân loại rủi ro, bằng chứng và đề xuất.
- docs/STATUS.md — Kết quả kiểm thử và validation.
- docs/AC_MATRIX.md — Đối chiếu phạm vi mới.
- docs/CHANGES.md — Danh sách thay đổi.

## 19/12/2026 · Simulation / Mô phỏng · Ghi lý do kết thúc episode

### Mô phỏng và thí nghiệm
- backend/app/simulation/splits.py — Lưu và kiểm tra lý do theo seed và điều kiện.
- backend/app/simulation/env.py — Chuyển tín hiệu kết thúc của môi trường vào manifest.
- backend/app/experiments/metrics.py — Đồng nhất lý do giữa đánh giá và manifest.
- backend/app/experiments/runner.py — Đánh dấu phần episode còn dở sau khi PPO học xong.

### Kiểm thử
- backend/tests/unit/test_adaptive_protocol.py — Kiểm tra cùng seed, giới hạn bước, tự reset và thiếu lý do.
- backend/tests/integration/test_memory_comparison.py — Đối chiếu ABC, các vòng học tiếp và giới hạn truy xuất.

### Tài liệu
- docs/STATUS.md — Kết quả trước và sau.
- docs/AC_MATRIX.md — Phạm vi kiểm thử và lệnh tái lập.
- docs/EXPERIMENTS.md — Giải thích end_reasons và số liệu smoke.
- docs/CHANGES.md — Danh sách tệp thay đổi.

## 19/12/2026 · Simulation / Mô phỏng · Giới hạn truy xuất

### Backend
- backend/app/memory/bank.py — chọn tập ký ức trước khi tính cosine.
- backend/app/simulation/engine.py — số ký ức đủ điều kiện mỗi tick.
- backend/app/experiments/metrics.py — đếm tick bị giới hạn và số ký ức hợp lệ tối đa.
- backend/app/experiments/runner.py — đối chứng trên checkpoint được giữ, lưu manifest và đếm episode.
- backend/tests/unit/test_adaptive_protocol.py — kiểm thử lọc và xếp hạng.
- backend/tests/integration/test_memory_comparison.py — ghép seed và kiểm tra kết quả.

### Giao diện
- frontend/src/components/LearningResults.tsx — bảng so sánh và CSV.
- frontend/src/test/LearningResults.test.tsx — xử lý số liệu thiếu.
- frontend/e2e/cyberimmune.spec.ts — kiểm tra bảng trong trình duyệt.

### Tài liệu
- docs/STATUS.md — tiến độ.
- docs/AC_MATRIX.md — bằng chứng kiểm thử.
- docs/EXPERIMENTS.md — phương pháp và kết quả.
- docs/CHANGES.md — danh sách tệp.

## 19/12/2026 · Simulation / Mô phỏng · Đánh giá PPO và bộ nhớ

Danh sách tệp trong bản nâng cấp theo module.

- `CyberImmune_Master_Prompt.md`
- `backend/app/ai/mock.py`
- `backend/app/ai/openai_compat.py`
- `backend/app/ai/redaction.py`
- `backend/app/ai/research.py`
- `backend/app/ai/service.py`
- `backend/app/api/routers/ai_router.py`
- `backend/app/api/routers/experiments_audit_exports.py`
- `backend/app/cli.py`
- `backend/app/defense/reward.py`
- `backend/app/experiments/metrics.py`
- `backend/app/experiments/runner.py`
- `backend/app/memory/bank.py`
- `backend/app/memory/store.py`
- `backend/app/settings.py`
- `backend/app/simulation/catalog.py`
- `backend/app/simulation/engine.py`
- `backend/app/simulation/env.py`
- `backend/app/simulation/splits.py`
- `backend/tests/contracts/test_research_assistant.py`
- `backend/tests/integration/test_memory_comparison.py`
- `backend/tests/unit/test_adaptive_protocol.py`
- `backend/tests/unit/test_env_reward_memory.py`
- `docs/AC_MATRIX.md`
- `docs/API_AI.md`
- `docs/CHANGES.md`
- `docs/DEMO.md`
- `docs/EXPERIMENTS.md`
- `docs/PPO_MEMORY_RESULTS.md`
- `docs/STATUS.md`
- `frontend/e2e/cyberimmune.spec.ts`
- `frontend/src/components/DecisionFlow.tsx`
- `frontend/src/components/LearningResults.tsx`
- `frontend/src/components/ResearchAssistant.tsx`
- `frontend/src/components/learning.css`
- `frontend/src/components/research.css`
- `frontend/src/pages/AIPage.tsx`
- `frontend/src/pages/ExperimentsPage.tsx`
- `frontend/src/pages/SimulationPage.tsx`
- `frontend/src/test/LearningResults.test.tsx`
- `scripts/setup.ps1`
- `scripts/start.ps1`
- `scripts/stop.ps1`
- `scripts/test-stop.ps1`
- `scripts/test.ps1`

## Root, Config & CI
- `CyberImmune_Master_Prompt.md` – Bản sao đặc tả gốc dự án Capstone 2 CyberImmune
- `AGENTS.md` – Quy tắc phạm vi, an toàn và lệnh tiếp tục khi đổi phiên
- `README.md` – Hướng dẫn cài đặt, chạy, kiểm thử và cấu hình trên Windows PowerShell
- `THIRD_PARTY_NOTICES.md` – Danh mục thư viện mã nguồn mở, phiên bản khóa, URL, giấy phép và phần tự phát triển
- `.env.example` – Mẫu cấu hình biến môi trường an toàn (mặc định `AI_ENABLED=false`, `AI_PROVIDER=mock`)
- `.gitignore` – Loại trừ `.venv`, `node_modules`, DB cục bộ, `.env`, `.run/`, và thư mục sinh ra trong `artifacts/`
- `docker-compose.yml` – Profile Docker Compose tùy chọn cho PostgreSQL và dịch vụ lab giả lập `lab-sim` (AC41)
- `.github/workflows/ci.yml` – Pipeline CI trên `windows-latest` chạy lint, typecheck, pytest, frontend build, smoke experiment và Playwright E2E
- `configs/layers/default.yaml` – Cấu hình mặc định 8 lớp System Layers (L1–L8)
- `configs/models/small.yaml` – Preset kiến trúc PPO Small `[32, 32]`
- `configs/models/base.yaml` – Preset kiến trúc PPO Base `[64, 64]`
- `configs/models/deep.yaml` – Preset kiến trúc PPO Deep `[128, 64, 32]`
- `configs/network/default.yaml` – Cấu hình topology mặc định 4 vùng VLAN, 7 tài sản (có `db-01` trọng yếu), liên kết L3 và dịch vụ L7
- `configs/profiles/demo.yaml` – Hồ sơ vận hành demo SOC
- `configs/profiles/smoke.yaml` – Hồ sơ thực nghiệm smoke nhanh
- `configs/profiles/research.yaml` – Hồ sơ thực nghiệm nghiên cứu 5 seed ghép cặp
- `configs/scenarios/default.yaml` – Định nghĩa kịch bản sự kiện hỗn hợp tổng hợp

## Backend – Core, Persistence & CLI
- `backend/.python-version` – Khóa phiên bản Python `3.11`
- `backend/pyproject.toml` – Khai báo dự án, dependency tối giản và cấu hình `ruff`, `mypy`, `pytest`
- `backend/uv.lock` – Lockfile dependency Python 3.11
- `backend/alembic.ini` – Cấu hình Alembic migration
- `backend/migrations/env.py` – Môi trường chạy migration SQLite/PostgreSQL
- `backend/migrations/script.py.mako` – Mẫu script migration
- `backend/migrations/versions/0001_initial.py` – Migration khởi tạo toàn bộ 15 bảng CSDL
- `backend/app/__init__.py` – Khởi tạo package backend
- `backend/app/settings.py` – Đọc `.env`, chuẩn hóa đường dẫn SQLite tương đối, lọc bí mật `SecretScrubFilter` / `scrub_secrets`
- `backend/app/main.py` – App factory FastAPI, `/health`, `/ready`, phục vụ tĩnh `frontend/dist`, khôi phục trạng thái sau restart
- `backend/app/cli.py` – CLI cho `seed`, `create-user`, `train`, `eval`, `experiment`
- `backend/app/domain/__init__.py` – Khởi tạo package domain
- `backend/app/domain/enums.py` – Enum vai trò, 5 hành động Blue, mức độ, trạng thái cấu hình/run/approval/memory/model
- `backend/app/domain/schemas.py` – Pydantic schemas cho request/response và lỗi chuẩn `{code, message, trace_id}`
- `backend/app/persistence/__init__.py` – Khởi tạo package persistence
- `backend/app/persistence/db.py` – SQLAlchemy 2 engine với SQLite WAL, `busy_timeout=5000`, `foreign_keys=ON`
- `backend/app/persistence/models.py` – ORM models cho toàn bộ thực thể nghiệp vụ và audit
- `backend/app/persistence/audit.py` – Helper ghi nhật ký kiểm toán bất biến đã lọc bí mật
- `backend/app/persistence/config_service.py` – Chuẩn hóa JSON + SHA-256, `yaml.safe_load`, diff, luồng Draft→Validate→Approve→Activate→Rollback, khóa lạc quan `base_version`, chụp snapshot run
- `backend/app/persistence/seed.py` – Seed idempotent 4 vùng, 7 tài sản, 6 sự kiện mẫu và cấu hình v1 (không commit mật khẩu)

## Backend – Simulation, Telemetry, Defense, Memory & Layers
- `backend/app/simulation/__init__.py` – Khởi tạo package simulation
- `backend/app/simulation/topology.py` – Kiểm tra chặt chẽ VLAN/CIDR/IP/link và đồ thị NetworkX tính độ khả dụng L7
- `backend/app/simulation/state.py` – Trạng thái tài sản mô phỏng, `SyntheticEvent` và tách biệt `GroundTruthRecord`
- `backend/app/simulation/catalog.py` – Bộ phát sự kiện Red tổng hợp `RedSyntheticGenerator` với 6 họ sự kiện và lịch độ khó theo tick
- `backend/app/simulation/splits.py` – Chia tập `train`/`validation`/`test_known_variant`/`test_novel` trước khi tạo biến thể kèm manifest kiểm tra trùng hash
- `backend/app/simulation/engine.py` – `SimulationEngine` xác định theo seed (không đọc đồng hồ thật) dùng chung cho UI, Gym và đánh giá
- `backend/app/simulation/env.py` – Môi trường `CyberImmuneEnv` chuẩn Gymnasium (`Box(96)`, `Discrete(40)`)
- `backend/app/simulation/run_manager.py` – Quản lý phiên tương tác Start/Pause/Resume/Stop/Reset/Step/Replay và WebSocket Hub
- `backend/app/telemetry/__init__.py` – Khởi tạo package telemetry
- `backend/app/telemetry/collector.py` – Lớp L2 gom lô và loại trùng theo `dedup_window_ticks`
- `backend/app/telemetry/detector.py` – Lớp L3 tính điểm bất thường bằng cửa sổ trượt EWMA và ngưỡng cảnh báo
- `backend/app/defense/__init__.py` – Khởi tạo package defense
- `backend/app/defense/reward.py` – Hàm reward 5 thành phần tách biệt, giới hạn `[-10, 10]`
- `backend/app/defense/rules.py` – Baseline luật tĩnh Blue và kết hợp bộ nhớ miễn dịch
- `backend/app/defense/control.py` – Lớp L6 đánh giá rủi ro bắt buộc và `SimulatedApprover` tách biệt cho benchmark
- `backend/app/defense/response.py` – Lớp L7 thực thi 5 hành động enum mô phỏng có thời lượng cô lập và cooldown
- `backend/app/defense/approval_service.py` – Phê duyệt đồng thời nguyên tử chống tranh chấp, cấm tự duyệt, kiểm tra `asset.version` stale và ghi audit
- `backend/app/memory/__init__.py` – Khởi tạo package memory
- `backend/app/memory/encoder.py` – Bộ mã hóa vector L2-normalized và lược đồ 96 đặc trưng (tách nhãn thật)
- `backend/app/memory/bank.py` – `MemoryBank` cosine NumPy hỗ trợ top-k, ngưỡng tương đồng, loại trùng, xung đột, TTL, thu hồi, đóng băng và khối 22 chiều cố định
- `backend/app/memory/store.py` – Đồng bộ `MemoryBank` với bảng `memories` trong DB
- `backend/app/layers/__init__.py` – Khởi tạo package layers
- `backend/app/layers/schemas.py` – Schema Pydantic `extra="forbid"` tiếng Việt cho L1–L8 (L6/L8 không thể tắt)
- `backend/app/layers/runtime.py` – Giám sát thống kê xử lý và I/O mẫu đã che cho cả 8 lớp

## Backend – Policy (PPO), AI, Experiments, Lab & API
- `backend/app/policy/__init__.py` – Khởi tạo package policy
- `backend/app/policy/model_config.py` – Schema cấu hình mạng PPO, ràng buộc tham số và preset Small/Base/Deep
- `backend/app/policy/builder.py` – Khởi tạo SB3 PPO trên CPU với danh sách hàm kích hoạt cho phép (`Tanh`/`ReLU`)
- `backend/app/policy/inspector.py` – Kiểm tra từng lớp PyTorch, shape, công thức độc lập `(in+1)*out`, tổng `model.parameters()` và thiết bị thực tế
- `backend/app/policy/checkpoint.py` – Lưu và nạp checkpoint an toàn theo `model_id`, kiểm tra SHA-256 và signature
- `backend/app/policy/training_worker.py` – Worker huấn luyện `multiprocessing` (spawn) 1 job/lần có tiến độ, hủy và đánh giá validation
- `backend/app/policy/promotion.py` – Phê duyệt đưa checkpoint đạt validation vào sử dụng và rollback policy cũ
- `backend/app/ai/__init__.py` – Khởi tạo package ai
- `backend/app/ai/provider.py` – Protocol `AIProvider`, schema phản hồi JSON 4 trường và loại bỏ `evidence_id` ảo
- `backend/app/ai/redaction.py` – Ẩn danh hóa định danh, xóa nhãn thật và bọc log chống prompt injection
- `backend/app/ai/mock.py` – `MockAIProvider` xác định cho test và demo ngoại tuyến
- `backend/app/ai/openai_compat.py` – `OpenAICompatProvider` chỉ HTTPS, timeout, retry giới hạn tôn trọng `Retry-After`
- `backend/app/ai/service.py` – `AIService` quản lý hạn mức ngày (đếm cả retry), cache hash, 3 tác vụ giải thích, test kết nối Admin và fallback theo luật
- `backend/app/experiments/__init__.py` – Khởi tạo package experiments
- `backend/app/experiments/metrics.py` – Tính confusion matrix, P/R/F1/FPR, TTD/TTR, censored, availability, memory hit, latency p50/p95 và bộ đánh giá tập episode đóng băng
- `backend/app/experiments/svg.py` – Sinh biểu đồ cột SVG thuần cho luận án và so sánh run
- `backend/app/experiments/report.py` – Sinh báo cáo Markdown từ dữ liệu thật trong DB (`Chưa có dữ liệu` khi trống)
- `backend/app/experiments/runner.py` – CLI và dịch vụ chạy thực nghiệm `abc`, `arch`, `forgetting` kèm lưu DB & artifact
- `backend/app/lab/__init__.py` – Khởi tạo package lab (AC41)
- `backend/app/lab/sim_service.py` – Dịch vụ giả lập chỉ đọc `/health-snapshot` của nhóm (AC41)
- `backend/app/lab/adapter.py` – Adapter chỉ đọc có allowlist host, mapping ID, freshness, drift, stale và xử lý mất kết nối (AC41)
- `backend/app/api/__init__.py` – Khởi tạo package api
- `backend/app/api/errors.py` – Xử lý ngoại lệ chuẩn hóa `{code, message, trace_id}` đã che bí mật
- `backend/app/api/security.py` – Argon2, JWT HS256, RBAC `require_roles` và `WsTicketStore` dùng 1 lần
- `backend/app/api/routers/__init__.py` – Khởi tạo package routers
- `backend/app/api/routers/auth.py` – Endpoint `/auth/login`, `/auth/me`, `/auth/ws-ticket`
- `backend/app/api/routers/assets_topology.py` – Endpoint `/assets`, `/topology`, `/layers`
- `backend/app/api/routers/configurations.py` – Endpoint quản lý phiên bản cấu hình, diff, YAML import, export và rollback
- `backend/app/api/routers/runs_events.py` – Endpoint điều khiển run, replay, compare + SVG, events phân trang/lọc và trace
- `backend/app/api/routers/approvals_memories.py` – Endpoint hàng đợi phê duyệt và bộ nhớ miễn dịch
- `backend/app/api/routers/models_training.py` – Endpoint preview model, quản lý checkpoint, promotion và training jobs
- `backend/app/api/routers/ai_router.py` – Endpoint trạng thái AI, test kết nối (Admin), 3 tác vụ giải thích và lịch sử yêu cầu
- `backend/app/api/routers/experiments_audit_exports.py` – Endpoint thực nghiệm, nhật ký audit, xuất JSON/CSV (chống formula injection)/Markdown
- `backend/app/api/routers/ws.py` – WebSocket `/ws/runs/{run_id}` có ticket dùng 1 lần và backfill theo `after_seq`

## Backend – Tests
- `backend/tests/conftest.py` – Fixtures DB tạm, seed và người dùng 3 vai trò cho pytest
- `backend/tests/unit/test_layers_and_topology.py` – Kiểm thử đổi tham số cả 8 lớp L1–L8 và kiểm tra topology/khả dụng L7
- `backend/tests/unit/test_env_reward_memory.py` – Kiểm thử Gymnasium/SB3 env checker, tính xác định, tách nhãn thật, split manifest, reward, vòng đời memory và metric tính tay
- `backend/tests/unit/test_model_ppo_checkpoint.py` – Kiểm thử ModelConfig, Preview Small vs Base + công thức độc lập, nạp lại checkpoint xác định và chống path traversal/sửa đổi
- `backend/tests/unit/test_lab_adapter.py` – Kiểm thử LabHealthSnapshotAdapter (fresh, stale, disconnect, allowlist)
- `backend/tests/integration/test_api_rbac_workflow.py` – Kiểm thử `/health`, `/ready`, RBAC, phiên hết hạn, cross-run, workflow cấu hình, run snapshot, phê duyệt đồng thời và audit
- `backend/tests/integration/test_promotion_training_ws_csv.py` – Kiểm thử chống CSV formula injection, promotion/rollback model, training worker + khóa 1 job, WebSocket ticket và backfill
- `backend/tests/contracts/test_ai_contracts_and_canary.py` – Kiểm thử MockTransport (200/401/429/5xx/timeout/JSON lỗi/prompt injection/quota/cache) và test đối chứng khóa giả Canary

## Frontend & E2E
- `frontend/package.json` & `frontend/package-lock.json` – Khai báo và khóa dependency React/Vite/TS/React Flow/Vitest/Playwright
- `frontend/index.html`, `frontend/vite.config.ts`, `frontend/vitest.config.ts`, `frontend/eslint.config.js`, `frontend/tsconfig*.json` – Cấu hình build, lint, typecheck và unit test
- `frontend/playwright.config.ts` – Cấu hình Playwright E2E với `webServer` tự động trên cổng 8011 ở 1366×768
- `frontend/src/main.tsx`, `frontend/src/App.tsx`, `frontend/src/styles.css` – Điểm vào ứng dụng, router và giao diện SOC tối ưu 1366×768
- `frontend/src/types/api.ts` & `frontend/src/api/client.ts` – Kiểu dữ liệu và HTTP client xử lý token, lỗi và tải file
- `frontend/src/hooks/useAuth.tsx` & `frontend/src/hooks/useRunStream.ts` – Quản lý phiên đăng nhập và luồng WebSocket (sequence, dedup, backfill, fallback polling)
- `frontend/src/components/Layout.tsx`, `frontend/src/components/SvgLineChart.tsx`, `frontend/src/components/ConfirmDialog.tsx` – Bố cục khung, biểu đồ SVG thuần và hộp thoại xác nhận
- `frontend/src/pages/LoginPage.tsx` – Trang đăng nhập
- `frontend/src/pages/OverviewPage.tsx` – Trang Tổng quan trạng thái hệ thống, model, AI và phê duyệt
- `frontend/src/pages/TopologyPage.tsx` – Trang Bản đồ mạng React Flow L2/L3/L7 tương tác và thử mất kết nối giả lập
- `frontend/src/pages/SimulationPage.tsx` – Trang Mô phỏng Start/Pause/Resume/Stop/Reset/Step/Replay và luồng realtime
- `frontend/src/pages/TracePage.tsx` – Trang Truy vết sự kiện L1→L8, giải thích AI và nút mở cấu hình đúng phiên bản
- `frontend/src/pages/LayersPage.tsx` – Trang Cấu hình 3 tab System/Model/Network Layers, Preview PyTorch và workflow phê duyệt/rollback
- `frontend/src/pages/TrainingPage.tsx` – Trang Huấn luyện PPO nền, tiến độ và duyệt kích hoạt checkpoint
- `frontend/src/pages/MemoryPage.tsx` – Trang Bộ nhớ miễn dịch và kiểm thử ngưỡng tương đồng cosine trực tiếp
- `frontend/src/pages/ApprovalsPage.tsx` – Trang Phê duyệt hành động con người
- `frontend/src/pages/AIPage.tsx` – Trang Trợ lý AI, hạn mức và nút kiểm tra kết nối Admin
- `frontend/src/pages/ExperimentsPage.tsx` – Trang Thực nghiệm A/B/C, Small/Base/Deep, Forgetting và xuất báo cáo
- `frontend/src/pages/ComparePage.tsx` – Trang Đối chiếu hai run và xuất hình SVG (AC42)
- `frontend/src/pages/PresentationPage.tsx` – Trang Trình chiếu hội đồng gắn nhãn Phát lại (AC43)
- `frontend/src/pages/AuditPage.tsx` – Trang Nhật ký kiểm toán bất biến
- `frontend/src/test/setup.ts` & `frontend/src/test/App.test.tsx` – Unit test Vitest cho component cốt lõi
- `frontend/e2e/cyberimmune.spec.ts` – Kịch bản E2E Playwright bao phủ đăng nhập, đổi layer, chạy mô phỏng, duyệt/từ chối, phát lại, xuất báo cáo, rollback và RBAC

## Scripts (PowerShell 5.1 UTF-8 with BOM)
- `scripts/setup.ps1` – Cài đặt từ clone sạch (kiểm tra công cụ, dung lượng trống, sinh `.env`, cài Py 3.11, `uv sync`, migrate, seed, `npm ci`, `npm run build`)
- `scripts/start.ps1` – Kiểm tra cổng bận, khởi chạy uvicorn nền, ghi `.run/pids.json`, chờ `/ready`
- `scripts/stop.ps1` – Dừng an toàn chỉ tiến trình khớp PID, thời điểm khởi tạo và dòng lệnh của dự án
- `scripts/test.ps1` – Chạy toàn bộ lint, typecheck, pytest, frontend build, smoke experiment và tùy chọn `-E2E`
- `scripts/demo.ps1` – Tạo DB sạch cho demo, sinh tài khoản 1 lần, khởi chạy server và kiểm tra `/ready`
- `scripts/benchmark.ps1` – Đo CPU, RAM, dung lượng đĩa, smoke train và benchmark 1.000 episode đánh giá độc lập
- `scripts/create-user.ps1` – Tiện ích tạo tài khoản cục bộ cho 3 vai trò
- `scripts/e2e-server.ps1` – Máy chủ chuyên biệt cho Playwright E2E với DB tạm sạch

## Docs
- `docs/STATUS.md` – Nhật ký tiến độ, lệnh chạy và kết quả thực tế
- `docs/AC_MATRIX.md` – Bảng đối chiếu tiêu chí AC01–AC44
- `docs/CHANGES.md` – Danh sách file thêm/sửa theo module
- `docs/ARCHITECTURE.md` – Sơ đồ Mermaid kiến trúc, ERD và tuần tự phê duyệt
- `docs/LAYERS.md` – Đặc tả 8 lớp, Model/Network Layers, từ điển 96 feature và công thức reward
- `docs/API_AI.md` – Đặc tả AIProvider, bảo mật prompt, hạn mức và mở rộng native adapter
- `docs/THREAT_MODEL.md` – Phân tích 9 mối đe dọa ứng dụng và biện pháp kiểm soát
- `docs/EXPERIMENTS.md` – Thiết kế thực nghiệm luận án, câu hỏi nghiên cứu và số liệu thực đo
- `docs/DEMO.md` – Kịch bản demo hội đồng trong 7 phút
- `docs/LIMITATIONS.md` – Giới hạn mô phỏng và phân định phần nhóm tự phát triển

## 18/12/2026
### PowerShell
- scripts/start.ps1 — Lấy thời gian từ chính tiến trình vừa mở.
- scripts/stop.ps1 — Xác minh thư mục, thời gian, Python và tham số trước khi dừng. Giữ hồ sơ nếu không khớp.
- scripts/test-stop.ps1 — Thêm bảy ca giả lập.
- scripts/test.ps1 — Chạy kiểm thử dừng dịch vụ.
### Backend
- backend/app/cli.py — Xuất UTF-8 khi chuyển hướng stdout trên Windows.
- backend/app/experiments/runner.py — Escape Unicode cho JSON in ra console.
### Tài liệu
- docs/STATUS.md — Ghi kết quả chạy lại.
- docs/AC_MATRIX.md — Bổ sung bằng chứng và giới hạn.
- docs/CHANGES.md — Liệt kê thay đổi.

### Bổ sung sau E2E
- scripts/setup.ps1 — Bổ sung UTF-8 BOM.
- backend/app/settings.py — Che ticket trong log Uvicorn.

## 18/12/2026 — Đối chứng PPO và bộ nhớ trên cùng trạng thái

### Đặc tả
- CyberImmune_Master_Prompt.md — Làm rõ giả thuyết, phép đối chứng, quy tắc kiểm chứng và demo.

### Backend
- backend/app/experiments/metrics.py — So sánh đề xuất trước duyệt khi che bộ nhớ, đếm riêng tình huống lặp lại.
- backend/app/experiments/runner.py — Ghi kết quả theo seed và tập vào JSON và Markdown.
- backend/tests/unit/test_env_reward_memory.py — Kiểm tra mẫu số, mask và tính bất biến của quỹ đạo.
- backend/tests/integration/test_memory_comparison.py — Kiểm tra báo cáo với PPO thật.

### Tài liệu
- docs/EXPERIMENTS.md — Phương pháp, kết quả smoke và giới hạn của số liệu cũ.
- docs/AC_MATRIX.md — Đánh giá lại AC13 và AC32–37.
- docs/STATUS.md — Kết quả kiểm thử và phần còn thiếu.
- docs/CHANGES.md — Ghi danh sách thay đổi.

## 18/12/2026 — Hướng D

### Nghiên cứu và mô phỏng
- CyberImmune_Master_Prompt.md — Ghi bốn ưu tiên và yêu cầu kiểm chứng.
- backend/app/ai/redaction.py — Lọc thông tin họ và tập.
- backend/app/experiments/metrics.py — Ghi nhận từng tick đánh giá.
- backend/app/experiments/runner.py — Đối chứng, đo RSS, lưu checkpoint và đánh giá học tiếp.
- backend/app/memory/bank.py — Điểm hỗ trợ, chống đếm trùng, xung đột và hết hạn.
- backend/app/memory/store.py — Đồng bộ bằng chứng mới khi gộp.
- backend/app/simulation/catalog.py — Tập adaptation và gợi ý từ quan sát.
- backend/app/simulation/engine.py — Tuổi bộ nhớ cộng dồn và ID bằng chứng.
- backend/app/simulation/env.py — Tách seed học và seed tình huống.
- backend/app/simulation/splits.py — Băm đầu vào thực tế và kiểm tra trùng.

### Giao diện
- frontend/src/components/DecisionFlow.tsx — Chọn tick, theo dõi đề xuất và tác động.
- frontend/src/components/LearningResults.tsx — So sánh seed và mốc học.
- frontend/src/components/learning.css — Bố cục luồng quyết định.
- frontend/src/pages/SimulationPage.tsx — Kết nối luồng trực tiếp và phát lại.
- frontend/src/pages/ExperimentsPage.tsx — Hiển thị mẫu hợp lệ, kết quả và lịch sử.

### Kiểm thử
- backend/tests/integration/test_memory_comparison.py — Kiểm tra checkpoint và tập học.
- backend/tests/unit/test_adaptive_protocol.py — Seed, manifest, bộ nhớ và điều kiện giữ ứng viên.
- backend/tests/unit/test_env_reward_memory.py — Đổi nhãn ẩn trên cùng quan sát.
- frontend/src/test/LearningResults.test.tsx — Trường hợp thiếu dữ liệu và rollback.
- frontend/e2e/cyberimmune.spec.ts — Phát lại và chạy thí nghiệm qua UI.

### Tài liệu
- docs/AC_MATRIX.md — Phạm vi kiểm chứng mới.
- docs/STATUS.md — Tiến độ sau nghiên cứu.
- docs/DEMO.md — Phân biệt dữ liệu demo và research.
- docs/EXPERIMENTS.md — Giao thức mới và phân tách lịch sử.
- docs/PPO_MEMORY_RESULTS.md — Báo cáo từ artifact thực đo.
- docs/CHANGES.md — Danh sách file.

## Trợ lý nghiên cứu AI · Lựa chọn D

### Backend
- backend/app/ai/research.py — Tạo dữ liệu đối chiếu, kiểm tra cosine và gợi ý từ chỉ số.
- backend/app/ai/service.py — Xác minh bằng chứng, giới hạn thử lại và đo độ trễ.
- backend/app/ai/mock.py — Phản hồi thử nghiệm nghiên cứu.
- backend/app/ai/redaction.py — Ràng buộc riêng theo tác vụ.
- backend/app/ai/openai_compat.py — Giữ đúng trường usage nhà cung cấp trả.
- backend/app/api/routers/ai_router.py — Kiểm quyền phiên và cung cấp dữ liệu nghiên cứu.

### Giao diện và kiểm thử
- frontend/src/pages/AIPage.tsx — Mở trang nghiên cứu và hiển thị mức dùng.
- frontend/src/components/ResearchAssistant.tsx — Chọn nguồn, bảng bằng chứng, tải TXT.
- frontend/src/components/research.css — Bố cục kết quả.
- backend/tests/contracts/test_research_assistant.py — Phân quyền, giới hạn dữ liệu, phản hồi và quota.
- frontend/e2e/cyberimmune.spec.ts — Kiểm tra tư vấn, tải và quyền Viewer.

### Tài liệu
- CyberImmune_Master_Prompt.md — Ràng buộc trợ lý nghiên cứu.
- docs/API_AI.md — Hướng dẫn, giới hạn và API.
- docs/DEMO.md — Cách minh họa tư vấn.
- docs/STATUS.md — Kết quả chạy lại.
- docs/AC_MATRIX.md — Bằng chứng liên quan.
- docs/CHANGES.md — Nhật ký thay đổi.


## 19/12/2026 · Simulation / Mô phỏng · Chẩn đoán F1

- backend/app/experiments/metrics.py — diagnostics phân biệt hai mẫu số F1 bằng 0, đếm sự cố chưa khống chế và đề xuất phòng vệ có hành động thực thi khác (changed_defensive_actions). episode_endings ghi seed, số tick và lý do kết thúc trong kết quả đánh giá.
- backend/tests/unit/test_env_reward_memory.py — kiểm tra ba trường hợp F1.
- docs/STATUS.md — tiến độ backend.
- docs/AC_MATRIX.md — bằng chứng AC34.
- docs/CHANGES.md — lịch sử thay đổi.

## 21/12/2026 · Simulation / Mô phỏng · Blue offline

### Backend
- backend/app/experiments/recall.py — chính sách lai và tám nhóm đối chứng.
- backend/tests/unit/test_recall.py — chặn nhầm tài sản, kiểm tra ngưỡng và che Memory.

### Bằng chứng
- backend/recall-results.jsonl — chạy thăm dò ban đầu, không dùng kết luận.
- backend/recall-evidence/manifest.json — dữ liệu ghép cặp.
- backend/recall-evidence/results.json — chỉ số theo nhóm, seed và split.
- docs/STATUS.md — phương pháp, kết quả và giới hạn.
- docs/AC_MATRIX.md — kiểm chứng bổ sung.
- docs/CHANGES.md — danh sách thay đổi.

## 21/12/2026 · Simulation / Mô phỏng · Ưu tiên theo tín hiệu
- backend/app/experiments/recall.py — SignalPolicy và ba chế độ thử nghiệm.
- backend/tests/unit/test_recall.py — kiểm thử lọc tín hiệu, phục hồi, retry và xếp hạng.
- backend/signal-evidence/manifest.json — đầu vào Signal.
- backend/signal-evidence/results.json — kết quả Signal.
- backend/retry-evidence/manifest.json — đầu vào Retry.
- backend/retry-evidence/results.json — kết quả Retry.
- backend/ranked-evidence/manifest.json — đầu vào Rank.
- backend/ranked-evidence/results.json — kết quả Rank.
- docs/STATUS.md — đối chứng cùng kịch bản.
- docs/AC_MATRIX.md — bằng chứng bổ sung.
- docs/CHANGES.md — thay đổi.

## 21/12/2026 · Simulation / Mô phỏng · Phục hồi
- backend/app/defense/rules.py — kiểm tra đúng tài sản khi hòa điểm.
- backend/app/experiments/recall.py — tối ưu nhóm chạy, phục hồi và thống kê theo cặp.
- backend/tests/unit/test_recall.py — hồi quy và ghép cặp.
- docs/STATUS.md — phương pháp và kết quả.
- docs/AC_MATRIX.md — đối chiếu tiêu chí.
- docs/CHANGES.md — danh sách thay đổi.

### Bằng chứng
- backend/experiments/recovery/20261221T141606238355Z/manifest.json
- backend/experiments/recovery/20261221T141606238355Z/paired.json
- backend/experiments/recovery/20261221T141606238355Z/results.json
- backend/experiments/idle/20261221T141802496333Z/manifest.json
- backend/experiments/idle/20261221T141802496333Z/paired.json
- backend/experiments/idle/20261221T141802496333Z/results.json

## 21/12/2026 · Simulation / Mô phỏng · PPO, Memory và Dashboard

### Backend
- backend/app/policy/model_config.py — tùy chọn imitate_rank.
- backend/app/policy/imitation.py — học trước trên train.
- backend/app/policy/training_worker.py — tích hợp vào job.
- backend/app/experiments/runner.py — khởi tạo PPO mới.
- backend/app/experiments/recall.py — dùng chung SignalPolicy.
- backend/app/experiments/imitate.py — đối chứng 6 nhóm.
- backend/app/defense/signals.py — chiến lược tín hiệu và đồng thuận.
- backend/app/memory/bank.py — lọc theo kết quả.
- backend/app/api/routers/runs_events.py — lưu chiến lược theo phiên.
- backend/app/domain/schemas.py — danh sách chiến lược hợp lệ.
- backend/app/simulation/run_manager.py — thực thi qua cổng duyệt.
- backend/tests/unit/test_selective.py — kiểm thử bộ lọc và cấu hình.

### Frontend
- frontend/src/blueStrategies.ts — nhãn dùng chung.
- frontend/src/pages/LayersPage.tsx — bật học trước.
- frontend/src/pages/SimulationPage.tsx — chọn chiến lược.
- frontend/src/pages/OverviewPage.tsx — chiến lược của phiên.
- frontend/e2e/cyberimmune.spec.ts — kiểm tra tạo phiên và bước mô phỏng.

### Tài liệu và bằng chứng
- docs/STATUS.md
- docs/AC_MATRIX.md
- docs/CHANGES.md
- backend/experiments/imitate/20261221T145036203326Z/manifest.json
- backend/experiments/imitate/20261221T145036203326Z/paired.json
- backend/experiments/imitate/20261221T145036203326Z/results.json
- backend/experiments/imitate/20261221T151128808422Z/manifest.json
- backend/experiments/imitate/20261221T151128808422Z/paired.json
- backend/experiments/imitate/20261221T151128808422Z/results.json
