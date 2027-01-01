# Ma trận tiêu chí chấp nhận (AC01–AC44)

## 02/01/2027 · Simulation / Mô phỏng · Triển khai P1–P3, Hiệu chuẩn Warm-Start & Kiểm chứng 5-Seed Validation + Locked Test

| AC | Phạm vi bổ sung | Kết quả | File và bằng chứng |
|---|---|---|---|
| AC05, AC11, AC15, AC17–18 | P1 topology `cyberimmune-sim-v2` (tách `core_api → db-01`, bảo toàn `legacy_coupled_v1.yaml`), P2 `proactive_restore` ở L5 rules + `imitate_recover` & hiệu chuẩn Critic/Memory ở `imitate_rank`, P3 `min_similarity=0.92` + `min_anomaly_for_query=0.35` chặn nhiễu tick bình thường | Đạt (local) | `configs/network/{default,legacy_coupled_v1}.yaml`, `configs/layers/default.yaml`, `schemas.py`, `rules.py`, `engine.py`, `imitation.py`, `model_config.py`, `training_worker.py`, `cli.py`, `test_p1_p3_upgrades.py`, `test_layers_and_topology.py`, `test_codebase_optimizations_and_rbac.py` |
| AC20, AC32–37 | Nghiên cứu 5-seed Validation + Locked Test (`p1_p3_study.py`, 1.800 ep, `cyberimmune-exp-v2` đạt `11/11` `verify-artifacts --require-v2`) & checkpoint dev thật `ppo-research-s101-8e357d80` giữ nguyên cổng AC20 (`0/5` đạt `min_availability=0.65`, `5/5` đạt `min_f1` & nạp lại tất định; `mem_on - masked` dương `ΔF1=+0.0173` CI `[+0.0012,+0.0343]` trên `test_known_variant`) | Đạt (nghiên cứu & bảo vệ cổng) | `p1_p3_study.py`, `p1p3-research-20270101T172217Z-d7d803`, [P1_P3_UPGRADE_RESULTS.md](P1_P3_UPGRADE_RESULTS.md), `cli train --profile research --seed 101 --imitate-recover` |
| AC29–30, AC38, AC40 | Cập nhật UI P1–P3 (`LayersPage`, `TrainingPage`, `MemoryPage`, `TopologyPage`, `ExperimentsPage`), khử cảnh báo pytest `StarletteDeprecationWarning` (`pyproject.toml`); `scripts/test.ps1 -E2E` đạt (**143 pytest / 0 warnings**, `82` mypy, `14` Vitest, `5` Playwright, `7` PS) | Đạt (local) | `LayersPage.tsx`, `TrainingPage.tsx`, `MemoryPage.tsx`, `TopologyPage.tsx`, `ExperimentsPage.tsx`, `pyproject.toml`, `DEMO.md`, `abc-smoke-20270101T172628Z-e9f6b9`. CI từ xa, Docker và Live AI giữ trạng thái chưa kiểm chứng |

## 01/01/2027 · Simulation / Mô phỏng · Đưa bằng chứng Pareto/Ceiling/Memory vào DB, API và UI

| AC | Phạm vi bổ sung | Kết quả | File và bằng chứng |
|---|---|---|---|
| AC27, AC31, AC33 | Lưu/nhập `pareto_audit` qua `persist_experiment_summary`, CLI `import-artifact` (kiểm toán `v2` bắt buộc) & `experiment --suite pareto`, phục vụ đa biểu đồ SVG `?index=`, sửa lỗi 500→422 ở `errors.py` cho `@model_validator` | Đạt (local) | `runner.py`, `pareto_audit.py`, `cli.py`, `experiments_audit_exports.py`, `errors.py`, `test_pareto_persistence_and_ui_api.py`, nạp thật `pareto-research-20261227T161723Z-12d7e6` (`status: imported`) |
| AC28–30, AC38, AC40 | Thành phần `ParetoAuditResults` trên `ExperimentsPage` tải 2 SVG qua Bearer token (`apiRequestText`), `seed-demo` tự nạp `pareto-research-*`, ghi đề xuất thiết kế chờ duyệt P1–P3; `scripts/test.ps1 -E2E` đạt (`138` pytest, `14` Vitest, `5` Playwright, `7` PS) | Đạt (local) | `client.ts`, `ParetoAuditResults.tsx`, `ExperimentsPage.tsx`, `ParetoAuditResults.test.tsx`, `VALIDATION_PARETO_AND_CEILING.md`, `DEMO.md`, `README.md`, `abc-smoke-20270101T165250Z-757b57`. CI từ xa, Docker và Live AI giữ trạng thái chưa kiểm chứng |

## 27/12/2026 (đợt 6) · Simulation / Mô phỏng · Triển khai triệt để `CYBERIMMUNE_UPGRADE_DIRECTION` (WP1–WP5)

| AC | Phạm vi bổ sung | Kết quả | File và bằng chứng |
|---|---|---|---|
| AC31, AC33, AC38 | Chuẩn provenance bất biến `cyberimmune-exp-v2` trên mọi suite (`abc`, `arch` + `EpisodeManifest`, `forgetting`, `gate_diagnostic`, `pareto_audit`), bộ kiểm toán `verify_experiment_artifact`, mở rộng `/ready` (`storage`, `gate_state`, `data_warnings`), và 5 lệnh CLI vận hành (`doctor`, `verify-artifacts`, `backup`, `restore`, `seed-demo`) | Đạt (local) | `provenance.py`, `runner.py`, `gate_diagnostic.py`, `main.py`, `cli.py`, `test_upgrade_direction_wp1_wp5.py`, `cli doctor` (`healthy=true`), `verify-artifacts --require-v2` đạt trên cả `pareto-research-20261227T161723Z-12d7e6` và `abc-smoke-20261227T162334Z-916803` |
| AC20, AC32–36 | Nghiên cứu 5-seed chỉ trên `train`+`validation` (`pareto_audit.py`): phân rã trần khả dụng 6 counterfactual (`cf_decoupled_core_api=0.6586`), Validation Pareto + kiểm định `H1` (`ΔAvail=+0.0435`, CI `[+0.0134,+0.0736]`, `F1=0.2025`, `0/5` đạt AC20 giữ nguyên), và đường cong bộ nhớ 3 tỷ lệ độc lập (`retrieved` / `action_changed` / `outcome_improved`) + 2 SVG | Đạt (nghiên cứu & bảo vệ cổng) | `pareto_audit.py`, `imitation.py`, `svg.py`, `pareto-research-20261227T161723Z-12d7e6`, [VALIDATION_PARETO_AND_CEILING.md](VALIDATION_PARETO_AND_CEILING.md), `test_pareto_audit_smoke_end_to_end` |
| AC27–31, AC39–40 | Trace 1 chạm kèm `provenance` + `service_delta`, bảng AC20 quan sát/ngưỡng và cột `Người duyệt / Cổng AC20`, phân rã trần L7 trên `TopologyPage`, cảnh báo/lưu trữ trên `OverviewPage`, báo cáo Markdown chuẩn provenance, `scripts/demo.ps1` tự nạp `seed-demo` (UTF-8 BOM) & `docs/DEMO.md`; toàn bộ `scripts/test.ps1 -E2E` đạt (137 pytest, 81 mypy, 13 Vitest, 5 Playwright, 7 PS) | Đạt (local) | `runs_events.py`, `models_training.py`, `report.py`, `TracePage.tsx`, `TrainingEvidence.tsx`, `TrainingPage.tsx`, `OverviewPage.tsx`, `TopologyPage.tsx`, `api.ts`, `scripts/demo.ps1`, `docs/DEMO.md`. CI từ xa chưa chạy trên working tree chưa commit; Docker & Live AI giữ trạng thái chưa kiểm chứng |

## 27/12/2026 (đợt 5) · Simulation / Mô phỏng · Tối ưu hiệu năng, vá RBAC xuất dữ liệu và vệ sinh BOM

| AC | Phạm vi bổ sung | Kết quả | File và bằng chứng |
|---|---|---|---|
| AC04, AC27, AC31 | Vá rò rỉ phiên riêng ở `/exports/{json,csv,report.md}`, thoát SQL `LIKE` wildcard ở `/runs`, `/events`, `/audit`, chặn path traversal ở `/experiments/{id}/figure` | Đạt | `runs_events.py`, `experiments_audit_exports.py`, `report.py`, `test_exports_enforce_private_run_rbac`, `test_search_escapes_sql_like_wildcards_and_figure_blocks_traversal` |
| AC11–12, AC17–18, AC20 | Tối ưu `TopologyGraph`, `MemoryBank` cache, `SimulationEngine`, `RunManager` (giữ tính tất định); sửa `key_assets` và gộp đánh giá 1 lượt ở `gate_diagnostic` | Đạt | `topology.py`, `bank.py`, `engine.py`, `signals.py`, `run_manager.py`, `metrics.py`, `gate_diagnostic.py`, `test_gate_diagnostic_populates_key_assets_single_pass`, `test_topology_precomputed_and_memory_bank_cache_accuracy` |
| AC01, AC28–29, AC38 | Tách chunk frontend (`React.lazy` + `manualChunks`), chống chồng polling (`TrainingPage`, `useRunStream`), `PresentationPage` error/aria, kiểm tra tự động BOM repo; `scripts/test.ps1 -E2E` đạt (133 pytest, 13 Vitest, 5 Playwright, 7 PS, smoke ABC) | Đạt (local) | `App.tsx`, `vite.config.ts`, `TrainingPage.tsx`, `PresentationPage.tsx`, `useRunStream.ts`, `test_utf8_bom_hygiene_matches_repo_rules`, `abc-smoke-20261227T142535Z-6e272f`. CI từ xa đã đạt đến `21de6e9` (run `52105643070`), working tree mới chưa push |

## 27/12/2026 (đợt 3) · Simulation / Mô phỏng · Sweep reward và kiểm thử

| AC | Phạm vi bổ sung | Kết quả | File và bằng chứng |
|---|---|---|---|
| AC20, AC32 | Sweep `w_disrupt` 1.8/3.6/7.2 trên warm-start, 5 seed × 20 validation episode, giữ nguyên promotion gate | Đạt phép chẩn đoán; 0/15 qua đủ gate. Mức 3.6 có availability TB cao nhất 0.5342, dưới 0.65 | `gate_diagnostic.py`, test `test_gate_diagnostic_supports_reward_sweep_and_warm_only`, [báo cáo](REWARD_SWEEP_RESULTS.md), ba artifact `gate-research-20261227T112*` |
| AC38 | Full local E2E sau thay đổi sweep; remote CI trước sweep | Local đạt: 128 pytest, 13 Vitest, 5 Playwright, 7 PowerShell. GitHub Actions run 52104353207 success cho commit sweep `8cf5db9` (và run 52105643070 cho `21de6e9`) | `scripts/test.ps1 -E2E`, `abc-smoke-20261227T113317Z-170a1a`, [GitHub Actions](https://github.com/anh-pc/capstone-2/actions/runs/52104353207) |

## 27/12/2026 (đợt 2) · Simulation / Mô phỏng · Thí nghiệm đa seed dài, cổng duyệt PPO thật, tài nguyên kiến trúc và E2E đa màn hình

| AC | Phạm vi bổ sung | Kết quả | File và bằng chứng |
|---|---|---|---|
| AC20 | Chẩn đoán cổng duyệt bằng 15 checkpoint PPO thật (`cold_no_memory`, `cold_with_memory`, `warm_imitate_rank` × 5 seed) giữ nguyên tuyệt đối `DEFAULT_PROMOTION_CRITERIA` | Đạt (chẩn đoán & bảo vệ cổng) | `app/experiments/gate_diagnostic.py`, `test_gate_diagnostic_saves_real_checkpoints_and_preserves_criteria`, `gate-research-20261227T105312Z-8921ad` (`0/15` qua cổng do `min_availability=0.65` và cấu trúc L7; `warm_imitate_rank` đạt `5/5` ở `min_f1>=0.15` với F1 TB `0.1917`) |
| AC29–30 | Skip-link bàn phím (`#main-content`), responsive `@media` (`960px`/`640px`), kiểm chứng Playwright E2E trên 4 kích thước (`1920×1080`, `1366×768`, `768×1024`, `390×844`) và điều hướng bàn phím | Đạt (tự động hóa Chromium) | `Layout.tsx`, `styles.css`, `{Training,Experiments,Simulation,Topology}Page.tsx`, `cyberimmune.spec.ts` (5/5 Playwright passed, 0 tràn ngang trên 5 tuyến chính) |
| AC32–37 | ABC Research 5 seed (8.000 ep, đầy đủ FPR/Miss/Cost/Latency/missing-seed/memory_effect_breakdown), Arch Research 5 seed (lấy mẫu RSS 20 ms + `gc.collect()` + `rss_delta_peak_mb`), Forgetting Research | Đạt | `metrics.py`, `runner.py`, `test_research_diagnostics_and_gate.py`, `abc-research-20261227T103838Z-54fef2`, `arch-research-20261227T104813Z-027427`, `forgetting-research-20261227T105236Z-3e7d7e`, `docs/PPO_MEMORY_RESULTS.md` |
| AC41, AC44 | Xác minh môi trường trình diễn & giới hạn | Chưa kiểm chứng (Docker / Live AI) | Máy đích không cài `docker` CLI/Desktop nên không chạy được `docker compose up` (dùng native `start.ps1` cho demo); Live AI không ưu tiên theo yêu cầu |

## 27/12/2026 · Simulation / Mô phỏng · Kiểm chứng toàn workspace

| AC | Phạm vi bổ sung | Kết quả | File và bằng chứng |
|---|---|---|---|
| AC29–30, AC38 | Chuỗi cục bộ `scripts/test.ps1 -E2E`, responsive desktop/tablet/mobile, bàn phím, smoke ABC | Đạt local: 127 pytest, 13 Vitest, 5 Playwright, 7 PowerShell; smoke ABC 12 episode mỗi split, `split_overlap_passed=true` | `frontend/e2e/cyberimmune.spec.ts`, `scripts/test.ps1`; smoke `abc-smoke-20261227T104233Z-d8dd4b`. CI từ xa chưa chạy trên working tree hiện tại |

## 27/12/2026 · Simulation / Mô phỏng · Bằng chứng gate PPO research

| AC | Phạm vi bổ sung | Kết quả | File và bằng chứng |
|---|---|---|---|
| AC19–20, AC32, AC35 | Chẩn đoán 15 checkpoint PPO thật trên cùng 20 seed validation; ba chế độ × năm seed; checkpoint được lưu/nạp checksum và thử promotion với gate không đổi | Đạt chẩn đoán, chưa có model đủ điều kiện: 0/15 qua gate. `warm_imitate_rank` đạt F1 5/5 nhưng availability 0/5; mọi checkpoint bị chặn | `backend/app/experiments/gate_diagnostic.py`, `artifacts/experiments/gate-research-20261227T104423Z-ecf2d0/`, [báo cáo](GATE_DIAGNOSTIC_RESULTS.md). Không hạ ngưỡng; không kích hoạt model |

## 27/12/2026 · Simulation / Mô phỏng · Hoàn thiện quy trình duyệt checkpoint, bàn phím hộp xác nhận và bằng chứng CI từ xa

| AC | Phạm vi bổ sung | Kết quả | File và bằng chứng |
|---|---|---|---|
| AC19–20 | Luồng HTTP `POST /api/v1/models/{id}/{promote,rollback}` (RBAC 403, lý do 422, từ chối 409, 404, chuyển trạng thái `active`/`archived`, audit) và UI xác nhận kèm lý do trên `TrainingPage` | Đạt (tự động hóa API/UI) | `TrainingPage.tsx`, `test_model_promotion_api.py`, `TrainingPage.test.tsx`. Ghi chú của lượt kiểm tra trước: lúc đó chưa có checkpoint vượt `min_f1 = 0.15`. Research gate sau đó đạt F1 ở 5/15 checkpoint warm-start nhưng 0/15 qua đủ gate do availability; chưa kích hoạt model |
| AC29–30 | Hỗ trợ phím `Escape`, focus khởi tạo và `aria-describedby` trên `ConfirmDialog`, thông báo tiếng Việt đầy đủ ở `TrainingPage` | Đạt một phần | `ConfirmDialog.tsx`, `TrainingPage.tsx`, `App.test.tsx`, `TrainingPage.test.tsx`, 4/4 Playwright E2E. Chưa kiểm tay mọi kích thước màn hình |
| AC38 | CI từ xa GitHub Actions (`windows-latest`) cùng toàn bộ chuỗi cục bộ `scripts/test.ps1 -E2E` (123 pytest, 13 Vitest, 4 Playwright, 7 PS, smoke ABC `abc-smoke-20261227T100603Z-56fa6f`) | Đạt | `.github/workflows/ci.yml`, GitHub Actions `completed/success` trên `c0eb6a3` ([run 51434838978](https://github.com/anh-pc/capstone-2/actions/runs/51434838978)) và các commit `73f99a9`, `f88a133`, `61011db`, `788b1c5` |

## 24/12/2026 · Simulation / Mô phỏng · Kiểm chứng sửa lỗi chiến lược Blue chọn lọc, học trước Rank và khống chế duyệt tay

| AC | Phạm vi bổ sung | Kết quả | File và bằng chứng |
|---|---|---|---|
| AC14, AC17–18, AC25 | Khống chế sự cố khi duyệt tay (`apply_external_approved_action`), lưu vector tiền hành động + cờ `contained`, đồng bộ bộ nhớ tự động xuống DB, tách `MemoryBank.selective` theo instance, hỗ trợ `selective` ở `/api/memories/query` và hiển thị `confidence`/`memory_influence` | Đạt | `simulation/engine.py`, `simulation/run_manager.py`, `memory/bank.py`, `api/routers/approvals_memories.py`, `test_human_approved_action_contains_incident_and_enables_selective_memory`, `test_interactive_automated_containment_persists_to_db` |
| AC08, AC19, AC23 | An toàn seed manifest/chế độ train/hủy job trong `imitate_rank`, đồng bộ `imitate_rank` trên `configs/models/*.yaml`, `ai/research.py` và `ResearchAssistant.tsx` | Đạt | `policy/imitation.py`, `policy/training_worker.py`, `configs/models/{small,base,deep}.yaml`, `ai/research.py`, `ResearchAssistant.tsx`, `test_imitate_rank_handles_unlisted_seed_cancellation_and_eval_mode` |
| AC27–30, AC38 | Audit chiến lược khi tạo run, `strategy_diff` ở API & UI so sánh run, cột `Chiến lược` trong báo cáo Markdown, bỏ BOM `blueStrategies.ts`, neo đường dẫn xuất `recall`/`imitate`, toàn bộ `scripts/test.ps1 -E2E` đạt (122 pytest, 10 Vitest, 4 Playwright, 7 PS, smoke ABC) | Đạt (local) | `api/routers/runs_events.py`, `experiments/{report,recall,imitate}.py`, `ComparePage.tsx`, `blueStrategies.ts`, `test_compare_runs_strategy_diff_and_research_imitate_rank`, `abc-smoke-20261223T204533Z-2dc4d0`. Chưa chạy CI từ xa, Docker hay API AI thật |

## 21/12/2026 · Simulation / Mô phỏng · Kiểm chứng đồng nhất mã cũ – mới

| AC | Phạm vi bổ sung | Kết quả | File và bằng chứng |
|---|---|---|---|
| AC08, AC19 | Đồng bộ `ent_coef` trên YAML/UI, `for_job` ở `runner._train_ppo`, trọng số profile + seed validation chuẩn ở `training_worker` và tự phục hồi khóa 1 job khi worker chết | Đạt | `configs/models/*.yaml`, `LayersPage.tsx`, `TrainingPage.tsx`, `runner.py`, `training_worker.py`, `test_runner_train_ppo_uses_for_job_for_non_power_of_two_short_budget`, `test_training_worker_applies_profile_weights_canonical_seeds_and_reconciles_dead_proc` |
| AC10, AC17–18, AC32 | `cli.py eval` khôi phục `memory.json` khi đánh giá checkpoint C và hỗ trợ `--mask-memory` cho C-off; sửa `expires_at_tick` theo tick nguồn ở `memory/store.py` | Đạt | `cli.py`, `memory/store.py`, `test_cli_eval_restores_checkpoint_memory_and_honors_mask_flag`, `test_persist_memory_tick_offset_and_run_manager_live_sync_and_resume` |
| AC14, AC25–26 | Đồng bộ bộ nhớ khi duyệt hành động con người trên phiên không đóng băng và khôi phục `tick`/thống kê khi resume sau restart | Đạt | `simulation/run_manager.py`, `test_persist_memory_tick_offset_and_run_manager_live_sync_and_resume` |
| AC29–30, AC38 | Nhãn tiếng Việt cho `unresolved`/`early_loss`/chỉ số nghiên cứu AI, chống `NaN` SVG trên `TrainingEvidence`, sửa strict-null ở `DecisionFlow`, toàn bộ `scripts/test.ps1 -E2E` đạt (98 pytest, 10 Vitest, 3 Playwright, 7 PS, smoke ABC) | Đạt (local) | `TrainingEvidence.tsx`, `LearningResults.tsx`, `DecisionFlow.tsx`, `ResearchAssistant.tsx`, `TrainingEvidence.test.tsx`, `LearningResults.test.tsx`, `abc-smoke-20261221T085107Z-b3c9b1`. Chưa chạy CI từ xa, Docker hay API AI thật |

## 19/12/2026 · Simulation / Mô phỏng · Kiểm chứng P0–P2

| AC | Phạm vi | Kết quả | Mã nguồn và kiểm thử |
|---|---|---|---|
| AC16 | Chi phí cuối lượt, biên clip và cách chấm tham chiếu | Đạt | `defense/reward.py`, `simulation/engine.py`, `test_terminal_costs.py` |
| AC08, AC15 | Cấu hình entropy trên PPO thật, đo lặp trong từng lượt | Đạt | `policy/builder.py`, `experiments/metrics.py`, `test_exploration.py` |
| AC17, AC18 | Dung lượng, ưu tiên mẫu, TTL và đóng băng bộ nhớ | Đạt | `memory/bank.py`, `test_memory_capacity.py` |
| AC10, AC37 | Nạp lại checkpoint và bank, phát hiện tệp bị đổi, tiếp tục từ mốc đã giữ | Đạt | `policy/checkpoint.py`, `memory/snapshot.py`, `test_checkpoint_memory.py`, `test_adaptation_checkpoints_and_no_test_training` |
| AC32–35 | A/B/C/C-off ghép cặp trên validation | Đạt trong phạm vi validation | `experiments/reward_memory.py`, `test_paired_validation_is_reproducible`, [số cặp và lệnh](REWARD_PPO_MEMORY_AUDIT.md) |

Không nâng mức kết luận về chất lượng học hay thay đổi trạng thái các phần chưa kiểm tra thủ công. Phân loại bắt buộc và nên có theo bảng AC01–44 bên dưới.

## 19/12/2026 · Simulation / Mô phỏng · Đối chứng reward và bộ nhớ

| AC | Kiểm tra bổ sung | Trạng thái | Bằng chứng |
|---|---|---|---|
| AC08, AC10 | Cấu hình PPO, seed và đường lưu/nạp mô hình | Đạt | `policy/model_config.py`, `test_job_seed_and_short_rollout`, `test_model_ppo_checkpoint.py` |
| AC16 | Trọng số reward đi qua train và eval | Đạt | `experiments/runner.py`, `test_profile_reward_reaches_every_train_and_evaluation_tick` |
| AC17, AC18 | TTL, chuẩn hóa, đóng băng, bằng chứng duyệt trễ | Đạt | `memory/{bank,store}.py`, `simulation/engine.py`, `test_memory_expiry.py`, `test_delayed_memory_uses_evidence_from_the_proposal_tick` |
| AC32–35 | Khả năng lặp đối chứng 2×2, A và C-off trên validation | Đạt | `experiments/reward_memory.py`, `test_paired_validation_is_reproducible`, [lệnh và số cặp](REWARD_PPO_MEMORY_AUDIT.md) |

Đây là kiểm tra cơ chế thí nghiệm. Chưa chứng minh lợi ích chung của Memory hoặc phạt cooldown. Giữ nguyên phân loại và các mục khác trong bảng AC01–44 bên dưới.

## 19/12/2026 · Simulation / Mô phỏng · Kết thúc episode

| AC | Phạm vi đã kiểm tra | Kết quả | File và bằng chứng |
|---|---|---|---|
| AC12, AC33 | Lý do kết thúc theo từng điều kiện, kể cả lượt học dở | Đạt | `backend/app/simulation/{env,splits}.py`, `test_manifest_records_reasons_per_condition_and_preserves_hashes`, `test_manifest_training_budget_only_marks_unfinished_training`, `test_manifest_rejects_unfinished_evaluation` |
| AC32, AC37 | Đối chiếu tick và lý do của ABC, các mốc PPO và giới hạn truy xuất | Đạt | `backend/app/experiments/{metrics,runner}.py`, `test_abc_same_state_report`, `test_adaptation_checkpoints_and_no_test_training` |

Từ backend chạy `uv run --offline pytest -q tests/unit/test_adaptive_protocol.py tests/integration/test_memory_comparison.py` (13 qua). Trong smoke ABC cả 64 lượt theo điều kiện có lý do. Loại trường mới khỏi bản sao trong RAM cho manifest giống hệt lần chạy nền. Bằng chứng này chỉ áp dụng cho phạm vi ghi trong bảng.

## 19/12/2026 · Simulation / Mô phỏng · Giới hạn truy xuất

AC17–18, AC34, AC37 bổ sung kiểm chứng. Trong backend dùng `uv run --offline pytest -q`. test_retrieval_limit_filters_before_ranking_without_deletion kiểm tra hết hạn, mức hỗ trợ, thứ tự thêm và bảo toàn dữ liệu. test_adaptation_checkpoints_and_no_test_training kiểm tra các seed, manifest và giới hạn không tác động. frontend/e2e/cyberimmune.spec.ts kiểm tra bảng và liên kết CSV. frontend/src/test/LearningResults.test.tsx kiểm tra F1 thiếu và cảnh báo. Chưa kiểm chứng tác động đa seed hay tiết kiệm RAM.

## 19/12/2026 · Simulation / Mô phỏng · Đánh giá PPO và bộ nhớ

Bổ sung bằng chứng cho AC16–18, AC34–35 và AC37. Chạy scripts/test.ps1 -E2E. test_cooldown_penalty_is_opt_in kiểm tra mặc định. test_delayed_actions_count_once_per_actual_asset đếm theo thiết bị thực thi. test_different_actions_quarantine_all_conflicting_records kiểm tra xung đột lặp lại. test_bootstrap_uses_complete_seed_pairs dùng bootstrap phân vị 95% trên 10.000 mẫu ghép theo seed, seed lấy mẫu 42, dưới 5 cặp trả N/A. Đây là lựa chọn thăm dò. test_adaptation_checkpoints_and_no_test_training và Playwright kiểm tra mốc giữ lại và giao diện validation. Không mở rộng kết luận sang duyệt Admin hay CI.

## Trợ lý AI · Kiểm tra bổ sung

| AC | Phạm vi | Trạng thái | File và bằng chứng |
|---|---|---|---|
| AC04 | Phiên riêng và phân quyền trợ lý | Đạt | ai_router.py, test_private_run_not_visible_to_other_analyst, test_research_roles_and_input |
| AC21–22 | Cấu hình Offline và mock HTTP | Đạt | service.py, test_ai_contracts_and_canary.py. Kết nối Live chưa kiểm chứng |
| AC23 | Phân tích PPO, ABC, bộ nhớ chỉ đọc | Đạt | research.py, test_review_validation_and_paired_results, test_local_cross_check_does_not_change_verified_records, test_only_aggregates_leave_memory_and_evidence_is_required |
| AC24 | Lượt thử còn lại và usage thiếu | Đạt | openai_compat.py, test_one_remaining_attempt_and_partial_token_usage. Chưa thử đồng thời |
| AC29/38 | UI, tải TXT và Viewer | Đạt | ResearchAssistant.tsx, cyberimmune.spec.ts, 3 Playwright qua trên máy local |
| AC44 | Adapter native | Chưa kiểm chứng | Chưa có thông tin nhà cung cấp |

Từ backend chạy `uv run --offline pytest -q tests/contracts`. Từ gốc chạy `powershell -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E`. Không gọi nhà cung cấp thật.

## Cập nhật sau hướng D · 18/12/2026

Bảng này ưu tiên hơn các đánh giá cũ bên dưới. Trạng thái áp dụng cho phạm vi đã kiểm tra trong từng dòng. [Báo cáo research](PPO_MEMORY_RESULTS.md) ghi lệnh, số liệu và file thực đo. Từ backend chạy `uv run --offline pytest -q`. Từ gốc chạy `powershell -ExecutionPolicy Bypass -File scripts/test.ps1 -E2E`.

| AC | Trạng thái | Phạm vi và bằng chứng |
|---|---|---|
| AC13 | Đạt | catalog.py, redaction.py, test_observations_memory_and_ai_independent_of_hidden_labels, giữ nguyên quan sát và đổi nhãn trong fixture |
| AC17–18 | Đạt | bank.py, engine.py, test_memory_support_expiry_and_freezing và test_different_actions_quarantine_all_conflicting_records |
| AC19–20 | Chưa kiểm chứng | Đã kiểm tra nhánh học tiếp riêng bằng test_offline_retention_gate. Không kích hoạt model ứng dụng hoặc kiểm tay quy trình Admin trong lượt này |
| AC29–30 | Chưa kiểm chứng | DecisionFlow.tsx, LearningResults.tsx, cyberimmune.spec.ts, 2 E2E qua. Chưa kiểm tay mọi kích thước và bàn phím |
| AC32 | Đạt | metrics.py, runner.py, test_abc_same_state_report, ABC research ghép đủ 4 điều kiện trên hai tập |
| AC33 | Đạt | splits.py, env.py, test_real_duplicate_with_changed_ids_fails, test_disjoint_episode_seeds_and_adaptation. Hai manifest ABC và forgetting không báo trùng |
| AC34 | Đạt | metrics.py, runner.py, test_metrics_hand_computed_fixture_and_zero_denominator_na. Hiệu F1 thiếu trong forgetting giữ null |
| AC35 | Đạt | runner.py, test_pairing_by_seed_with_zero_and_missing, 5 seed × 200 episode mỗi tập và điều kiện. Số cặp F1 hợp lệ ghi riêng |
| AC36 | Đạt | runner.py, arch research 3 preset, 1 seed, đo RSS mỗi 20 ms |
| AC37 | Đạt | runner.py, test_adaptation_checkpoints_and_no_test_training. Hai ứng viên cùng đánh giá lại 15 seed validation, học trên adaptation |
| AC38 | Chưa kiểm chứng | Bộ test local exit 0, chưa chạy CI từ xa |

## Lịch sử rà soát trước hướng D ngày 18/12/2026

Bảng sau thay thế đánh giá cũ cho các AC liên quan. Các dòng lịch sử còn lại chưa được xác minh lại trong lượt này. Phép đo mới chỉ hoàn thành một phần AC32.

| AC | Trạng thái | Bằng chứng và kiểm tra cần làm |
|---|---|---|
| AC13 | Chưa kiểm chứng | `catalog.py` tạo gợi ý từ nhãn. Cần thử đổi nhãn trong fixture giữ nguyên quan sát, kiểm tra toàn bộ đầu vào PPO, bộ nhớ và AI. Chưa kết luận Blue nhận nhãn. |
| AC32 | Chưa kiểm chứng | `experiments/metrics.py`, `runner.py`. Phép so sánh cùng trạng thái đã đạt theo 3 test dưới đây. Cần chứng minh lịch ngoại sinh ghép cặp bằng manifest đầy đủ. |
| AC33 | Chưa đạt | `runner.py` tạo manifest từ `seeds[0]`. `simulation/splits.py` băm cả tên tập và seed. Cần lưu mọi seed và test âm với nội dung trùng mang ID khác. |
| AC34 | Chưa đạt | `run_forgetting_suite` thay F1 thiếu bằng 0 khi tính hiệu. Cần giữ N/A nếu thiếu một vế. |
| AC35 | Chưa đạt | `run_abc_suite` chưa công bố số cặp hợp lệ và seed bị thiếu cho từng phép so sánh. Cần đối chiếu 1.000 lượt với số seed tình huống phân biệt, xem EXPERIMENTS. |
| AC36 | Chưa đạt | `_train_ppo` chỉ lấy max RAM trước và sau học. Cần đo trong khi học để báo đỉnh. |
| AC37 | Chưa đạt | `run_forgetting_suite` dùng `test_novel` cho giai đoạn học thêm của suite này. Cần tập adaptation độc lập. |

Từ `backend`, chạy `uv run --offline pytest -q -k same_state` cho `test_same_state_memory_counts_and_missing_denominators`, `test_same_state_memory_only_masks_features_without_second_step` và `test_abc_same_state_report`. Cả ba đã qua trong bộ 39 test. Bằng chứng smoke nằm trong `artifacts/experiments/abc-smoke-20261218T143836Z-222b09/{summary.json,report.md}`.

## Lịch sử phần bắt buộc (AC01–AC40)

| AC | Nhóm | Trạng thái | File liên quan | Test ID | Lệnh kiểm chứng | Bằng chứng |
|---|---|---|---|---|---|---|
| AC01 | Khởi động | Đạt | `scripts/{setup,start,stop,test,create-user}.ps1` | Clean-clone in `D:\cyber immune clone` | `setup.ps1`, `test.ps1`, `start.ps1`, `stop.ps1`, `demo.ps1` | 8 file `.ps1` lưu UTF-8 BOM (`EF BB BF`), PS 5.1; đã vượt trọn vẹn từ bản sao sạch trong đường dẫn có dấu cách |
| AC02 | Dữ liệu | Đạt | `backend/migrations/versions/0001_initial.py`, `backend/app/persistence/seed.py`, `backend/app/cli.py` | `test_health_ready_openapi_error_format_and_idempotent_seed` | `uv run alembic upgrade head; uv run python -m app.cli seed` | 4 vùng, 7 tài sản (có `db-01` critical), 6 sự kiện mẫu, seed idempotent, không commit mật khẩu |
| AC03 | Health/API | Đạt | `backend/app/main.py`, `backend/app/api/errors.py` | `test_health_ready_openapi_error_format_and_idempotent_seed` | `uv run pytest -q` | `/health`, `/ready`, `/openapi.json`, lỗi `{code, message, trace_id}`, chạy đầy đủ khi thiếu AI key |
| AC04 | RBAC/Auth | Đạt | `backend/app/api/security.py`, `backend/app/api/routers/auth.py`, `ws.py` | `test_rbac_expired_token_cross_run_and_ws_ticket`, `test_websocket_ticket_rejection_single_use_and_after_seq_backfill`, E2E | `uv run pytest -q`, `npx playwright test` | 401/403, token hết hạn `TOKEN_EXPIRED`, private run trả 404 chéo user, WS ticket 1 lần |
| AC05 | System Layers | Đạt | `backend/app/layers/{schemas,runtime}.py`, `frontend/src/pages/LayersPage.tsx` | 8 test `test_l1_*`..`test_l8_*` trong `test_layers_and_topology.py` | `uv run pytest -q tests/unit/test_layers_and_topology.py` | Đủ 8 lớp có test đổi tham số làm đổi đầu ra/nhịp, L6/L8 `Literal[True]`, nút Xem I/O đã che |
| AC06 | Config Versioning | Đạt | `backend/app/persistence/config_service.py`, `configurations.py` | `test_config_versioning_workflow_stale_version_rollback_and_run_snapshot`, E2E | `uv run pytest -q`, `npx playwright test` | Draft→Validate→Diff→Approve→Activate, 409 `STALE_VERSION`, SHA-256, Rollback tạo v3 mới |
| AC07 | Run Snapshot | Đạt | `backend/app/persistence/config_service.py`, `runs_events.py` | `test_config_versioning_workflow_stale_version_rollback_and_run_snapshot` | `uv run pytest -q` | Run chụp `config_snapshot` bất biến, sửa cấu hình chỉ ảnh hưởng run mới, từ chối YAML không an toàn |
| AC08 | Model Layers UI | Đạt | `backend/app/policy/model_config.py`, `frontend/src/pages/LayersPage.tsx` | `test_model_config_validation_rules` | `uv run pytest -q tests/unit/test_model_ppo_checkpoint.py` | 1–4 lớp ẩn/nhánh, 8–256 neuron, preset Small/Base/Deep, nhánh bất đối xứng, validate lr/gamma/batch_size |
| AC09 | Model Preview | Đạt | `backend/app/policy/inspector.py`, `models_training.py`, `LayersPage.tsx` | `test_model_preview_small_vs_base_and_independent_actor_critic`, E2E | `uv run pytest -q`, `npx playwright test` | Preview model PyTorch thật: Small 9,673 vs Base 23,401 params, khớp `(in+1)*out`, đổi Actor giữ nguyên Critic |
| AC10 | Checkpoints | Đạt | `backend/app/policy/checkpoint.py` | `test_checkpoint_save_reload_determinism_and_security` | `uv run pytest -q tests/unit/test_model_ppo_checkpoint.py` | Lưu zip + metadata/SHA-256/signature/versions, nạp lại deterministic khớp 100%, từ chối path traversal & sửa đổi |
| AC11 | Network Layers | Đạt | `backend/app/simulation/topology.py`, `frontend/src/pages/TopologyPage.tsx` | `test_topology_rejects_*`, `test_topology_simulated_disconnect_and_recovery_affects_availability` | `uv run pytest -q` | React Flow L2/L3/L7, legend, kiểm tra VLAN/CIDR/overlap/missing node, cô lập `db-01` giảm khả dụng 1.0→0.2 |
| AC12 | Gymnasium Env | Đạt | `backend/app/simulation/{env,engine}.py` | `test_gymnasium_and_sb3_env_checker_and_determinism` | `uv run pytest -q tests/unit/test_env_reward_memory.py` | Vượt cả `gymnasium` & `sb3` `check_env`, xác định theo seed/action, không đọc đồng hồ thật |
| AC13 | Scenarios/Red | Đạt | `backend/app/simulation/catalog.py`, `redaction.py` | `test_ground_truth_separation_and_split_manifest_zero_overlap` | `uv run pytest -q` | Đủ 6 họ kịch bản tổng hợp, tách hoàn toàn `ground_truth` khỏi feature schema & prompt AI |
| AC14 | Run Controls/Replay | Đạt | `backend/app/simulation/run_manager.py`, `SimulationPage.tsx` | `test_run_step_replay_trace_exports_and_concurrent_approvals`, E2E | `uv run pytest -q`, `npx playwright test` | Start/Pause/Resume/Stop/Reset/Step/Replay thật; Replay chỉ đọc DB, gắn nhãn `Phát lại` |
| AC15 | Blue Rules & PPO | Đạt | `backend/app/defense/rules.py`, `app/policy/builder.py` | `test_health_ready_*`, `test_training_job_sync_completion_and_single_job_lock` | `uv run pytest -q`, `app.cli train --profile smoke` | Hiển thị `Chưa huấn luyện` khi chưa có active model, baseline rules chạy độc lập, 5 enum mô phỏng |
| AC16 | Reward | Đạt | `backend/app/defense/reward.py` | `test_reward_isolate_everything_scores_lower_than_rules_baseline` | `uv run pytest -q` | 5 thành phần tách biệt, clip `[-10, 10]`, cô lập tất cả đạt điểm thấp hơn bảo vệ hợp lý |
| AC17 | Memory Lifecycle | Đạt | `backend/app/memory/{bank,store}.py` | `test_memory_lifecycle_dedup_conflict_expiry_revocation_and_masking` | `uv run pytest -q` | Chỉ truy xuất verified, từ chối rỗng/0/NaN, dedup ≥0.999, conflict ≥0.95, TTL, revoke, frozen |
| AC18 | Memory Cosine/Mask | Đạt | `backend/app/memory/bank.py`, `MemoryPage.tsx` | `test_l4_memory_similarity_threshold_flips_match`, `test_memory_lifecycle_*` | `uv run pytest -q` | Cosine top_k + lý do top 3 feature, dưới ngưỡng trả `Không đủ tương đồng`, tắt → 22 chiều = 0 |
| AC19 | Training Worker | Đạt | `backend/app/policy/training_worker.py`, `TrainingPage.tsx` | `test_training_job_sync_completion_and_single_job_lock` | `uv run pytest -q`, `app.cli train --profile smoke`, `app.cli eval --episodes 1000` | Spawn worker ngoài HTTP, khóa 1 job (409), đếm timesteps/episodes/updates, hủy sạch, eval 1.000 ep riêng |
| AC20 | Policy Promotion | Đạt | `backend/app/policy/promotion.py` | `test_model_promotion_validation_gate_rollback_and_audit` | `uv run pytest -q` | Chặn model `rejected_validation`, duyệt active lưu cũ `archived` để rollback, ghi audit |
| AC21 | AI Provider/Env | Đạt | `backend/app/ai/{provider,mock,openai_compat}.py`, `.env.example` | `test_canary_api_key_never_leaks_anywhere` | `uv run pytest -q tests/contracts/` | `MockAIProvider` + `OpenAICompatProvider`, `.env.example` đúng AC21, không lộ khóa |
| AC22 | AI Test Conn | Đạt (Mock/Offline) | `backend/app/api/routers/ai_router.py`, `AIPage.tsx` | `test_ai_https_only_enforced` | `uv run pytest -q` | Nút kiểm tra kết nối chỉ Admin, bắt buộc HTTPS từ `.env`, nhãn Live/Mock/Offline; chưa nối API trả phí thật |
| AC23 | AI Tasks/Schema | Đạt | `backend/app/ai/{service,redaction,provider}.py` | `test_ai_mock_transport_200_valid_strips_hallucinated_evidence_and_caches` | `uv run pytest -q` | 3 tác vụ thật, ẩn danh hóa, bọc log chống injection, validate 4 khóa JSON, loại `evidence_id` ảo |
| AC24 | AI Resilience | Đạt (MockTransport) | `backend/app/ai/{openai_compat,service}.py` | `test_ai_mock_transport_error_resilience_and_fallback`, `test_ai_quota_counts_retries_and_blocks_excess` | `uv run pytest -q tests/contracts/` | Đủ 200/401/429+Retry-After/timeout/5xx/bad JSON/quota/cache/fallback theo luật, không bịa chi phí |
| AC25 | Approvals Rules | Đạt | `backend/app/defense/{control,approval_service}.py`, `ApprovalsPage.tsx` | `test_l6_control_*`, `test_run_step_replay_*`, E2E | `uv run pytest -q`, `npx playwright test` | Tài sản trọng yếu & cô lập luôn chờ duyệt, cấm tự duyệt, TTL, kiểm tra `asset.version` stale |
| AC26 | Approvals Concurrency | Đạt | `backend/app/defense/approval_service.py` | `test_run_step_replay_trace_exports_and_concurrent_approvals` | `uv run pytest -q` | 2 thread duyệt đồng thời → đúng 1 `ok` + 1 `conflict`, audit ghi `decision_source=human` tách `simulated_approver` |
| AC27 | REST /api/v1 | Đạt | `backend/app/api/routers/*.py` | `test_api_rbac_workflow.py`, `test_promotion_training_ws_csv.py` | `uv run pytest -q` | Bao phủ đủ 14 nhóm tài nguyên `/api/v1`, OpenAPI, phân trang, lọc, sắp xếp ổn định |
| AC28 | WebSocket | Đạt | `backend/app/api/routers/ws.py`, `frontend/src/hooks/useRunStream.ts` | `test_websocket_ticket_rejection_single_use_and_after_seq_backfill`, E2E | `uv run pytest -q`, `npx playwright test` | Sequence đơn điệu, ticket 1 lần, backfill `after_seq`, dedup, fallback polling sau 3 lỗi, cleanup không trùng listener |
| AC29 | Vietnamese UI | Đạt | `frontend/src/pages/*.tsx`, `frontend/src/styles.css` | `App.test.tsx`, `cyberimmune.spec.ts` | `npm run lint`, `npx tsc --noEmit`, `npx vitest run`, `npm run build`, `npx playwright test` | Đủ 13 trang tiếng Việt ở 1366×768, loading/empty/error, `ConfirmDialog`, không nút giả/biểu đồ hard-code |
| AC30 | Event Trace | Đạt | `backend/app/api/routers/runs_events.py`, `TracePage.tsx`, `LayersPage.tsx` | `test_run_step_replay_trace_exports_and_concurrent_approvals` | `uv run pytest -q` | Hiển thị trọn chuỗi L1→L8 + 1 click mở đúng version cấu hình trong `LayersPage` có highlight & panel chỉ đọc |
| AC31 | Exports/Report | Đạt | `backend/app/api/routers/experiments_audit_exports.py`, `report.py` | `test_csv_formula_injection_sanitization_unit_and_export`, `test_run_step_replay_*`, E2E | `uv run pytest -q`, `npx playwright test` | JSON/CSV đã lọc secret, chặn CSV formula (`=+-@\t\r`), Markdown từ DB thực (`Chưa có dữ liệu` khi trống) |
| AC32 | Exp A/B/C/C-off | Đạt | `backend/app/experiments/runner.py` | Research run `abc-research-20261217T170711Z-2e32ba` | `uv run python -m app.experiments.runner --profile research --suite abc` | So sánh công bằng A, B, C và tách riêng C-off kèm ghi chú distribution shift |
| AC33 | Splits/Manifest | Đạt | `backend/app/simulation/splits.py` | `test_ground_truth_separation_and_split_manifest_zero_overlap` | `uv run pytest -q` | Chia theo họ trước biến thể, tách `test_known_variant` & `test_novel`, manifest `overlap_check.passed=true`, đóng băng trước test |
| AC34 | Metrics | Đạt | `backend/app/experiments/metrics.py` | `test_metrics_hand_computed_fixture_and_zero_denominator_na` | `uv run pytest -q` | Đủ confusion matrix, P/R/F1/FPR, TTD/TTR + censored, availability, memory hit, cost, latency p50/p95, mẫu số 0 → `N/A` |
| AC35 | Multi-seed/1000 ep | Đạt | `backend/app/experiments/runner.py`, `docs/EXPERIMENTS.md` | Research ABC run | `uv run python -m app.experiments.runner --profile research --suite abc` | 5 seed ghép cặp × 200 ep = 1.000 ep/điều kiện trên Known & 1.000 trên Novel, báo mean/std/paired diff thực đo |
| AC36 | Arch Experiment | Đạt | `backend/app/experiments/runner.py`, `docs/EXPERIMENTS.md` | Research Arch run `arch-research-20261217T171320Z-3c7fe4` | `uv run python -m app.experiments.runner --profile research --suite arch` | So sánh Small/Base/Deep cố định memory: params, train time, RAM đỉnh, p50/p95, F1, availability |
| AC37 | Forgetting Test | Đạt | `backend/app/experiments/runner.py`, `docs/EXPERIMENTS.md` | Research Forgetting run `forgetting-research-20261217T171405Z-4aeec8` | `uv run python -m app.experiments.runner --profile research --suite forgetting` | Đánh giá lại cùng validation trước/sau học thêm họ mới, lưu nguyên delta âm (`availability -0.0040`) |
| AC38 | CI & E2E & Canary | Đạt | `.github/workflows/ci.yml`, `frontend/e2e/cyberimmune.spec.ts`, `test_ai_contracts_and_canary.py` | `test_canary_api_key_never_leaks_anywhere`, Playwright E2E | `npx playwright test`, `uv run pytest -q` | CI windows-latest đầy đủ, E2E 1/1 passed, Canary test passed |
| AC39 | Documentation | Đạt | `README.md`, `THIRD_PARTY_NOTICES.md`, `docs/*.md` | Rà soát trực tiếp | Kiểm tra đầy đủ file & sơ đồ Mermaid | Đủ 8 tài liệu + Mermaid kiến trúc/ERD/sequence + từ điển 96 feature + phân tách mã tự viết/thư viện |
| AC40 | Demo & Benchmark | Đạt | `scripts/demo.ps1`, `scripts/benchmark.ps1` | `benchmark_20261217T171527Z.json` | `scripts\benchmark.ps1`, `scripts\demo.ps1` | Đã đo trực tiếp trên Dell Vostro 15 3510 i5-1135G7 (RAM 23.74 GiB): 1.000 ep trong 15.999s, `.venv` 763 MB |

## Phần nên có (AC41–AC44)

| AC | Nhóm | Trạng thái | File liên quan | Test ID | Lệnh kiểm chứng | Bằng chứng |
|---|---|---|---|---|---|---|
| AC41 | Docker/Lab Adapter | Chưa kiểm chứng (Docker) / Đạt (Adapter unit test) | `docker-compose.yml`, `backend/app/lab/{sim_service,adapter}.py` | `test_lab_adapter_fresh_stale_and_disconnected` | `uv run pytest -q tests/unit/test_lab_adapter.py` | Adapter chỉ đọc vượt unit test (fresh/stale/drift/disconnect/allowlist); máy đích không cài Docker nên chưa chạy `docker compose up` |
| AC42 | Compare Runs + SVG | Đạt | `backend/app/api/routers/runs_events.py`, `svg.py`, `ComparePage.tsx` | Build + API routes | `/api/v1/runs/compare`, `/api/v1/runs/compare.svg` | So sánh diff layer/model/metrics hai run và xuất biểu đồ SVG luận án |
| AC43 | Presentation Mode | Đạt | `frontend/src/pages/PresentationPage.tsx` | Build + UI route | `/presentation` | Có timeline trượt, chú thích 8 lớp, nút phát lại gắn nhãn `Phát lại` |
| AC44 | Native AI Adapter | Chưa đạt – chưa có tài liệu nhà cung cấp | `docs/API_AI.md` | - | - | Đã tài liệu hóa giao thức mở rộng `AIProvider`; không suy đoán giao thức từ tên khóa API |

## Bằng chứng bổ sung 18/12/2026
Các dòng trên là kết quả lịch sử. Các kiểm tra sau chỉ xác nhận phạm vi ghi trong bảng.

| AC | Phạm vi | Kết quả | File | Test ID | Lệnh | Bằng chứng |
|---|---|---|---|---|---|---|
| AC01 | Dừng tiến trình | Đạt | scripts/start.ps1, scripts/stop.ps1 | test-stop.ps1 | scripts/test.ps1 | 7/7 và cổng 18763 hết LISTEN sau stop |
| AC38 | Offline Windows | Đạt | backend/app/cli.py, backend/app/experiments/runner.py | abc smoke, cyberimmune.spec.ts | scripts/test.ps1 -E2E | exit 0, abc-smoke-20261218T142906Z-326835, Playwright 1/1 |
| AC04/28 | Che ticket trong log | Đạt | backend/app/settings.py | Playwright | scripts/test.ps1 -E2E | 2/2 dòng chứa ticket=[REDACTED] |


## 19/12/2026 · Simulation / Mô phỏng · Chẩn đoán F1

AC34 bổ sung test_missing_f1_diagnostics trong backend/tests/unit/test_env_reward_memory.py. Từ backend chạy uv run --offline pytest -q. Đã kiểm tra thiếu dự đoán dương, thiếu mẫu dương và F1 hợp lệ.

## 21/12/2026 · Simulation / Mô phỏng · Thử nghiệm phản ứng sớm

| AC | Kiểm chứng bổ sung | Kết quả |
|---|---|---|
| AC32–33 | app.experiments.recall, backend/recall-evidence/manifest.json và results.json | Đạt kiểm tra đầu vào, 200 kịch bản ghép cặp mỗi so sánh, 10/10 khối có tỷ lệ bỏ sót. Xem STATUS.md. |
| AC34 | tests/unit/test_recall.py, test_memory_comparison.py, test_memory_evidence.py, test_memory_expiry.py | 11 test đạt. H tốt hơn H_off, chưa vượt Low. Chưa kiểm chứng trên ứng dụng. |

## 21/12/2026 · Simulation / Mô phỏng · Signal, Retry, Rank

AC32–34 bổ sung đối chứng offline. Ba manifest trong backend/{signal,retry,ranked}-evidence đạt. Mỗi nhóm 200 kịch bản ghép cặp, đủ 10 khối, xem STATUS.md. Rank và Rank_off cùng tỷ lệ bỏ sót. Kiểm thử tests/unit/test_recall.py đạt 9/9. Chưa kiểm chứng giao diện.

## 21/12/2026 · Simulation / Mô phỏng · Phục hồi và ghép cặp

AC32–34 bổ sung 1.400 lượt offline, hai manifest đạt, miss_rate đủ 5/5 cặp mỗi split trong paired.json. Xem STATUS.md và backend/experiments. Kiểm thử test_summary_keeps_zero_and_missing_pairs_separate, test_idle_recovery_only_after_existing_priorities, test_rules_memory_stays_with_original_leader đạt. AC38 scripts/test.ps1 -E2E đạt local, chưa kiểm CI từ xa.

## 21/12/2026 · Simulation / Mô phỏng · PPO và Dashboard

| AC | Đối chứng bổ sung | Trạng thái |
|---|---|---|
| AC08,19 | test_strategy_and_imitation_config, app.experiments.imitate | Đạt offline. Chưa kiểm tay toàn bộ vòng đời checkpoint qua UI. |
| AC17–18,32–34 | test_selective_needs_agreement_and_respects_mask, test_memory_filter_does_not_destroy_evidence, backend/experiments/imitate | Đạt kiểm tra dữ liệu, hai lần 1.200 episode, xem STATUS.md. Không kết luận Memory tốt hơn. |
| AC25–26,38 | cyberimmune.spec.ts, scripts/test.ps1 -E2E | Đạt local, 4 E2E bao gồm chọn chiến lược và thực hiện một tick. |
