# Chẩn đoán cổng duyệt PPO thật — 27/12/2026

**Nhãn:** Simulation / Mô phỏng. Không có dữ liệu lab thật. **Run:** `gate-research-20261227T104423Z-ecf2d0` (`git_commit=c0eb6a3`). Artifact đầy đủ được lưu tại `artifacts/experiments/gate-research-20261227T104423Z-ecf2d0/`.

## Thiết kế

- 5 seed train ghép cặp: `101, 202, 303, 404, 505`.
- Mỗi model học 8.192 timestep CPU; cả 15 checkpoint được đánh giá trên cùng 20 seed validation (`200000000`–`200000019`).
- Ba chế độ: PPO lạnh không bộ nhớ, PPO lạnh có bộ nhớ, PPO có bộ nhớ với warm-start `imitate_rank`.
- Gate AC20 được giữ nguyên: F1 ≥ 0,15; availability ≥ 0,65; F1 không thấp hơn baseline rules quá 0,35.
- Mỗi checkpoint được lưu, nạp lại qua checksum và thử promote trong SQLite cô lập. Checkpoint không đạt bị API từ chối; không thay model đang dùng.

## Kết quả

Baseline trên validation: rules F1 `0,1266`, availability `0,5246`; `signal_rank` F1 `0,1884`, availability `0,5230`. Cả hai đều dưới availability gate `0,65`.

| Chế độ | Qua đủ gate | F1 đạt | Availability đạt | F1 TB | Availability TB | Miss rate TB |
|---|---:|---:|---:|---:|---:|---:|
| PPO lạnh, không memory | 0/5 | 0/5 | 0/5 | 0,0352 | 0,5450 | 0,8455 |
| PPO lạnh, có memory | 0/5 | 0/5 | 1/5 | 0,0245* | 0,5770 | 0,9494 |
| PPO warm-start `imitate_rank`, có memory | 0/5 | 5/5 | 0/5 | 0,1917 | 0,5281 | 0,3937 |

`*` Ba checkpoint không có dự đoán dương nên F1 là N/A; trung bình chỉ tính hai seed có F1 hợp lệ. Không thay N/A bằng 0.

Warm-start giúp cả 5 seed qua ngưỡng F1, nhưng tất cả đều trượt availability. Checkpoint tốt nhất về F1 là `gate-warm_imitate_rank-s202`: F1 `0,2010`, availability `0,5385`, miss rate `0,3744`; vẫn bị chặn bởi gate. Kết quả tổng `0/15` checkpoint qua đủ tiêu chí. Không có checkpoint nào được kích hoạt.

## Kết luận và việc tiếp theo

Cổng đang đo một đánh đổi có thật trong mô phỏng: warm-start cải thiện phát hiện nhưng các hành động phòng thủ làm availability thấp. Không hạ gate và không gọi checkpoint là đạt. Baseline rules cũng dưới hai ngưỡng tuyệt đối, nên ngưỡng cần được biện minh bằng giao thức validation đã định trước, không được suy ra hay sửa theo kết quả run này.

Bước nghiên cứu tiếp theo là sweep reward/chi phí gián đoạn theo validation, giữ nguyên split và gate, báo toàn bộ Pareto F1–availability cùng seed; sau đó xác nhận một cấu hình ứng viên trên validation độc lập trước khi xem test. Đây là kế hoạch, chưa phải kết quả đã kiểm chứng.

Lệnh tái lập từ `backend`:

```powershell
uv run --offline python -m app.experiments.gate_diagnostic --profile research
```


Xem sweep reward w_disrupt trên cùng validation tại [REWARD_SWEEP_RESULTS.md](REWARD_SWEEP_RESULTS.md). Ba mức 1.8/3.6/7.2 đều giữ nguyên gate và 0/15 checkpoint qua đủ tiêu chí.
