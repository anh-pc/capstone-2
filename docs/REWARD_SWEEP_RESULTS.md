# Sweep reward cho đánh đổi F1–availability

**Nhãn:** Simulation / Mô phỏng. **Mục tiêu:** kiểm tra xem tăng riêng `w_disrupt` có cải thiện availability mà vẫn giữ F1 hay không. Promotion gate giữ nguyên: `min_f1=0.15`, `min_availability=0.65`, `max_f1_drop_vs_baseline=0.35`.

## Thiết kế

- Cố định profile `research`, topology mặc định, `warm_imitate_rank`, 5 seed train `[101,202,303,404,505]`, 8.192 timestep mỗi seed, cùng 20 episode validation `200000000`–`200000019`.
- Chỉ thay `w_disrupt`: `1.8` (mốc hiện tại), `3.6`, `7.2`. Các reward weights còn lại giữ nguyên.
- Mỗi ứng viên được lưu checkpoint, nạp lại, chấm validation và thử promotion trong DB cô lập. Không dùng Novel/test để chọn, không đổi ngưỡng.

## Kết quả

| `w_disrupt` | F1 TB | Availability TB | Miss rate TB | Đạt min F1 | Đạt min availability | Qua đủ gate |
|---:|---:|---:|---:|---:|---:|---:|
| 1.8 | 0.1917 | 0.5281 | 0.3937 | 5/5 | 0/5 | 0/5 |
| 3.6 | 0.1841 | 0.5342 | 0.4238 | 5/5 | 0/5 | 0/5 |
| 7.2 | 0.1826 | 0.5230 | 0.4106 | 5/5 | 0/5 | 0/5 |

`w_disrupt=3.6` có availability trung bình cao nhất trong grid, tăng `0.0061` so với 1.8; F1 giảm `0.0076` và miss tăng `0.0301`. Không mức nào tiến gần đủ ngưỡng availability `0.65`; cả 15 checkpoint đều bị gate chặn. Kết quả không chứng minh 3.6 là tối ưu, chỉ là điểm tốt nhất về availability trong ba mức đã thử.

## Artifact và tái lập

- `gate-research-20261227T112018Z-f27bf4` — `w_disrupt=1.8`.
- `gate-research-20261227T112244Z-020d6d` — `w_disrupt=3.6`.
- `gate-research-20261227T112509Z-5f50d7` — `w_disrupt=7.2`.

Từ `backend`:

```powershell
uv run --offline python -m app.experiments.gate_diagnostic --profile research --w-disrupt 1.8 --warm-only
uv run --offline python -m app.experiments.gate_diagnostic --profile research --w-disrupt 3.6 --warm-only
uv run --offline python -m app.experiments.gate_diagnostic --profile research --w-disrupt 7.2 --warm-only
```

Đây là sweep hẹp trên validation, chưa phải kết luận tổng quát. Bước tiếp theo cần khảo sát thêm reward/chi phí và cơ chế khôi phục dịch vụ theo thiết kế định trước; mọi ứng viên vẫn phải qua gate nguyên trạng.
