# Blue thay đổi quyết định khi nào?

## Cập nhật 27/12/2026 · Simulation / Mô phỏng · Nghiên cứu 5 seed đầy đủ (ABC, Giá trị Bộ nhớ, Cổng duyệt PPO thật & Tài nguyên Kiến trúc)

Đo trực tiếp ngoại tuyến (`AI_ENABLED=false`, `AI_PROVIDER=mock`, chỉ Blue học) trên máy mục tiêu **Dell Vostro 15 3510** (`11th Gen Intel Core i5-1135G7 @ 2.40GHz`, 4C/8T, `24.310,8 MB` / `23,74 GiB` RAM, `torch_num_threads=2`, Windows 10/11, commit `c0eb6a3` + bộ đo mở rộng).

### 1. Thí nghiệm đa seed dài A / B / C / C-off (`abc-research-20261227T103838Z-54fef2`)

- **Cấu hình tái lập:** 5 seed `[101, 202, 303, 404, 505]`, `8.192` timesteps/mô hình, `200` episode/seed/tập → **1.000 episode Known + 1.000 episode Novel cho mỗi điều kiện** (tổng **8.000** lượt đánh giá), `split_overlap_passed=true`, lịch sự kiện ghép cặp hoàn toàn trên cả 4 điều kiện.

| Điều kiện | F1 Known (hợp lệ) | FPR Known | Miss Rate Known | Availability Known | Cost Known | Độ trễ p50/p95 (ms) | Memory Hit | F1 Novel (hợp lệ) | Miss Novel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `A_rules` | `0.1281 ± 0.0055` (`5/5`) | `0.0000` | `0.5194` | `0.4996` | `359.48` | `0.0122 / 0.0317` | `0.0000` | `0.2669` (`5/5`) | `0.3696` |
| `B_ppo_no_memory` | `0.0718 ± 0.0401` (`3/5`) | `0.0046` | `0.9337` | `0.5541` | `169.12` | `0.4605 / 0.9972` | `0.0000` | `0.0432` (`3/5`) | `0.9287` |
| `C_ppo_with_memory` | `0.0379 ± 0.0070` (`4/5`) | `0.0178` | `0.8882` | `0.5420` | `219.44` | `0.4530 / 0.9840` | `0.8843` | `0.0557` (`3/5`) | `0.9097` |
| `C_off_masked_inference` | `0.0379 ± 0.0070` (`4/5`) | `0.0178` | `0.8882` | `0.5420` | `219.44` | `0.4569 / 0.9713` | `0.0000` | `0.0557` (`3/5`) | `0.9097` |

- **Dữ liệu thiếu & seed bị loại (không thay bằng 0):**
  - `B_ppo_no_memory`: thiếu Known F1 ở seed `202, 505` (`no_predicted_positives`); thiếu Novel F1 ở seed `303, 505` (`no_predicted_positives`).
  - `C_ppo_with_memory` và `C_off`: thiếu Known F1 ở seed `101` (`no_predicted_positives`); thiếu Novel F1 ở seed `101, 303` (`no_predicted_positives`).
- **Chênh lệch ghép cặp chính (`C` trừ `B`, `A`, `C-off`):**

| Phép so sánh | Trung bình ± Std | 95% Bootstrap CI | Cặp hợp lệ | Seed bị thiếu |
|---|---:|---|---:|---|
| `C - B` F1 (Known) | `-0.0089 ± 0.0089` | N/A (<5 cặp) | `2/5` | `101, 202, 505` |
| `C - B` F1 (Novel) | `+0.0187 ± 0.0030` | N/A (<5 cặp) | `2/5` | `101, 303, 505` |
| `C - B` Miss Rate (Known) | `-0.0454 ± 0.0998` | `[-0.1389, +0.0351]` | `5/5` | — |
| `C - B` FPR (Known) | `+0.0132 ± 0.0290` | `[-0.0092, +0.0411]` | `5/5` | — |
| `C - B` Availability (Known) | `-0.0121 ± 0.0269` | `[-0.0327, +0.0137]` | `5/5` | — |
| `C - B` Cost (Known) | `+50.32 ± 377.95` | `[-257.6, +358.2]` (phân tán mạnh) | `5/5` | — |
| `C - A` Miss Rate (Known) | `+0.3688 ± 0.0595` | — | `5/5` | — |
| `C - C_off` mọi chỉ số (Known/Novel) | `0.0000 ± 0.0000` | — | `5/5` (F1 `4/5` Known, `3/5` Novel) | `101` / `101, 303` |

### 2. Giá trị thực tế của Bộ nhớ miễn dịch (kết luận trung thực)

- **Phát hiện cốt lõi ở quy mô 8.192 bước (Research):** Dù tỷ lệ khớp bộ nhớ (`memory_hit_rate`) rất cao (`88,43%` trên Known và `83,86%` trên Novel), toàn bộ 5 seed của `C_ppo_with_memory` bị **sụp đổ chính sách sang lặp 1 hành động (`repeat_rate = 1.0000`)**. Khi che 22 chiều bộ nhớ trên đúng cùng trạng thái (`same_state_memory`), C đổi **0/18.155 tick** trên Known (gồm **0/2.269** ở `repeated_anomaly`) và **0/17.227 tick** trên Novel — tức `C` và `C_off` cho kết quả **trùng khớp hoàn toàn** (`Δ = 0.0`).
- **Tỷ lệ khống chế theo họ sự kiện (1.000 ep/điều kiện):**
  - `A_rules`: `repeated_anomaly 80,10%` (`2.907/3.629`), `privilege_drift 34,99%`, `service_degradation 29,04%`, `novel_burst 63,03%`.
  - `B_ppo_no_memory`: `repeated_anomaly 12,56%`, `privilege_drift 2,82%`, `service_degradation 3,93%`, `novel_burst 6,98%`.
  - `C_ppo_with_memory` (`= C_off`): `repeated_anomaly 12,43%`, `privilege_drift 11,50%`, `service_degradation 9,52%`, `novel_burst 8,84%`. Chênh lệch giữa `C` và `B` hoàn toàn đến từ quỹ đạo tối ưu khác nhau trong lúc train (khi bank tăng dần), không phải do suy luận động từ bộ nhớ ở giai đoạn test.
- **Tác động ở giai đoạn sớm chưa sụp đổ hoàn toàn (Smoke `abc-smoke-20261227T110035Z-a335cc`, 512 bước, seed 42):** Bộ nhớ đổi **10/64 tick** trên Known (`10/47` tick có hit, `0` tick không hit), toàn bộ 10 lần chuyển `MONITOR → RESTRICT_TEMP`, nhưng **10/10 đều là `false_alarm_introduced`** (`0` lần trúng mục tiêu, `10` lần tăng gián đoạn, `0` trên tài sản L7 cốt lõi). Trên Novel, bộ nhớ đổi **4/41 tick** (`4/32` tick hit) và cả **4/4 đều là `helpful_target_hit`** (`0` báo sai).
- **Kết luận nghiên cứu:** Với cấu hình PPO khởi đầu lạnh (`ent_coef=0.0`, `imitate_rank=false`), bộ nhớ miễn dịch **chưa cải thiện chất lượng phòng thủ** và ở bước học lớn bị chính sách sụp đổ bỏ qua hoàn toàn; cần kết hợp chống sụp đổ chính sách hoặc cơ chế sử dụng bộ nhớ tường minh (như chiến lược `selective` trên dashboard).

### 3. Chẩn đoán cổng duyệt bằng 15 Checkpoint PPO thật (`gate-research-20261227T105312Z-8921ad`)

- Giữ nguyên tuyệt đối `DEFAULT_PROMOTION_CRITERIA` (`min_f1 = 0.15`, `min_availability = 0.65`, `max_f1_drop_vs_baseline = 0.35`), chạy trên tập validation chuẩn (`20` episode `episode_seed("validation", 0, 0..19)`) và lưu/nạp kiểm tra SHA-256 thật cho **15 checkpoint** (5 seed × 3 chế độ):
  - **`0/15` checkpoint thật vượt đủ 3 tiêu chí** (toàn bộ 15/15 bị `promote_model_checkpoint` chặn đúng theo AC20).
  - **Baseline đối chiếu trên cùng 20 episode validation:**
    - `baseline_rules (A_rules)`: `F1 = 0.1266` (**chưa đạt `min_f1=0.15`**), `Availability = 0.5246` (**chưa đạt `min_availability=0.65`**), `Miss = 0.5047`.
    - `signal_rank`: `F1 = 0.1884` (**đạt `min_f1`**), `Availability = 0.5230` (**chưa đạt `min_availability`**), `Miss = 0.3921`.
  - **Kết quả 3 chế độ PPO thật (5 seed `[101..505]`, 8.192 timesteps):**
    - `cold_no_memory`: `0/5` đạt `min_f1`, `0/5` đạt `min_availability` (F1 TB `0.0352`, Avail `0.5450`, Miss `0.8455`).
    - `cold_with_memory`: `0/5` đạt `min_f1` (`3/5` thiếu F1 do `no_predicted_positives` ở seed `101, 303, 404`), `1/5` đạt `min_availability` (seed `101` đạt `0.6693` nhưng vì không phòng thủ `Miss = 1.0`, `F1 = N/A` → cổng duyệt chặn chính xác).
    - `warm_imitate_rank` (`imitate_rank=true`): **`5/5` checkpoint vượt `min_f1 >= 0.15`** (`0.1955`, `0.2010`, `0.1945`, `0.1772`, `0.1905`; F1 TB **`0.1917`**, vượt `baseline_rules` `+0.0651`, giảm bỏ sót xuống **`0.3937`**) và **`5/5` đạt `max_f1_drop_vs_baseline`**, nhưng **`0/5` đạt `min_availability >= 0.65`** (Avail TB `0.5281`, khoảng `0.5137–0.5432`).
  - **Nguyên nhân gốc rễ vì sao chưa qua cổng:** Không còn do thiếu F1 khi có `imitate_rank`, mà do **ràng buộc cấu trúc L7** của topology mặc định: `portal` (trọng số `0.5`) và `core_api` (trọng số `0.3`) cùng phụ thuộc `{api-01, db-01, file-01}` (tổng `0.80` trọng số). Trên 20 episode validation, ngay cả `baseline_rules` có `portal` down `58,61%` tick (`mean_capacity = 0.3642`) và `core_api` down `47,75%` tick (`mean_capacity = 0.4728`), kéo tổng khả dụng xuống `0.5246 < 0.65`. Không hạ ngưỡng cổng duyệt; phát hiện này chỉ ra rõ giới hạn vật lý của kịch bản đánh giá hiện tại.

### 4. Đo tài nguyên trong lúc huấn luyện Small / Base / Deep (`arch-research-20261227T104813Z-027427`)

- **5 seed `[101, 202, 303, 404, 505]` × 3 preset = 15 lần huấn luyện** (`8.192` timesteps, `20` ep/seed = `100` ep/preset), gọi `gc.collect()` trước từng lần train và lấy mẫu RSS nền mỗi **20 ms**:

| Preset | Tham số | Train s (mean ± std) | Steps/s | RSS đầu TB (MB) | RSS đỉnh max (MB) | ΔRSS đỉnh mean / max (MB) | Tổng mẫu RSS | p50 / p95 (ms) | F1 (hợp lệ) | Availability | Miss Rate |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Small` `[32,32]` | `9.673` | `19.15 ± 1.14` | `429.3` | `313.93` | `332.39` | `18.05 / 89.24`* | `2.966` | `0.377 / 0.766` | `0.0466` (`4/5`) | `0.5729` | `0.8665` |
| `Base` `[64,64]` | `23.401` | `14.89 ± 1.97` | `558.3` | `333.00` | `333.61` | `0.35 / 1.07` | `2.362` | `0.277 / 0.656` | `0.0352` (`2/5`) | `0.5793` | `0.9365` |
| `Deep` `[128,64,32]` | `46.857` | `15.88 ± 0.53` | `516.4` | `334.38` | `335.30` | `0.67 / 1.58` | `2.512` | `0.347 / 0.744` | `0.0983` (`5/5`) | `0.5645` | `0.8395` |

*\*Preset chạy đầu tiên (`Small` seed 101) gánh chi phí cấp phát khởi tạo PyTorch/SB3 một lần (`ΔRSS max = 89.24 MB`); các lần chạy sau đều ổn định quanh `+0.35` đến `+1.58 MB`.*
- **Kết luận chi phí – hiệu năng:** Tăng gấp `4,84×` tham số từ Small lên Deep chỉ tốn thêm **~2,9 MB** đỉnh RSS (`332.39 → 335.30 MB`, chiếm `<1,4%` tổng RAM `24,3 GB`), độ trễ suy luận vẫn `< 0.77 ms` ở p95 và thời gian train bị chi phối chủ yếu bởi vòng lặp mô phỏng Python chứ không phải MLP. Tuy nhiên, kiến trúc lớn hơn vẫn giữ tỷ lệ bỏ sót cao (`83,95%`) nếu khởi đầu lạnh — chứng tỏ **phương pháp khởi tạo (`imitate_rank`) và thiết kế phần thưởng quan trọng hơn mở rộng mạng**.

### 5. Forgetting Research (`forgetting-research-20261227T105236Z-3e7d7e`)

- Seed `101`, `15` episode validation, `phase1=15.504s` (`8.192` bước), `phase2=13.323s` (2 vòng thích nghi `4.096` bước):
  - Mốc `0` (baseline): `84` mẫu bộ nhớ, `F1 = N/A` (`no_predicted_positives`), `Avail = 0.5465`.
  - Mốc `1` (`12.288` bước, `114` mẫu): `F1 = 0.0270`, `Avail = 0.5465` → `insufficient_data` (giữ mốc `0`).
  - Mốc `2` (`12.288` bước, `112` mẫu): `F1 = 0.0271`, `Avail = 0.5465` → `insufficient_data` (giữ mốc `0`).

### 6. Đường dẫn bằng chứng (27/12/2026)

- [ABC Research summary](../artifacts/experiments/abc-research-20261227T103838Z-54fef2/summary.json) · [report](../artifacts/experiments/abc-research-20261227T103838Z-54fef2/report.md) · [per_seed.csv](../artifacts/experiments/abc-research-20261227T103838Z-54fef2/per_seed.csv)
- [Arch Research summary](../artifacts/experiments/arch-research-20261227T104813Z-027427/summary.json) · [report](../artifacts/experiments/arch-research-20261227T104813Z-027427/report.md) · [per_seed.csv](../artifacts/experiments/arch-research-20261227T104813Z-027427/per_seed.csv)
- [Gate Diagnostic summary](../artifacts/experiments/gate-research-20261227T105312Z-8921ad/summary.json) · [report](../artifacts/experiments/gate-research-20261227T105312Z-8921ad/report.md) · [per_checkpoint.csv](../artifacts/experiments/gate-research-20261227T105312Z-8921ad/per_checkpoint.csv)
- [Forgetting Research summary](../artifacts/experiments/forgetting-research-20261227T105236Z-3e7d7e/summary.json)

---

## Sweep reward sau chẩn đoán gate

Kết quả sweep w_disrupt=1.8, 3.6, 7.2 trên cùng 5 seed warm-start validation nằm trong [REWARD_SWEEP_RESULTS.md](REWARD_SWEEP_RESULTS.md). Mức 3.6 tăng availability trung bình ít nhưng vẫn 0/5 đạt gate; đây chưa phải cấu hình tối ưu.

---

## Bản đo lịch sử · 18/12/2026

**Simulation / Mô phỏng · 18/12/2026 · PPO trên CPU**

Trên 2.269 tick thuộc họ bất thường lặp lại, che khối bộ nhớ làm đổi 72 đề xuất của C (3,17%). Cả 72 thuộc seed học 404. Hiệu ứng tập trung ở một seed. Kết quả hiện tại chưa chứng minh bộ nhớ giúp phòng thủ tốt hơn.

## 1. Cùng trạng thái, hai lần dự đoán

Tại mỗi tick của C, giữ nguyên 74 giá trị quan sát đầu và đặt 22 giá trị cuối về 0 ở bản sao. Hai lần dự đoán tất định dùng cùng policy. So sánh tài sản và hành động sau khi xử lý slot không hợp lệ, trước duyệt. Chỉ thực thi đề xuất gốc. Che cả cờ bật bộ nhớ có thể làm đổi đề xuất ngay cả khi không khớp. C-off là phép chạy lại cả episode và có thể đi qua trạng thái khác.

| Tập | Nhóm | Đổi / tổng tick | Đổi khi khớp / tick khớp |
|---|---|---|---|
| Quen | all | 782/18155 | 361/16310 |
| Quen | repeated_anomaly | 72/2269 | 72/2268 |
| Mới | all | 556/17227 | 195/15310 |
| Mới | repeated_anomaly | N/A | N/A |

Các tỷ lệ trên gộp số tick. Mỗi tick không phải một quan sát độc lập. Nhãn repeated_anomaly do bộ chấm điểm cung cấp sau dự đoán. Tập Novel có tải nền và họ novel_burst, không chứa repeated_anomaly.

## 2. Kết quả phòng thủ

A dùng luật cố định, B học PPO không có bộ nhớ, C học PPO có bộ nhớ. C-off dùng cùng model C và che bộ nhớ lúc suy luận. Kiến trúc Base, 8.192 bước học cho mỗi lần huấn luyện B và C, seed 101, 202, 303, 404 và 505. Mỗi điều kiện có 1.000 episode hoàn tất trên mỗi tập, tổng cộng 8.000 lượt đánh giá. Mỗi tập có 1.000 seed tình huống và 1.000 chuỗi khác nhau theo nội dung đã tiêu thụ ở mỗi điều kiện.

| Điều kiện | F1 quen (seed hợp lệ) | F1 mới (seed hợp lệ) | Khả dụng quen | Tỷ lệ bỏ sót quen |
|---|---|---|---|---|
| A_rules | 0.1281 (5/5) | 0.2669 (5/5) | 0.4996 | 0.5194 |
| B_ppo_no_memory | 0.0718 (3/5) | 0.0432 (3/5) | 0.5541 | 0.9337 |
| C_ppo_with_memory | 0.0929 (3/5) | 0.148 (3/5) | 0.5614 | 0.945 |
| C_off_masked_inference | 0.0998 (3/5) | 0.148 (3/5) | 0.5614 | 0.9339 |

F1 chỉ tính khi precision và recall xác định theo quy ước hiện tại. Trung bình từng điều kiện có thể dùng các seed khác nhau. Vì vậy, dùng bảng ghép cặp dưới đây để đánh giá chênh lệch. Từng cặp được ghép theo seed học trên cùng lịch tình huống.

| So sánh | Chênh lệch trung bình | Độ lệch chuẩn | Cặp hợp lệ | Seed hợp lệ |
|---|---|---|---|---|
| C_minus_B_novel_f1 | 0.0 | N/A | 1/5 | 404 |
| C_minus_B_f1 | -0.0064 | 0.0062 | 2/5 | 303, 404 |
| C_minus_B_availability | 0.0072 | 0.0263 | 5/5 | 101, 202, 303, 404, 505 |
| C_minus_A_f1 | -0.0369 | 0.0848 | 3/5 | 303, 404, 505 |
| C_minus_C_off_f1_note_distribution_shift | -0.0069 | 0.0049 | 3/5 | 303, 404, 505 |

Khi có đủ hai vế, C trừ B cho F1 quen âm. Chỉ một cặp có đủ F1 trên tập mới. Khả dụng tăng trung bình 0,72 điểm phần trăm nhưng có cả seed giảm. Tỷ lệ bỏ sót của C là 94,5%. Cần phân tích những episode Blue không phát hiện được sự cố và các mẫu số bằng 0 trên validation trước khi đổi reward. Giữ nguyên kết quả này cho đối chiếu.

## 3. Học thêm và khả năng ghi nhớ

Suite forgetting dùng seed học 101. Từ mốc gốc, thử hai vòng trên hai khối tình huống adaptation riêng. Mỗi vòng nạp checkpoint đang giữ, sao chép bộ nhớ rồi cập nhật cả hai. Kiểm tra cùng 15 seed validation và đối chiếu hash trọng số cùng bộ nhớ trước và sau đánh giá. Chỉ giữ ứng viên khi F1 và khả dụng đều xác định và không giảm. Kết quả này tách khỏi model đang hoạt động trong ứng dụng.

| Mốc | Học từ | Bước tích lũy | Bản ghi mọi trạng thái | F1 | Khả dụng | Quyết định |
|---|---|---|---|---|---|---|
| 0 | — | 8192 | 82 | N/A | 0.5465 | baseline |
| 1 | 0 | 12288 | 109 | 0.0271 | 0.5465 | insufficient_data |
| 2 | 0 | 12288 | 108 | 0.0271 | 0.5465 | insufficient_data |

Giữ mốc 0 vì thiếu F1 ban đầu. Hai ứng viên cùng học từ mốc 0. Không cộng bước hai nhánh thành một chuỗi học liên tục. Trong JSON, after là ứng viên cuối được đo, retained_round là mốc giữ lại. Đã kiểm tra SHA-256 của ba file model.zip và ba file memory.json.

## 4. Kiến trúc và tài nguyên

Một seed và 20 episode mỗi kiến trúc. Lấy mẫu RSS của tiến trình mỗi 20 ms trong khi học, đơn vị MiB. Có thể bỏ lỡ đỉnh ngắn. Các phép đo thời gian phụ thuộc tải máy, có kiểm thử giao diện chạy cùng đợt. Không xếp hạng kiến trúc từ một seed.

| Preset | Tham số | Giây học | RSS cao nhất | p50 / p95 ms | F1 | Khả dụng |
|---|---|---|---|---|---|---|
| Small | 9673 | 25.029 | 331.22 | 0.5187 / 0.9617 | N/A | 0.5801 |
| Base | 23401 | 27.08 | 333.71 | 0.5743 / 1.1648 | 0.0554 | 0.5307 |
| Deep | 46857 | 30.152 | 335.62 | 0.7815 / 1.3137 | 0.0242 | 0.5801 |

## 5. Bằng chứng và tái lập

- [ABC](../artifacts/experiments/abc-research-20261218T145637Z-bbb370/summary.json) · [từng seed](../artifacts/experiments/abc-research-20261218T145637Z-bbb370/per_seed.csv) · [manifest](../artifacts/experiments/abc-research-20261218T145637Z-bbb370/manifest.json)
- [Học tiếp](../artifacts/experiments/forgetting-research-20261218T150128Z-9181ae/summary.json) · [checkpoint](../artifacts/experiments/forgetting-research-20261218T150128Z-9181ae/checkpoints/) · [manifest](../artifacts/experiments/forgetting-research-20261218T150128Z-9181ae/manifest.json)
- [Kiến trúc](../artifacts/experiments/arch-research-20261218T150218Z-25af83/summary.json)

Các file trên nằm cục bộ trong artifacts. Dùng cây mã nguồn đang sửa tại thời điểm đo, chưa commit. Số liệu research được tạo trước lần chỉnh hiển thị số seed hợp lệ và lọc trường phụ AI cuối cùng. Trong PowerShell, từ thư mục gốc đã setup, chạy lần lượt như sau.

~~~powershell
Set-Location backend
$env:AI_ENABLED = 'false'
$env:AI_PROVIDER = 'mock'
foreach ($profile in 'smoke','research') {
    foreach ($suite in 'abc','forgetting','arch') {
        uv run --offline python -m app.experiments.runner --profile $profile --suite $suite
        if ($LASTEXITCODE) { throw "Failed $suite $profile" }
    }
}
Set-Location ..
~~~
