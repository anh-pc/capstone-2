# Reward, PPO và Immune Memory · Simulation / Mô phỏng

19/12/2026 · Blue học trên sự kiện tổng hợp. Chưa thay đổi trọng số mặc định, kiến trúc hoặc điều kiện duyệt mô hình.

## Luồng dữ liệu và cấu hình

Đường dẫn mã bên dưới tính từ `backend/app`. Cấu hình gốc ở `configs/layers/default.yaml`, `configs/models/base.yaml`, `configs/profiles/*.yaml`. Xem thêm [giao thức thí nghiệm](EXPERIMENTS.md), [kết quả trước đây](PPO_MEMORY_RESULTS.md), [ma trận AC](AC_MATRIX.md).

| Phần | Luồng và giá trị mặc định | Trong thí nghiệm |
|---|---|---|
| L4 Memory | `simulation/engine.py::_ingest_tick_events` chọn tài sản có điểm bất thường cao nhất. `memory/encoder.py` mã hóa 8 đặc trưng. `memory/bank.py::query` lọc theo phiên bản, kích thước, trạng thái, bằng chứng và TTL. Cosine ≥ 0,72, tối đa 3 mẫu, ưu tiên support khi hòa. | B che 22/96 chiều và tắt ghi. C học cùng bộ nhớ. C-off dùng lại C và che 22 chiều khi suy luận. |
| PPO | `simulation/env.py::CyberImmuneEnv` chuyển quan sát cho `policy/builder.py::build_ppo_model`. Stable-Baselines3 trên CPU, actor và critic riêng 64×64, Tanh, LR 0,0003, γ 0,99, rollout 256, batch 64, 5 epoch. | Giữ nguyên. Dùng `simulation/splits.py::EpisodeManifest` để đối chiếu luồng sự kiện độc lập với seed khởi tạo PPO. |
| L6–L7 và reward | `simulation/engine.py::step` xử lý kiểm soát, duyệt, đáp ứng, khống chế và leo thang rồi gọi `defense/reward.py::compute_step_reward`. Trả reward đã chặn trong [−10,10] cho PPO. | Chỉ đổi phạt đề xuất tức thời bị bỏ qua do cooldown khi học, từ 0 lên 0,15 theo [EXPERIMENTS](EXPERIMENTS.md). Tất cả cùng chấm với mức 0. |

**Reward.** Mỗi sự cố được khống chế +2,5, mỗi lần leo thang −2, mỗi hành động phòng vệ thực thi trên tài sản lành −0,9. Mỗi tick trừ 1,8 × (1 − availability), 0,2 × tổng chi phí hành động, và 0,15 nếu chọn ô tài sản trống. MONITOR, FLAG, RESTRICT_TEMP, ISOLATE_LOGICAL, RESTORE có chi phí gốc lần lượt 0 / 0,1 / 0,4 / 1 / 0,2. Bộ nhớ chỉ ảnh hưởng qua quan sát, không được thưởng trực tiếp. Tín hiệu chi phí và gián đoạn xuất hiện thường xuyên. Phần thưởng khống chế và phạt leo thang đến theo sự kiện. Với chu kỳ leo thang 3 tick, sự cố chưa khống chế vào cuối lượt có thể chưa bị phạt. FLAG có thể tăng F1 mà chưa khống chế được sự cố.

**PPO.** Đã đối chiếu `stable_baselines3/common/buffers.py` và `ppo/ppo.py` cài cục bộ. GAE dùng sai số TD cộng γλ nhân advantage kế tiếp nếu chưa kết thúc, λ = 0,95. Return bằng advantage cộng V. SB3 chuẩn hóa advantage theo mini-batch, dùng min của hai mục tiêu với tỷ số bị chặn ở 0,8–1,2 cho nhánh clipping. Hệ số entropy 0. Không thấy lỗi triển khai các phép tính này. Worker đang có trên máy ghi reward, loss, value loss, entropy loss và KL xấp xỉ. `policy/checkpoint.py` lưu model.zip và metadata.json, kiểm tra SHA-256, schema và chữ ký khi nạp. Worker đối chiếu luật trên cùng validation. Suite ABC bổ sung hai tập known/novel và C-off.

**Immune Memory.** Engine chỉ ghi sau khống chế thành công với availability ≥ 0,5. `add_verified_experience` yêu cầu bằng chứng, gộp cùng hành động khi cosine ≥ 0,999, chỉ tăng support khi có bằng chứng mới. Hành động đối lập từ 0,95 bị cách ly. TTL mặc định 200 tick, có thu hồi. `memory/store.py` lưu DB cho luồng tương tác, có thêm hạn UTC mặc định 72 giờ. PPO dùng bank trong RAM. Khi đánh giá, đóng băng bank, không học thêm. Giới hạn ứng viên truy xuất không giới hạn tổng số bản ghi.

## Phát hiện và xử lý

| Mức | Bằng chứng, tác động | Trạng thái |
|---|---|---|
| Cao | Worker dùng seed từ cấu hình thay vì seed job. Với rollout 512, ngân sách 257, vòng chia batch cũ đứng ở 16 vì 257 % 16 ≠ 0. | Đã sửa trong `ModelInnerConfig.for_job`. Khi không còn chia được, làm tròn lên tối đa 15 bước. Ví dụ 257 thành 272 với batch 16. |
| Cao | Các suite ABC, kiến trúc và forgetting bỏ qua trọng số trong profile. Mặc định trùng nhau nên test cũ không phát hiện. | Đã truyền trọng số cho train và eval, lưu vào summary. Kiểm thử với w_fp = 1,37 ở từng tick. |
| Cao | Phản hồi duyệt trễ ghép vector cũ với ID sự kiện tại tick thực thi. Bản ghi xung đột quá hạn UTC còn chặn bằng chứng mới. | Đã giữ đúng ID đề xuất, xử lý hết hạn ở DB và bank. |
| Vừa | `expire_at` có thể sửa bank đóng băng. Vector hữu hạn lớn có thể cho norm vô hạn ở float32. | Đã chặn thao tác và tính lại bằng float64 khi tràn. |
| Cao | Một lần leo thang bị phạt bằng 2,22 lần báo giả trước chi phí. Khống chế nhiều sự cố cùng tài sản có thể cộng dồn rồi bị clip. Bỏ sót tính theo sự cố, reward tính theo lần leo thang. Episode ngắn có thể tích lũy ít điểm âm. | Chờ duyệt thử nghiệm phạt sự cố còn mở khi kết thúc, đo riêng theo lý do dừng và reward/tick. Chưa có bằng chứng agent cố tình kết thúc sớm. |
| Vừa | Phạt cooldown hiện theo kết quả đề xuất tức thời. Phản hồi đã duyệt trễ bị bỏ qua chưa có bộ đếm riêng. Entropy bonus bằng 0, có seed chỉ đề xuất một hành động. | Chờ duyệt đo hành động bị bỏ qua theo nguồn, thử hệ số entropy riêng sau khi kiểm tra reward. |
| Vừa | Bộ nhớ tăng theo số mẫu, kể cả mẫu hết hạn. Checkpoint ghi cờ use_memory nhưng thiếu ảnh chụp bank để tái tạo C độc lập. Tick trong DB và đồng hồ tích lũy của PPO khác nhau. | Chờ duyệt quy ước TTL qua phiên, giới hạn dung lượng và lưu bank có phiên bản kèm checkpoint. |

## Đối chứng có thể chạy lại

PowerShell từ gốc repo, cần uv và Python theo `backend/.python-version`. Dòng sync dùng khi clone sạch. Trên máy đã cài phụ thuộc, chạy trực tiếp các dòng offline.

```powershell
Set-Location backend
uv sync --frozen
$env:AI_ENABLED = 'false'
$env:AI_PROVIDER = 'mock'
uv run --offline --no-sync pytest -q tests/unit/test_env_reward_memory.py tests/unit/test_adaptive_protocol.py tests/unit/test_model_ppo_checkpoint.py tests/integration/test_memory_comparison.py tests/integration/test_promotion_training_ws_csv.py --tb=short tests/integration/test_reward_memory_experiment.py tests/integration/test_memory_expiry.py tests/unit/test_job_rollout.py tests/integration/test_reward_profile.py tests/unit/test_memory_evidence.py
$out = Join-Path '..\artifacts\experiments' ('reward-memory-' + [guid]::NewGuid().ToString('N'))
uv run --offline --no-sync python -m app.experiments.reward_memory --output $out --seeds 42 43 44 45 46 --steps 4096 --episodes 15 --penalty 0.15
```

Lệnh chỉ dùng mô phỏng và PPO CPU. Không cần dịch vụ, đăng nhập hay API AI. Mỗi lần dùng thư mục mới. Script tạo summary.json và manifest.json, ghi SHA-256 policy, không lưu checkpoint mới. Xem `policy/checkpoint.py` và suite forgetting nếu cần kiểm thử nạp lại. Chưa chạy test frontend, E2E hoặc benchmark trên test_known_variant và test_novel ở lượt rà soát này.

**Kết quả.** Lượt đầu `artifacts/experiments/reward-memory-a231` có 3 seed, 1.024 bước mỗi mô hình và 15 episode validation mỗi seed và điều kiện. B và C bỏ sót 100%, C đổi đề xuất 0/103 lần truy xuất thành công khi gặp bất thường lặp lại. F1 PPO có 2/3 seed hợp lệ.

Lượt chính `artifacts/experiments/reward-memory-a233` ghép 5 seed 42–46, 4 mô hình mỗi seed, đủ 4.096 bước/mô hình. 75 kịch bản validation, 7 điều kiện, tổng 525 lượt đánh giá. Tối đa 60 tick. Manifest xác nhận kiểm tra đầu vào đạt, không có lỗi. Cả hai tệp trùng từng byte với lần chạy `reward-memory-a232` trước sửa ID bằng chứng trễ. SHA-256 summary `1ee6a8b2209428373a1a52b48e90ceed9d3c342a050d5786b0db5fbfb9196cf1`.

Các số là trung bình theo seed. F1 tính theo cặp tài sản và tick, loại seed thiếu mẫu số. Bỏ sót tính theo tỷ lệ sự cố chưa khống chế. Hai mức phạt cho kết quả B và C trùng nhau ở các chỉ số trong bảng.

| Nhóm | Phạt khi học | F1 (seed hợp lệ) | Bỏ sót | FPR | Availability | Reward/episode | Reward/tick |
|---|---:|---:|---:|---:|---:|---:|---:|
| A luật | — | 0,10778 (5) | 49,70% | 0% | 48,75% | −70,6733 | −2,2776 |
| B PPO | 0 và 0,15 | 0,03066 (5) | 85,88% | 1,17% | 53,87% | −55,9547 | −2,7647 |
| C PPO + Memory | 0 và 0,15 | 0,02998 (4) | 89,91% | 1,17% | 53,64% | −57,8935 | −2,8550 |
| C-off | 0 | 0,02763 (4) | 90,08% | 1,17% | 53,48% | −58,5379 | −2,8880 |
| C-off | 0,15 | 0,02763 (4) | 90,08% | 1,17% | 53,48% | −58,5373 | −2,8880 |

- Với cả hai reward, C tìm thấy mẫu ở 809/1.518 tick. Khi che bộ nhớ trên cùng quan sát, đề xuất khác ở 98 tick với phạt 0 và 95 tick với phạt 0,15. Riêng bất thường lặp lại có 163 tick, 103 hit, 19 thay đổi cho mỗi mức phạt. Cả 19 thuộc seed 44.
- C trừ C-off có F1 ghép cặp +0,0024 trên 4/5 cặp, bỏ sót giảm 0,17 điểm phần trăm trên 5/5. C trừ B có F1 ghép cặp 0 trên 4/5, bỏ sót tăng 4,04 điểm phần trăm trên 5/5. Toàn bộ phần tăng đến từ seed 46, nơi C chỉ MONITOR và F1 không xác định. Khoảng bootstrap 95% cho chênh lệch bỏ sót là từ 0 đến 12,11 điểm phần trăm. Chưa có căn cứ kết luận Memory tốt hơn hay kém hơn nói chung.
- Phạt 0,15 không làm giảm 181 đề xuất bị bỏ qua do cooldown của B hay C trên validation. Reward theo episode của PPO có vẻ cao hơn A, nhưng mỗi nhóm PPO chỉ đi 1.518 tick so với 2.331 của A. 74/75 lượt mỗi nhóm PPO kết thúc do tài sản trọng yếu bị xâm phạm, A có 72/75. Reward/tick và tỷ lệ khống chế đều nghiêng về A. Chưa nên chọn model bằng tổng điểm.
- Với C, thành phần trung bình mỗi tick gồm khống chế +0,0896, leo thang −2,1379, báo giả −0,0516, gián đoạn −0,8346, chi phí −0,0067. Tổng trước khi chặn là −2,9411. Phạt leo thang chiếm phần lớn, cần kiểm tra thời điểm tính phạt trước khi tăng trọng số.

**Kiểm chứng.** 38 test liên quan ban đầu đạt. Sau sửa 49 đạt. Còn cảnh báo Starlette về httpx trong TestClient. Ruff đạt trên 12 file Python liên quan, mypy đạt trên 73 file app. Chạy trên bản sao mã hiện tại có các chỉnh sửa sẵn của workspace. Không kiểm thủ công UI, không dùng AI thật.

**Demo 7 phút.** Hai phút đầu xem luồng dữ liệu và công thức. Hai phút tiếp đối chiếu `manifest.json` theo seed. Hai phút xem `rows.old_C`, `rows.old_C_off` rồi `paired` trong summary. Phút cuối kiểm tra seed 44 và 46 trước khi quyết định thử phạt sự cố còn mở.
