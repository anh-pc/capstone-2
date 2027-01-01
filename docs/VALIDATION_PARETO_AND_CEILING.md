# Kiểm toán Validation Pareto, Phân rã Trần Khả Dụng L7 & Bộ Nhớ 3 Tỷ Lệ (`VALIDATION_PARETO_AND_CEILING.md`)

> **Chế độ dữ liệu:** `Simulation / Mô phỏng` (toàn bộ sự kiện Red tổng hợp nội bộ theo seed; Blue chỉ thực hiện 5 hành động enum mô phỏng; **không** phải co-evolution/self-play và **không** có can thiệp lên host thật).
> **Tiêu chuẩn nguồn gốc:** `cyberimmune-exp-v2` — đã kiểm toán đạt `11/11` kiểm tra bằng `python -m app.cli verify-artifacts --dir artifacts/experiments/pareto-research-20261227T161723Z-12d7e6 --require-v2`.
> **Nguyên tắc kỷ luật tập dữ liệu:** Toàn bộ nghiên cứu trong tài liệu này chỉ chạy trên `train` + `validation` (`split_overlap_passed = true`); tuyệt đối **không** đụng tới `test_known_variant` hay `test_novel` và **giữ nguyên tuyệt đối** ngưỡng cổng duyệt AC20 (`min_f1 = 0.15`, `min_availability = 0.65`, `max_f1_drop_vs_baseline = 0.35`).

---

## 1. Thông tin tái lập & Provenance

- **Artifact ID:** `pareto-research-20261227T161723Z-12d7e6`
- **Thư mục artifact:** `artifacts/experiments/pareto-research-20261227T161723Z-12d7e6/`
- **Biểu đồ SVG sinh trực tiếp từ số liệu thực:**
  - `artifacts/experiments/pareto-research-20261227T161723Z-12d7e6/figures/pareto_validation.svg`
  - `artifacts/experiments/pareto-research-20261227T161723Z-12d7e6/figures/memory_threshold_curve.svg`
- **Bảng CSV chi tiết:** `pareto_table.csv`, `memory_sensitivity.csv`, `manifest.json`, `summary.json`
- **Manifest SHA-256:** `34a3b354d8171f2307423769cec880155345a8e6e6c6380e820fed84fd43f23e`
- **Git commit nền:** `67e9728` | **Thời điểm (UTC):** `2026-12-27T16:21:34Z`
- **Máy thực nghiệm:** Windows 10 (Python `3.11.15`, PyTorch `2.16.0`, SB3 `2.9.2`, NetworkX `3.6.1`, CPU 4 nhân vật lý / 8 luồng, RAM `24.310,8 MB`, `torch_num_threads = 2`)
- **Cấu hình thí nghiệm:** `profile = research`, `seeds = [101, 202, 303, 404, 505]`, `train_timesteps = 8192`, `validation_episodes_per_seed = 20` (tổng 100 episode validation / ứng viên)
- **Lệnh tái lập offline trên CPU & nạp vào giao diện Thí nghiệm:**
  ```powershell
  Set-Location backend
  $env:AI_ENABLED = "false"
  $env:AI_PROVIDER = "mock"
  uv run --offline python -m app.experiments.pareto_audit --profile research
  uv run --offline python -m app.cli verify-artifacts --dir ..\artifacts\experiments\pareto-research-20261227T161723Z-12d7e6 --require-v2
  uv run --offline python -m app.cli import-artifact --dir ..\artifacts\experiments\pareto-research-20261227T161723Z-12d7e6
  ```
  Sau khi nạp (hoặc tự động khi chạy `pareto_audit` mà không truyền `--no-persist`, hoặc tự động qua `scripts\demo.ps1`), mở trang **Thí nghiệm** trên UI và chọn mục `PARETO_AUDIT` để xem trực tiếp bảng counterfactual, bảng Pareto ghép cặp, phán quyết `H1`, bảng bộ nhớ 3 tỷ lệ và hai biểu đồ SVG.

---

## 2. WP2 — Phân rã Trần Khả Dụng L7 bằng 6 Counterfactual có kiểm soát

Chạy trên cùng tập `20` validation episode (block seed đầu tiên, `split = validation`) để cô lập đóng góp riêng biệt của (1) thiệt hại thuần từ Red, (2) chính sách Blue không phục hồi, (3) chủ động `RESTORE` tài sản yên tĩnh suy giảm, (4) thời lượng hạn chế `RESTRICT_TEMP`, và (5) độ ghép chặt của đồ thị phụ thuộc L7 (`portal` trọng số `0.50`, `core_api` trọng số `0.30`, `soc_telemetry` trọng số `0.20`).

| Counterfactual | F1 | Availability | Miss Rate | FPR | Portal Cap TB | CoreAPI Cap TB | Kết thúc (`crit`/`max`) | Đạt AC20 | Giải thích nhân quả |
|---|---:|---:|---:|---:|---:|---:|---|---|---|
| `cf_passive_monitor` | N/A (`no_predicted_positives`) | **0.5582** | 1.0000 | 0.0000 | 0.4134 | 0.5050 | 18 / 2 | Không | Không phản ứng (0 gián đoạn từ Blue): thiệt hại thuần từ Red lên `api-01` (45,79% unhealthy), `web-01` (40,35%), `file-01` (23,51%) đã kéo khả dụng xuống **0.5582 < 0.65**. |
| `cf_rules_default` | 0.1266 | **0.5246** | 0.5047 | 0.0000 | 0.3661 | 0.4719 | 15 / 5 | Không | Luật tĩnh `A_rules` cắt được gần một nửa bỏ sót nhưng `RESTRICT_TEMP` 3 tick trên `api-01` (12,92%) và `db-01` (9,93%) cộng với không chủ động `RESTORE` khiến khả dụng thấp hơn cả thụ động. |
| `cf_rank_default` | 0.1884 | **0.5230** | 0.3921 | 0.0000 | 0.3636 | 0.4706 | 15 / 5 | Không | `SignalPolicy(ranked=True, recover=False)` vượt rõ `min_f1 >= 0.15` nhưng vẫn kẹt khả dụng ở `0.5230`. |
| `cf_rank_recover` | 0.1810 | **0.6366** | 0.4053 | 0.0000 | 0.5267 | 0.5775 | 15 / 5 | Không | Chỉ thêm hành động phục hồi `RESTORE` trên tài sản yên tĩnh bị suy giảm đã nâng khả dụng thêm **+0.1136** (`0.5230 → 0.6366`, sát ngưỡng `0.65`, còn thiếu `0.0134`). |
| `cf_short_restriction` | 0.1881 | **0.6401** | 0.3921 | 0.0000 | 0.5294 | 0.5847 | 15 / 5 | Không | Rút ngắn thời lượng phản ứng L7 (`isolation 6→2 tick`, `restrict 3→1 tick`) kèm `Rank + Recover` nâng khả dụng lên `0.6401`, vẫn còn dưới `0.65` trên topology ghép chặt mặc định. |
| `cf_decoupled_core_api` | 0.1792 | **0.6586** | 0.4097 | 0.0000 | 0.5267 | 0.6506 | 15 / 5 | **Đạt** | Tách `core_api` (0,30) khỏi phụ thuộc trực tiếp vào `db-01` giúp khả dụng vượt cổng lên **0.6586 >= 0.65** trong khi giữ `F1 = 0.1792 >= 0.15` và giữ nguyên cổng AC20. |

> **Đính chính mô tả artifact lịch sử (`pareto-research-20261227T161723Z-12d7e6`):** Chuỗi mô tả `cf_short_restriction` trong `summary.json` của lần chạy trước ghi ngắn gọn `"restrict=1 tick thay vì 3"`, trong khi mã thực thi đặt `isolation_duration_ticks = 2` (mặc định `6`) nên đồng thời rút ngắn cả thời lượng cô lập `6→2` tick và hạn chế `3→1` tick (`max(1, dur // 2)`). Các con số thực đo (`F1 = 0.1881`, `Availability = 0.6401`) hoàn toàn không thay đổi; mô tả trong `pareto_audit.py` đã được sửa chính xác cho các lần chạy mới.

**Kết luận WP2:** Ngưỡng `min_availability = 0.65` không vượt được trên topology mặc định không phải do lỗi học đơn thuần mà là **nút thắt đồng thời giữa hành vi phục hồi (`RESTORE` đem lại `+0.1136`) và kiến trúc phụ thuộc L7 ghép chặt** (`portal` 50% + `core_api` 30% cùng phụ thuộc cụm lõi `{api-01, db-01, file-01}`).

---

## 3. Mục 10 — Validation Pareto 5-Seed & Kiểm định Giả thuyết Đơn `H1`

Đăng ký trước một trục cải tiến duy nhất (`H1`): khởi tạo actor PPO từ giáo viên có phục hồi (`SignalPolicy(ranked=True, recover=True)`) trên split `train` (`ppo_warm_recover_H1`), so sánh ghép cặp trên cùng 5 seed `[101, 202, 303, 404, 505]` × 20 validation episode với `ppo_warm_rank` và các baseline khác.

| Ứng viên | F1 TB ± Std (cặp hợp lệ) | Availability TB ± Std | Miss Rate TB ± Std | FPR TB | Chi phí TB | Repeat Rate | Đạt `min_f1` | Đạt `min_avail` | Đạt AC20 | Seed thiếu F1 & nguyên nhân |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `rules_baseline` | 0.1214 ± 0.0066 (5/5) | 0.5099 ± 0.0257 | 0.5437 ± 0.0434 | 0.0000 | 34.72 | 0.4775 | 0/5 | 0/5 | 0/5 | — |
| `ppo_cold_no_mem` | 0.0439 ± 0.0139 (5/5) | 0.5237 ± 0.0304 | 0.8215 ± 0.0677 | 0.0000 | 14.72 | 0.9987 | 0/5 | 0/5 | 0/5 | — |
| `ppo_cold_with_mem` | 0.0339 ± 0.0202 (2/5) | 0.5597 ± 0.0569 | 0.9477 ± 0.0870 | 0.0000 | 41.64 | 0.9656 | 0/5 | 1/5 | 0/5 | `101, 303, 404` (`no_predicted_positives`) |
| `ppo_warm_rank` | **0.2178 ± 0.0170** (5/5) | 0.5181 ± 0.0375 | **0.3631 ± 0.0445** | 0.0012 | 51.32 | 0.4356 | **5/5** | 0/5 | 0/5 | — |
| `ppo_warm_recover_H1` | **0.2025 ± 0.0148** (5/5) | **0.5616 ± 0.0532** | 0.3853 ± 0.0251 | 0.0005 | 58.80 | 0.4467 | **5/5** | 0/5 | 0/5 | — |

### Chênh lệch ghép cặp cho `H1` (`ppo_warm_recover_H1` trừ `ppo_warm_rank`, 5/5 cặp hợp lệ)
- **`ΔAvailability`:** **`+0.0435 ± 0.0354`**, 95% bootstrap CI **`[+0.0134, +0.0736]`** (dương trên **5/5 seed**: `+0.0244`, `+0.0884`, `+0.0026`, `+0.0834`, `+0.0186`).
- **`ΔF1`:** `-0.0153 ± 0.0259`, 95% bootstrap CI `[-0.0402, +0.0045]` (vẫn giữ `F1 >= 0.15` trên **5/5 seed**).
- **`ΔMiss Rate`:** `+0.0222 ± 0.0504`, 95% bootstrap CI `[-0.0114, +0.0728]`.
- **`ΔFPR`:** `-0.0008 ± 0.0004`, 95% bootstrap CI `[-0.0011, -0.0003]`.
- **`ΔResource Cost`:** `+7.48 ± 8.1845`, 95% bootstrap CI `[+0.76, +15.04]`.
- **Phán quyết `H1` (minh bạch):** `improved_availability_still_below_gate` — `H1` cải thiện có ý nghĩa thống kê khả dụng validation (`+0.0435`, CI 95% hoàn toàn dương) và giảm nhẹ FPR mà vẫn giữ 5/5 seed đạt `min_f1 >= 0.15`, nhưng **vẫn 0/5 seed đạt `min_availability >= 0.65`** trên topology ghép chặt mặc định. Cổng AC20 tiếp tục chặn cứng mọi checkpoint chưa đạt; không hạ ngưỡng.

---

## 4. WP3 — Độ nhạy Ngưỡng Bộ nhớ & Tách bạch 3 Tỷ lệ Độc lập

Đánh giá trên `ppo_warm_rank` (seed 101, 20 validation episode ghép cặp) so với rollout che bộ nhớ (`mask_memory = True`) trên cùng chính sách. Ba tỷ lệ được tách biệt hoàn toàn:
1. **`retrieved_rate`**: tỷ lệ tick có truy xuất khớp trong `MemoryBank`.
2. **`action_changed_rate`**: tỷ lệ tick đổi đề xuất khi bật vs che bộ nhớ trên **cùng trạng thái**.
3. **`outcome_improved_rate` / `outcome_degraded_rate`**: tỷ lệ **episode độc lập** cải thiện hoặc suy giảm kết quả tổng thể so với rollout che bộ nhớ.

| `top_k` | `min_similarity` | Retrieved | Action Changed | Outcome Improved | Outcome Degraded | Unchanged | F1 | Availability | FPR | Helpful | False Alarm | Disruption+ | ΔReward/ep |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.60 | 0.9802 | 0.1892 | 0.0500 | 0.6000 | 0.3500 | 0.1879 | 0.5406 | 0.0007 | 12 | 18 | 26 | -2.2245 |
| 1 | 0.72 | 0.9423 | 0.1784 | 0.0000 | 0.6000 | 0.4000 | 0.1815 | 0.5392 | 0.0007 | 13 | 16 | 25 | -2.9195 |
| 1 | 0.85 | 0.5964 | 0.1135 | 0.1000 | 0.5000 | 0.4000 | 0.1815 | 0.5492 | 0.0007 | 9 | 4 | 11 | -2.4420 |
| 1 | 0.92 | 0.4973 | 0.0973 | 0.1000 | 0.4000 | 0.5000 | 0.1835 | 0.5495 | 0.0003 | 6 | 2 | 6 | -2.1605 |
| 3 | 0.60 | 0.9784 | 0.3477 | 0.1000 | 0.7500 | 0.1500 | 0.1952 | 0.5357 | 0.0040 | 29 | 121 | 143 | -1.4280 |
| 3 | 0.72 | 0.9387 | 0.3225 | 0.1000 | 0.7000 | 0.2000 | 0.1955 | 0.5432 | 0.0024 | 29 | 106 | 128 | -0.9175 |
| 3 | 0.85 | 0.5946 | 0.1315 | 0.1000 | 0.5000 | 0.4000 | 0.1924 | 0.5481 | 0.0010 | 10 | 12 | 18 | -0.9900 |
| 3 | 0.92 | 0.4991 | 0.1027 | 0.1000 | 0.4000 | 0.5000 | 0.1913 | 0.5484 | 0.0003 | 6 | 3 | 6 | -1.0765 |

### Kết luận theo từng phân tầng (tại mặc định `top_k = 3, min_similarity = 0.72`)
- **`repeated_anomaly`:** `69/69` tick truy xuất (`100,0%`), `7/69` tick đổi đề xuất (`10,14%`).
- **`known_variant`:** `156/156` tick truy xuất (`100,0%`), `25/156` tick đổi đề xuất (`16,03%`).
- **`benign_only`:** `296/330` tick truy xuất (`89,70%`), **`147/330` tick đổi đề xuất (`44,55%`)** — đây là nguồn chính gây ra `106` cảnh báo sai mới (`false_alarm_introduced`) và `128` lần leo thang gián đoạn (`disruption_escalated`) khi ngưỡng tương đồng còn lỏng (`0.72`). Khi siết `min_similarity` lên `0.92`, `false_alarm_introduced` giảm **97,2%** (`106 → 3`) và `disruption_escalated` giảm **95,3%** (`128 → 6`), giảm `outcome_degraded_rate` từ `70%` xuống `40%`, nhưng `outcome_improved_rate` vẫn dừng ở `10%` và `ΔReward/ep` vẫn âm (`-1.0765`).
- **`novel`:** Không đánh giá trên tập `test_novel` trong kiểm toán validation này để giữ kỷ luật chống rò rỉ tập test (`chưa đủ bằng chứng cải thiện tổng quát`).

**Kết luận khoa học WP3:** Truy xuất cao (`93,87%`) và đổi đề xuất nhiều (`32,25%`) **không đồng nghĩa** với cải thiện kết quả episode (`10%` cải thiện vs `70%` suy giảm). Phép tách 3 tỷ lệ cung cấp bằng chứng định lượng rõ ràng để giữ chế độ bộ nhớ chỉ ở mức thử nghiệm/quan sát trong mô phỏng, chưa tuyên bố cải thiện tổng quát.

---

## 5. Đề xuất thiết kế (đã duyệt & triển khai ở đợt P1–P3 — xem [P1_P3_UPGRADE_RESULTS.md](P1_P3_UPGRADE_RESULTS.md))

Các đề xuất P1–P3 dưới đây đã được người dùng duyệt và triển khai đầy đủ ở phiên bản `cyberimmune-sim-v2` (kèm lưu bản gốc `configs/network/legacy_coupled_v1.yaml` và kiểm chứng 5-seed validation + tập test khóa trong [`docs/P1_P3_UPGRADE_RESULTS.md`](P1_P3_UPGRADE_RESULTS.md)), trong khi vẫn giữ nguyên tuyệt đối ngưỡng cổng duyệt AC20 (`min_f1 = 0.15`, `min_availability = 0.65`, `max_f1_drop_vs_baseline = 0.35`):

### P1. Tách phụ thuộc trực tiếp `core_api → db-01` trong mô hình topology L7
- **Bằng chứng:** `cf_decoupled_core_api` đạt `Availability = 0.6586` (`F1 = 0.1792`, đạt AC20), nâng sức chứa `core_api` từ `0.5775 → 0.6506` trong khi giữ nguyên cổng duyệt.
- **Lợi ích:** Phản ánh kiến trúc thực tế hơn (API đọc cache/read-replica thay vì cùng chết dây chuyền 80% trọng số với `portal` mỗi khi `db-01` bị hạn chế hoặc suy giảm) và mở vùng khả thi thực sự cho chính sách Blue.
- **Rủi ro & nguyên tắc:** Đây là thay đổi **mô hình hệ thống mô phỏng**, không phải tinh chỉnh thuật toán để vượt cổng — nếu áp dụng phải ghi phiên bản cấu hình `network` mới rõ ràng, không so sánh gộp với số liệu cũ trên topology ghép chặt.
- **Cách kiểm chứng nếu được duyệt:** Đăng ký trước giả thuyết trên `validation` (5 seed × 20 ep) với `ppo_warm_recover_H1`, xác nhận số checkpoint vượt AC20 thực tế, sau đó mở khóa đánh giá **một lần duy nhất** trên `test_known_variant` và `test_novel`.

### P2. Bật hành vi phục hồi `RESTORE` trong chính sách mặc định / warm-start recover
- **Bằng chứng:** `cf_rank_recover` tăng khả dụng `+0.1136` (`0.5230 → 0.6366`) so với `cf_rank_default`; trên PPO 5-seed, `ppo_warm_recover_H1` tăng khả dụng `+0.0435 ± 0.0354` (CI 95% `[+0.0134, +0.0736]`, dương trên `5/5` seed) và giảm FPR `-0.0008` mà vẫn giữ `5/5` seed đạt `min_f1 >= 0.15`.
- **Lợi ích:** Rút ngắn thời gian dịch vụ nằm trong trạng thái suy giảm sau khi sự cố đã dịu, cải thiện rõ khả dụng mà không đánh đổi đáng kể khả năng phát hiện.
- **Rủi ro:** Tăng chi phí hành động (`51.32 → 58.80`, `+7.48`) và nếu phục hồi quá sớm trong kịch bản kéo dài có thể tăng nhẹ `miss_rate` (`+0.0222`).
- **Cách kiểm chứng nếu được duyệt:** Đăng ký trước cấu hình `imitate_recover=True` hoặc bật chế độ `recover` có kiểm soát ở L5 trên `validation` 5-seed, so sánh ghép cặp chi phí/F1/Availability rồi khóa một lần kiểm thử cuối trên tập `test`.

### P3. Siết ngưỡng `min_similarity` mặc định (`0.72 → 0.92`) hoặc chặn đổi đề xuất trên `benign_only`
- **Bằng chứng:** Tại mặc định `top_k = 3, min_similarity = 0.72`, phân tầng `benign_only` bị đổi đề xuất tới `44,55%` (`147/330` tick), kéo theo `106` cảnh báo sai mới và `128` lần leo thang gián đoạn. Siết lên `0.92` cắt `false_alarm_introduced` `106 → 3` (-97,2%), `disruption_escalated` `128 → 6` (-95,3%) và hạ `outcome_degraded_rate` `70% → 40%`.
- **Lợi ích:** Giảm mạnh nhiễu và gián đoạn ngoài ý muốn do bộ nhớ miễn dịch gây ra trên các tick bình thường.
- **Rủi ro:** `outcome_improved_rate` vẫn dừng ở `10,0%` và `ΔReward/ep` vẫn âm (`-1.0765`), tức là siết ngưỡng chỉ giảm tác hại chứ chưa tạo bằng chứng lợi ích ròng dương; đồng thời làm giảm độ phủ truy xuất trên biến thể gần (`93,87% → 49,91%`).
- **Cách kiểm chứng nếu được duyệt:** Thử nghiệm đăng ký trước trên `validation` 5-seed (kết hợp ngưỡng `0.92` với điều kiện chỉ kích hoạt khi tín hiệu bất thường vượt ngưỡng nền), báo cáo đủ cả 3 tỷ lệ độc lập rồi chạy một lần duy nhất trên tập `test` đã khóa.
