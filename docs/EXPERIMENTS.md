# Thiết kế Thực nghiệm Luận án & Kết quả Thực đo (`EXPERIMENTS.md`)

<a id="episode-end-reasons"></a>

## 19/12/2026 · Simulation / Mô phỏng · Vì sao các lượt cùng seed có thể dài khác nhau?

Trong `manifest.json` của ABC và forgetting, tìm `splits.<tập>.episodes[]` theo seed. Dùng cùng tên điều kiện trong `consumed` (số tick đã xử lý), `hashes` (chuỗi đầu vào đã tiêu thụ) và `end_reasons` (lý do dừng). Ví dụ, với `round-1` trên validation, đối chiếu với `rounds[1].validation.episode_endings` trong `summary.json`.

| Giá trị | Cách đọc |
|---|---|
| `critical_compromise` | Engine báo terminated khi tài sản trọng yếu đạt ngưỡng xâm phạm. Vẫn áp dụng nếu xảy ra ngay tick cuối. |
| `max_ticks` | Engine báo truncated do đạt giới hạn tick khi chưa có sự cố kết thúc. |
| `training_budget` | PPO kết thúc đợt học thành công giữa episode train hoặc adaptation. Đây là phần đã quan sát, không tính như một episode đánh giá hoàn tất. |

Khi kiểm tra manifest mới, thiếu lý do sẽ làm kiểm tra thất bại. Các manifest lịch sử chưa có trường này. Không suy đoán lý do từ độ dài. Lý do thuộc kết quả mô phỏng và không tham gia băm đầu vào.

Từ backend chạy `uv run --offline python -m app.experiments.runner --profile smoke --suite abc --timesteps 512 --eval-episodes 3`. So sánh hai lần chạy seed 42, `abc-smoke-20261219T104156Z-e2bc28` và `abc-smoke-20261219T105838Z-55a015`. Trong lần sau, 20 seed train × 2 điều kiện có 30 lượt critical_compromise, 8 max_ticks và 2 training_budget. Mỗi tập Known và Novel có 3 seed × 4 điều kiện, cả 12 lượt đều critical_compromise. Lần chạy này kiểm tra khả năng truy vết, chưa đủ để kết luận về hiệu quả của PPO.

## 19/12/2026 · Simulation / Mô phỏng · Giới hạn truy xuất

<a id="retrieval-budget"></a>

Từ backend chạy `uv run --offline python -m app.experiments.runner --suite forgetting --profile research --timesteps 4096 --cooldown-penalty 0.15`. Lặp lại với 0. Mỗi lần có một seed huấn luyện, 15 seed validation × (3 mốc + 3 giới hạn) = 90 episode. Tái sử dụng kết quả toàn bộ của mốc giữ lại. Sau lọc trạng thái, TTL, encoder và kích thước, chọn theo support_count giảm dần rồi thứ tự thêm mới nhất. Tính cosine và top_k như cũ. Không xóa dữ liệu, không đổi checkpoint theo các lượt đối chứng, không đo RAM.

| Phạt | Mốc giữ | Giới hạn | Tick bị giới hạn | Khớp | F1 | Bỏ sót | Khả dụng |
|---|---|---|---|---|---|---|---|
| 0,15 | 2 | Toàn bộ | 0/314 | 71,34% | 0,0411 | 86,29% | 54,65% |
| 0,15 | 2 | 1 | 308/314 | 69,11% | 0,0385 | 86,29% | 54,65% |
| 0,15 | 2 | 4 và 16 (mỗi mức) | 0/314 | 71,34% | 0,0411 | 86,29% | 54,65% |

Nguồn cục bộ `artifacts/experiments/forgetting-research-20261219T091001Z-f6aa1f/summary.json`. Tối đa hai ký ức đủ điều kiện. Với mức phạt 0, mốc 0 không có ký ức đủ điều kiện, F1 0,0413 ở mọi giới hạn (forgetting-research-20261219T090938Z-d9b622). Đây là phân tích thăm dò trên validation. Chưa thể chọn dung lượng tối ưu.

> **Nhãn dữ liệu:** `Simulation` (dữ liệu sự kiện tổng hợp theo seed trong môi trường mô phỏng). Không gọi API AI trả phí trong vòng lặp huấn luyện hay benchmark. Toàn bộ số liệu dưới đây là kết quả đo thực tế trên máy đích **Dell Inc. Vostro 15 3510 (Intel Core i5-1135G7 4C/8T, RAM 23.74 GiB, Windows 11, CPU-only `TORCH_THREADS=2`)**.

---

## Giao thức hiện tại và kết quả 18/12/2026

Xem [kết quả PPO và bộ nhớ](PPO_MEMORY_RESULTS.md) cho toàn bộ số liệu mới, mẫu số hợp lệ và lệnh tái lập. Seed PPO độc lập với seed sự kiện. Mỗi tập dùng vùng seed riêng và mỗi vị trí seed học được cấp khối 100.000 giá trị. ABC và forgetting ghi manifest từ các tick thực dùng. SHA-256 dựa trên tick, tài sản, mức độ và bốn tín hiệu quan sát. ID sự kiện, nhãn, tên tập, seed và hành động không tham gia băm. Khi độ dài khác nhau, kiểm tra nội dung từng tick chung và ghi số tick mỗi điều kiện. Trùng chuỗi ngoài cặp thiết kế hoặc lệch đầu vào chung sẽ dừng báo cáo. Việc này chưa loại trừ tình huống gần giống nhau.

Điểm hỗ trợ của một bản ghi bằng cosine nhân n/(n+1), n là số lần có bằng chứng xác minh bổ sung tính cả lần đầu. Dùng để giải thích. Khi cosine bằng nhau, ưu tiên bản ghi có nhiều lần xác minh hơn. PPO vẫn nhận khối bộ nhớ 22 chiều. Tick tuổi bộ nhớ được cộng dồn trong khi học, đánh giá dùng bản đóng băng và đồng hồ riêng từng episode. Phép so sánh C với C-off tách khỏi đối chứng trên từng trạng thái.

## Lịch sử trước khi thay đổi giao thức

Các mục bên dưới lưu mô tả và kết quả cũ, gồm cách chia seed cũ và cách học thêm từng dùng test_novel. Khi tái lập, dùng hướng dẫn ở báo cáo mới phía trên.

<a id="so-sanh-cung-trang-thai"></a>

## Đối chứng PPO trên cùng trạng thái — Simulation / Mô phỏng

Trong suite ABC, tại mỗi tick của C, giữ nguyên quan sát gốc và tạo một bản sao với 22 giá trị cuối bằng 0, gồm mask và cờ bật bộ nhớ. Cùng model dự đoán tất định hai lần. So sánh cặp (tài sản, hành động) sau xử lý slot không hợp lệ, trước duyệt. Chỉ đưa đề xuất gốc vào mô phỏng. Thời gian suy luận báo cáo loại lần dự đoán phụ. C-off vẫn chạy độc lập cả episode. Đổi đề xuất có thể do cả cờ bật thay đổi, chưa thể quy riêng cho nội dung một ký ức.

Chạy từ `backend` bằng `uv run --offline python -m app.experiments.runner --profile smoke --suite abc`. Đọc `same_state_memory` trong `summary.json` và bảng trong `report.md`. Mỗi dòng theo seed, tập và nhóm. Tỷ lệ đổi là `changed/ticks`, tỷ lệ đổi khi khớp là `changed_on_hit/hits`. Mẫu số 0 cho `null` và `N/A`. Họ `repeated_anomaly` là một nhóm con của toàn tập do bộ chấm điểm xác định sau dự đoán. Nhãn này chưa chứng minh cùng sự cố đã từng được lưu.

Smoke `abc-smoke-20261218T143836Z-222b09`, seed 42, 1.024 bước học mỗi model, 5 episode mỗi điều kiện trên mỗi tập.

| Tập | Nhóm | Đổi / tổng tick | Đổi khi khớp / tick khớp |
|---|---|---|---|
| Known | Tất cả | 2/102 | 2/100 |
| Known | repeated_anomaly | 0/8 | 0/8 |
| Novel | Tất cả | 0/68 | 0/68 |
| Novel | repeated_anomaly | N/A | N/A |

Chỉ dùng smoke để kiểm tra cơ chế. Các mục nghiên cứu bên dưới là lịch sử theo giao thức cũ. Trong `abc-research-20261217T170711Z-2e32ba/per_seed.csv`, B, C và C-off mỗi điều kiện có 4/5 F1 Novel hợp lệ. Theo công thức seed học + offset tập + chỉ số episode, 5 dải 200 giá trị cách nhau 101 chỉ có 604 seed tình huống phân biệt mỗi tập. Không suy ra số chuỗi sự kiện phân biệt từ con số này. Manifest cũ chỉ chứa seed học đầu tiên và băm cả tên tập. Cần kiểm tra lại trước khi kết luận về độ độc lập. Số RAM cũ chỉ dựa trên hai thời điểm. Trong suite forgetting cũ, model được học thêm trên test_novel, cần dùng tập adaptation riêng ở lần sau.

## 1. Câu hỏi nghiên cứu (Research Questions)

- **RQ1 (Tác động của Bộ nhớ miễn dịch – A/B/C/C-off):** Trong cùng kiến trúc PPO Base `[64,64]`, ngân sách bước học, hàm reward, seed ghép cặp và bộ duyệt giả lập, việc bổ sung khối đặc trưng bộ nhớ miễn dịch cosine (`C`) thay đổi như thế nào tới F1, khả dụng dịch vụ, tỷ lệ bỏ sót và tổng quát hóa sang họ bất thường mới (`test_novel`) so với baseline luật cố định (`A`) và PPO tắt bộ nhớ (`B`)?
- **RQ2 (Tác động của Kiến trúc mạng – Small/Base/Deep):** Khi cố định bộ nhớ và dữ liệu, kích thước mạng Actor/Critic (`[32,32]` vs `[64,64]` vs `[128,64,32]`) ảnh hưởng ra sao tới số tham số, thời gian huấn luyện CPU, RAM đỉnh, độ trễ suy luận p50/p95, F1 và khả dụng dịch vụ?
- **RQ3 (Khả năng ghi nhớ / Suy giảm – Forgetting):** Khi tiếp tục huấn luyện trên họ sự kiện mới (`test_novel`), hiệu năng trên tập validation cũ thay đổi như thế nào theo từng họ kịch bản?

---

## 2. Phân chia dữ liệu chống rò rỉ (AC33)

Chia theo **họ kịch bản trước khi sinh biến thể** (`backend/app/simulation/splits.py`):
- `train` (offset seed `+100,000`): 5 họ (`normal_activity`, `load_spike`, `privilege_drift`, `service_degradation`, `repeated_anomaly`), dải tham số A.
- `validation` (offset seed `+200,000`): cùng 5 họ, dải tham số dịch nhẹ A′. Dùng để chọn checkpoint/tiêu chí promotion.
- `test_known_variant` (offset seed `+300,000`): cùng 5 họ, dải tham số dịch B (mẫu quen có biến thể mới).
- `test_novel` (offset seed `+400,000`): bổ sung họ mới hoàn toàn **`novel_burst`** không có trong train/validation.
- **Đóng băng trước test:** `model`, `MemoryBank(frozen=True)` đóng băng hoàn toàn trong đánh giá test; không ghi ngược kinh nghiệm từ test. Manifest kiểm tra trùng SHA-256 đạt `split_overlap_passed = true` (`0` trùng lặp).

---

## 3. Định nghĩa chỉ số đánh giá (AC34)

- **Đơn vị đánh giá:** cặp `(asset, tick)`. Dự đoán dương = Blue thực thi hành động phòng thủ không phải `MONITOR` (`FLAG`/`RESTRICT_TEMP`/`ISOLATE_LOGICAL`) trên tài sản đó; thực tế dương = tài sản đang có sự cố độc hại hoạt động.
- **Công thức:** `Precision = TP/(TP+FP)`, `Recall = TP/(TP+FN)`, `F1 = 2PR/(P+R)`, `FPR = FP/(FP+TN)`. Khi mẫu số bằng `0`, trả `null` và hiển thị `N/A`.
- **Mức sự cố (cửa sổ ghép `W = 10` tick):** `TTD` (tick từ `start_tick` tới hành động phát hiện đầu tiên), `TTR` (tick từ `start_tick` tới khi `health >= 0.9` và không bị cô lập). Sự cố chưa phát hiện / chưa phục hồi đến cuối episode được thống kê tách biệt ở `undetected_incidents_censored` và `unrecovered_incidents_censored`.
- **Tách thời gian:** Tick mô phỏng (`TTD`/`TTR`) tách hoàn toàn khỏi độ trễ suy luận thực tế (`inference_latency_p50_ms` / `p95_ms`).

---

## 4. Lệnh tái lập thực nghiệm (ngoại tuyến)

```powershell
Set-Location backend
# Smoke test nhanh
uv run python -m app.cli train --profile smoke --timesteps 1024
uv run python -m app.experiments.runner --profile smoke --suite abc

# Hồ sơ nghiên cứu đầy đủ (5 seed ghép cặp x 200 episode = 1.000 episode/điều kiện/tập test)
uv run python -m app.experiments.runner --profile research --suite abc
uv run python -m app.experiments.runner --profile research --suite arch
uv run python -m app.experiments.runner --profile research --suite forgetting

# Benchmark tài nguyên & 1.000 episode đánh giá độc lập
Set-Location ..
powershell -ExecutionPolicy Bypass -File scripts\benchmark.ps1
```

---

## 5. Kết quả đo thực tế (Hồ sơ `research` – Đã lưu artifact)

### 5.1 Tốc độ huấn luyện & Ngân sách bước học (`configs/profiles/research.yaml`)
- Smoke PPO (`1024` timesteps): `train_seconds = 1.635 s` (**~626.3 env-steps/s** trên CPU i5-1135G7, `TORCH_THREADS=2`).
- Ngân sách nghiên cứu chọn `train_timesteps = 8192` (~13–21 giây/model), cho phép chạy trọn vẹn 5 seed × (B + C) + 8.000 episode đánh giá trong **7 phút 20 giây**.

### 5.2 So sánh A / B / C / C-off (`abc-research-20261217T170711Z-2e32ba`)
- **Seeds ghép cặp:** `[101, 202, 303, 404, 505]` • **Số episode hoàn thành thực tế:** `1.000` episode/điều kiện trên `test_known_variant` và `1.000` episode/điều kiện trên `test_novel` (`split_overlap_passed = true`).
- **Artifact:** `artifacts/experiments/abc-research-20261217T170711Z-2e32ba/` (`manifest.json`, `per_seed.csv`, `summary.json`, `report.md`, `figures/abc_comparison.svg`).

| Điều kiện | Ep (Known / Novel) | F1 Known (mean ± std) | Precision | Recall | FPR | Availability | Miss Rate | Memory Hit | F1 Novel (mean ± std) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **A (Rules cố định)** | 1000 / 1000 | `0.1238 ± 0.0018` | `1.0000` | `0.0660` | `0.0000` | `0.5035 ± 0.0108` | `0.5257` | `0.0000` | `0.2693 ± 0.0046` |
| **B (PPO không memory)** | 1000 / 1000 | `0.0411 ± 0.0107` | `0.9956` | `0.0210` | `0.0000` | `0.5383 ± 0.0221` | `0.8340` | `0.0000` | `0.0519 ± 0.0259` |
| **C (PPO có memory)** | 1000 / 1000 | `0.0298 ± 0.0190` | `0.6214` | `0.0158` | `0.0540` | `0.5386 ± 0.0240` | `0.8829` | `0.9876` | `0.1238 ± 0.1361` |
| **C-off (C che memory khi test)**\* | 1000 / 1000 | `0.0300 ± 0.0189` | `0.6214` | `0.0159` | `0.0536` | `0.5383 ± 0.0241` | `0.8827` | `0.0000` | `0.1238 ± 0.1361` |

\* *C-off được báo cáo tách biệt vì che khối bộ nhớ khi suy luận tạo ra thay đổi phân phối đầu vào (distribution shift).*

**Chênh lệch theo cặp (Paired Differences trên 5 seed `[101, 202, 303, 404, 505]`):**
- `C - B (F1 Known)`: `[+0.0067, -0.0495, 0.0000, -0.0047, -0.0092]` → mean = **`-0.0113 ± 0.0198`**
- `C - B (Availability)`: `[-0.0119, -0.0239, 0.0000, 0.0000, +0.0371]` → mean = **`+0.0003 ± 0.0204`**
- `C - A (F1 Known)`: `[-0.0785, -0.1252, -0.0739, -0.1047, -0.0877]` → mean = **`-0.0940 ± 0.0188`**

**Nhận xét trung thực:** Ở ngân sách `8.192` timestep trên không gian hành động 40 lớp rời rạc, cả PPO B và PPO C đạt độ khả dụng dịch vụ cao hơn Rules A (`~0.538` so với `0.504`) nhưng có F1 trên `test_known_variant` thấp hơn Rules A vì chính sách RL còn thận trọng (tránh phạt gián đoạn/cảnh báo sai). C có `F1 Novel` trung bình cao hơn B (`0.1238` so với `0.0519`) nhưng phương sai lớn giữa các seed (`±0.1361`). Kết quả không khẳng định C luôn thắng và cho thấy cần ngân sách học lớn hơn hoặc reward shaping tiếp theo ở hướng nghiên cứu mở rộng.

### 5.3 So sánh kiến trúc Small / Base / Deep (`arch-research-20261217T171320Z-3c7fe4`)
Cùng dữ liệu (`seed=101`, `train_timesteps=8192`, `20` episode test, cố định bộ nhớ = Bật):

| Preset | Actor / Critic | Tham số trainable | Thời gian train (s) | RAM đỉnh (MB) | Latency p50 / p95 (ms) | F1 | Availability |
|---|---|---:|---:|---:|---:|---:|---:|
| **Small** | `[32, 32]` / `[32, 32]` | `9,673` | `14.245` | `330.68` | `0.2997 / 0.4426` | `0.0535` | `0.5793` |
| **Base** | `[64, 64]` / `[64, 64]` | `23,401` | `12.628` | `333.21` | `0.2891 / 0.4144` | `0.0554` | `0.5382` |
| **Deep** | `[128, 64, 32]` / `[128, 64, 32]` | `46,857` | `13.671` | `334.77` | `0.3221 / 0.3799` | `N/A` | `0.5801` |

*(Ghi chú: `Deep` ở 8.192 bước chọn hành động bảo toàn khả dụng `0.5801` với `TP+FP=0` nên F1 hiển thị `N/A` đúng quy ước mẫu số 0.)*

### 5.4 Kiểm tra khả năng ghi nhớ / Forgetting (`forgetting-research-20261217T171405Z-4aeec8`)
- Đánh giá trên cùng `15` episode tập `validation` trước và sau khi học tiếp `4.096` bước trên họ mới `test_novel`:
  - `F1`: `0.0398 → 0.0398` (`delta = 0.0000`)
  - `Availability`: `0.5020 → 0.4980` (`delta = -0.0040`, lưu nguyên kết quả âm)
  - Tỷ lệ ngăn chặn theo từng họ (`privilege_drift: 0.2424`, `repeated_anomaly: 0.3333`, `service_degradation: 0.1042`): `delta = 0.0000`.

### 5.5 Benchmark tài nguyên trên Dell Vostro 15 3510 (`benchmark_20261217T171527Z.json`)
- **Máy đo:** `Dell Inc. Vostro 15 3510`, `11th Gen Intel(R) Core(TM) i5-1135G7 @ 2.40GHz (4C/8T)`, RAM `23.74 GiB`.
- **Smoke train (`1024` timesteps, toàn tiến trình CLI):** `7.811 s` (riêng `model.learn`: `1.635 s` ≈ `626.3 steps/s`).
- **Đánh giá độc lập 1.000 episodes:** `15.999 s` (`62.5 episodes/s`).
- **Dung lượng đĩa:** `backend/.venv = 763.13 MB`, `artifacts/ = 2.48 MB`, RAM đỉnh tiến trình PPO `~337 MB`.
