# Kết quả Triển khai & Kiểm chứng Nâng cấp P1–P3 (`P1_P3_UPGRADE_RESULTS.md`)

> **Chế độ dữ liệu:** `Simulation / Mô phỏng` (Red là bộ phát sự kiện tổng hợp theo seed; Blue chỉ thực hiện 5 hành động enum mô phỏng; **không** phải co-evolution/self-play và **không** can thiệp host thật).
> **Tiêu chuẩn nguồn gốc:** `cyberimmune-exp-v2` — đạt `11/11` kiểm toán bằng `python -m app.cli verify-artifacts --dir artifacts/experiments/p1p3-research-20270101T172217Z-d7d803 --require-v2`.
> **Kỷ luật đánh giá & cổng duyệt:** Giữ nguyên tuyệt đối `DEFAULT_PROMOTION_CRITERIA` (`min_f1 = 0.15`, `min_availability = 0.65`, `max_f1_drop_vs_baseline = 0.35`). Không tinh chỉnh bất kỳ tham số nào theo tập `test_known_variant` hay `test_novel`; đánh giá tập test khóa **một lần duy nhất** trên các model đóng băng đã huấn luyện ở `train`.

---

## 1. Tóm tắt 3 nâng cấp P1–P3 đã triển khai

1. **P1 — Tách phụ thuộc `core_api → db-01` (`cyberimmune-sim-v2`):**
   - Nâng cấp `configs/network/default.yaml` lên `domain_name: cyberimmune-sim-v2` (`core_api` trọng số `0.30` phụ thuộc `api-01 → file-01`, tách khỏi phụ thuộc trực tiếp `db-01`; `portal` trọng số `0.50` vẫn phụ thuộc `db-01`, nên `db-01` tiếp tục là tài sản trọng yếu chiếm `50%` trọng số L7).
   - Bảo toàn nguyên bản topology ghép chặt cũ tại `configs/network/legacy_coupled_v1.yaml` (`cyberimmune-sim-v1`, được hash song song trong `provenance.py`) để không bao giờ trộn lẫn số liệu giữa 2 phiên bản mô hình hệ thống.
2. **P2 — Phục hồi `RESTORE` chủ động & Hiệu chuẩn Critic/Memory cho Warm-Start Recover:**
   - Bổ sung `l5_decision.proactive_restore: true` ở `configs/layers/default.yaml` để chính sách luật mặc định chủ động đề xuất `RESTORE` cho tài sản tự do, yên tĩnh có `health < 0.85` khi không có cảnh báo khẩn.
   - Bổ sung `imitate_recover` vào `ModelInnerConfig`, `training_worker.py`, REST API (`/api/v1/training-jobs`), CLI (`cli train --imitate-recover`), `LayersPage` và `TrainingPage` (giữ mặc định `false` để các thí nghiệm khởi đầu lạnh `B/C/arch/forgetting` không bị ảnh hưởng).
   - **Khắc phục 2 nguyên nhân gốc ở `imitate_rank` (`backend/app/policy/imitation.py`):** (a) truyền đúng `reward_weights=env.reward_weights` và hiệu chuẩn nhánh Critic (`value_net`) bằng MSE trên discounted Monte-Carlo returns `G_t` của 40 episode giáo viên trên `train`, loại bỏ cú sốc GAE khi `V(s)≈0` ở các rollout đầu; (b) dùng scratch `MemoryBank` khi `use_memory=True` để hiệu chuẩn các cột đầu vào bộ nhớ `obs[74:96]` mà không làm bẩn `env.memory_bank`.
3. **P3 — Siết ngưỡng bộ nhớ L4 (`min_similarity = 0.92`) & Chặn truy xuất trên tick bình thường (`min_anomaly_for_query = 0.35`):**
   - Nâng `l4_memory.min_similarity` mặc định từ `0.72 → 0.92` và bổ sung `l4_memory.min_anomaly_for_query: 0.35` trong `configs/layers/default.yaml` + `SimulationEngine._ingest_tick_events` để chặn tình trạng chuẩn hóa L2 trên tick bình thường bị `criticality_norm` chi phối gây khớp giả và đổi đề xuất sai trên `benign_only`.

---

## 2. Thông tin tái lập & Provenance

- **Artifact ID:** `p1p3-research-20270101T172217Z-d7d803`
- **Thư mục artifact:** `artifacts/experiments/p1p3-research-20270101T172217Z-d7d803/`
- **Biểu đồ SVG thực:** `artifacts/experiments/p1p3-research-20270101T172217Z-d7d803/figures/p1_p3_evaluation.svg`
- **Manifest SHA-256:** `92c95d7ee229ef97084bfb31a36b852a53cf67d2fd274442219a2d37c719b01f` (`split_overlap_passed = true`)
- **Cấu hình thực nghiệm:** 5 seed `[101, 202, 303, 404, 505]`, `train_timesteps = 8192`, `validation = 20 ep/seed`, `test_known_variant = 50 ep/seed`, `test_novel = 50 ep/seed` (**tổng 1.800 episode đánh giá**).
- **Lệnh tái lập offline CPU:**
  ```powershell
  Set-Location backend
  $env:AI_ENABLED = "false"
  $env:AI_PROVIDER = "mock"
  uv run --offline python -m app.cli sync-default-configs
  uv run --offline python -m app.experiments.p1_p3_study --profile research
  uv run --offline python -m app.cli verify-artifacts --dir ..\artifacts\experiments\p1p3-research-20270101T172217Z-d7d803 --require-v2
  uv run --offline python -m app.cli train --profile research --seed 101 --imitate-recover
  ```

---

## 3. Kết quả thực đo trên Validation & Tập Test Khóa (5 seed, 5/5 cặp hợp lệ)

| Split | Điều kiện | F1 TB ± Std (hợp lệ) | Availability TB ± Std | Miss Rate TB ± Std | FPR TB | Chi phí TB | Memory Hit |
|---|---|---:|---:|---:|---:|---:|---:|
| `validation` (100 ep) | `rules_p1_p3` | 0.1214 ± 0.0066 (5/5) | 0.5232 ± 0.0262 | 0.5437 ± 0.0434 | 0.0000 | 34.72 | 0.0000 |
| `validation` (100 ep) | `ppo_warm_recover_p1_p3` | **0.2141 ± 0.0214** (5/5) | **0.6115 ± 0.0199** | **0.3652 ± 0.0308** | 0.0004 | 63.00 | 0.5442 |
| `validation` (100 ep) | `ppo_warm_recover_p1_p3_masked` | 0.2003 ± 0.0122 (5/5) | 0.6116 ± 0.0213 | 0.3588 ± 0.0315 | 0.0000 | 62.52 | 0.0000 |
| `test_known_variant` (250 ep) | `rules_p1_p3` | 0.1308 ± 0.0012 (5/5) | 0.5156 ± 0.0089 | 0.5131 ± 0.0213 | 0.0000 | 89.32 | 0.0000 |
| `test_known_variant` (250 ep) | `ppo_warm_recover_p1_p3` | **0.2129 ± 0.0154** (5/5) | **0.5853 ± 0.0190** | **0.3645 ± 0.0436** | 0.0004 | 156.32 | 0.5322 |
| `test_known_variant` (250 ep) | `ppo_warm_recover_p1_p3_masked` | 0.1956 ± 0.0086 (5/5) | 0.5825 ± 0.0196 | 0.3720 ± 0.0192 | 0.0001 | 149.64 | 0.0000 |
| `test_novel` (250 ep) | `rules_p1_p3` | **0.2730 ± 0.0160** (5/5) | 0.6214 ± 0.0199 | **0.3639 ± 0.0210** | 0.0000 | 140.60 | 0.0000 |
| `test_novel` (250 ep) | `ppo_warm_recover_p1_p3` | 0.2109 ± 0.0157 (5/5) | **0.6532 ± 0.0190** | 0.4583 ± 0.0238 | 0.0035 | 149.64 | 0.6480 |
| `test_novel` (250 ep) | `ppo_warm_recover_p1_p3_masked` | 0.2054 ± 0.0134 (5/5) | **0.6740 ± 0.0227** | 0.4731 ± 0.0186 | 0.0003 | 127.60 | 0.0000 |

### Chênh lệch ghép cặp chính (5/5 cặp hợp lệ, bootstrap CI 95%)
- **PPO vs Rules trên `validation`:** `ΔF1 = +0.0927 ± 0.0245` (`[+0.0740, +0.1177]`), **`ΔAvailability = +0.0883 ± 0.0272` (`[+0.0632, +0.1091]`)**, **`ΔMiss = -0.1785 ± 0.0649` (`[-0.2348, -0.1222]`)**. So với trước P1–P3 (`ppo_warm_recover_H1 = 0.5616`), khả dụng validation của PPO tăng thêm **`+0.0499`** (`0.5616 → 0.6115`), đạt đỉnh **`0.6391`** (seed 404) và **`0.6296`** (seed 101).
- **PPO vs Rules trên tập khóa `test_known_variant`:** **`ΔF1 = +0.0821 ± 0.0155` (`[+0.0685, +0.0958]`)**, **`ΔAvailability = +0.0697 ± 0.0270` (`[+0.0446, +0.0908]`)**, **`ΔMiss = -0.1486 ± 0.0274` (`[-0.1720, -0.1250]`)**.
- **Bật vs Che Bộ nhớ (`mem_on - masked`) trên tập khóa `test_known_variant`:** **`ΔF1 = +0.0173 ± 0.0192`, CI 95% `[+0.0012, +0.0343]`** (hoàn toàn dương lần đầu tiên sau khi hiệu chuẩn cột bộ nhớ + P3!), `ΔAvailability = +0.0028`, `ΔMiss = -0.0075`.
- **PPO vs Rules trên tập khóa `test_novel` (trung thực về đánh đổi):** PPO tăng khả dụng **`+0.0318` (`[+0.0235, +0.0425]`, đạt `0.6532`)**, nhưng F1 thấp hơn luật (`-0.0621`, `0.2109 vs 0.2730`) và miss cao hơn (`+0.0945`); che bộ nhớ trên `test_novel` giữ khả dụng cao hơn (`0.6740` vs `0.6532`, `ΔAvail = -0.0208`).

---

## 4. Kiểm chứng Cổng duyệt AC20 & Chẩn đoán Bộ nhớ P3

### Trạng thái Cổng AC20 (bất biến: `F1 ≥ 0.15`, `Availability ≥ 0.65`, `F1 drop ≤ 0.35`)
- **5/5 checkpoint** đạt `min_f1 >= 0.15` (`0.1909` đến `0.2538`), đạt `max_f1_drop_vs_baseline`, và đạt **nạp lại tất định 100%** (`5/5`).
- **0/5 checkpoint** đạt `min_availability >= 0.65` trên `validation` (`0.5907`–`0.6391`, gần nhất là seed 404 thiếu `0.0109`), nên cả `5/5` bị `promote_model_checkpoint` từ chối đúng thiết kế trên SQLite cô lập.
- Checkpoint huấn luyện thật vào CSDL dev (`ppo-research-s101-8e357d80` qua `cli train --profile research --seed 101 --imitate-recover`) khớp **bit-for-bit** với nghiên cứu (`F1 = 0.1909`, `Availability = 0.6296`, `status = rejected_validation`).

### So sánh Tác động Bộ nhớ 3 Tỷ lệ Trước vs Sau P3 (Validation)
| Chỉ số bộ nhớ trên Validation | Trước P3 (`pareto-research`, `sim=0.72`, 1 seed × 20 ep) | Sau P3 (`p1p3-research`, `sim=0.92, anom>=0.35`, TB 5 seed × 20 ep) | Thay đổi |
|---|---:|---:|---|
| `retrieved_rate` | 0.9387 | **0.5442** | Giảm truy xuất nhiễu mạnh |
| `action_changed_rate` | 0.3225 | **0.1966** | Giảm đổi đề xuất thừa |
| `outcome_improved_rate` | 0.1000 | **0.3700** (seed 101 đạt **0.5500**) | **Tăng 3,7×** tỷ lệ episode cải thiện |
| `outcome_degraded_rate` | 0.7000 | **0.3600** (seed 101 hạ **0.2500**) | **Giảm gần một nửa** episode suy giảm |
| `benign_only` tỷ lệ đổi đề xuất | 0.4455 (147/330) | **0.1935** (321/1.659) | **Giảm 56,6%** nhiễu trên tick bình thường |
| `false_alarm_introduced` / seed | 106.0 | **14.6** (73 / 5 seed; seed 101, 303, 404 chỉ 0–1) | **Giảm 86,2%** báo động giả mới |
| `mean_episode_reward_delta` | -0.9175 | **+1.2364** (dương trên **4/5 seed**: +4.04, +0.30, -3.04, +1.54, +3.34) | Chuyển từ âm sang dương trung bình |

**Kết luận trung thực:** Triển khai đồng bộ **P1–P3 + hiệu chuẩn Critic/Memory** đem lại bước nhảy định lượng rất lớn ở cả khả dụng validation (`+0.0883` so với rules, `+0.0499` so với H1 trước đó), chất lượng bộ nhớ (tỷ lệ cải thiện `10% → 37%`, giảm `86,2%` cảnh báo sai mới, dương `ΔF1 = +0.0173` với CI `[+0.0012, +0.0343]` trên `test_known_variant`), và giữ nguyên tính nghiêm ngặt của cổng AC20 (`0/5` vượt `0.65` trên validation, chưa tự kích hoạt checkpoint nào).
