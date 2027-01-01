# Kịch bản Demo Hội đồng trong 7 Phút (`DEMO.md`)

> **Chuẩn bị trước buổi bảo vệ (1 lệnh duy nhất, offline hoàn toàn):**
> ```powershell
> powershell -NoProfile -ExecutionPolicy Bypass -File scripts\demo.ps1
> ```
> Mặc định `scripts\demo.ps1` khởi tạo CSDL sạch (`artifacts\demo\demo.db`) và tự động nạp sẵn dữ liệu demo quyết định (`seed-demo`): 1 phiên mô phỏng `seed = 42` đã chạy 10 tick, 1 checkpoint PPO đã chấm cổng AC20 và 1 bộ thí nghiệm smoke A/B/C chuẩn `cyberimmune-exp-v2`. Dùng thêm `-Empty` nếu muốn DB hoàn toàn trống.
> Ghi lại 3 tài khoản tạm thời (`demo_admin`, `demo_analyst`, `demo_viewer`) được in trên màn hình PowerShell. Truy cập `http://127.0.0.1:8000`. Nhãn **Simulation (Mô phỏng)** hiển thị xuyên suốt trên thanh tiêu đề.

---

## Phút 0–1: Tổng quan vận hành, Sức khỏe & Phân rã trần khả dụng L7
1. Đăng nhập bằng `demo_analyst`.
2. Trên trang **Tổng quan**, chỉ rõ trạng thái Backend/CSDL, lưu trữ checkpoint/artifact, trạng thái cổng AC20 (`đạt / bị chặn`), chế độ AI (`Offline`) và các cảnh báo vận hành nếu có.
3. Mở trang **Bản đồ mạng**, chuyển qua 3 góc nhìn **L2** (VLAN logic 10/20/30/40), **L3** (subnet & kết nối cho phép) và **L7** (đồ thị phụ thuộc NetworkX).
4. Nhấn chọn tài sản trọng yếu `db-01` (★), bấm **Thử mất kết nối giả lập** để chỉ ra độ khả dụng L7 trên topology `cyberimmune-sim-v2` (sau nâng cấp P1) giảm ngay từ `100%` xuống `50%` (mất `Portal 50%`, còn `Core API 30%` và `SIEM 20%`, so với giảm xuống `20%` ở bản ghép chặt `cyberimmune-sim-v1` lưu tại `legacy_coupled_v1.yaml`), đối chiếu bảng **Phân rã trần khả dụng dịch vụ L7**, sau đó bấm **Khôi phục giả lập**.

## Phút 1–2: Model Layers – Đổi riêng Actor, giữ nguyên Critic & Preview PyTorch thật
1. Mở trang **Cấu hình layer → 2. Model Layers (PPO Actor/Critic)**.
2. Đổi nhánh Actor (`pi`) từ `[64, 64]` sang `[128, 64, 32]`, giữ nguyên Critic (`vf`) ở `[64, 64]`.
3. Bấm **Preview Model thật (PyTorch)** và chỉ ra:
   - Shape từng lớp Linear/Tanh của Actor thay đổi còn Critic giữ nguyên.
   - Tổng số tham số trainable khớp công thức độc lập `(in_features + 1) × out_features` trên thiết bị `cpu`.
   - Lưu **Draft**, bấm **Diff** so sánh với bản active và giải thích vì sao thay đổi kiến trúc bắt buộc tạo checkpoint PPO mới.

## Phút 2–3: Chạy mô phỏng seed cố định & Truy vết 1 chạm (Provenance + L7 Delta)
1. Mở trang **Mô phỏng**, chọn phiên `seed = 42` đã nạp sẵn (hoặc tạo phiên mới `seed = 42`, bấm **Start** / **+1 Tick** rồi **Pause**). Kéo thanh chọn bước trong luồng quyết định, chỉ rõ tài sản, điểm khớp và đề xuất trước duyệt.
2. Nhấn **Xem Trace →** trên một sự kiện bất thường để mở trang **Truy vết chuỗi quyết định (Event Trace)**.
3. Chỉ rõ thẻ **Nguồn gốc (Provenance) & Biến thiên dịch vụ L7 (Simulation / Mô phỏng)**: mã SHA-256 cấu hình, chiến lược/L5 mode, checkpoint ID/hash (nếu dùng PPO), memory hit + similarity + số bằng chứng, nguồn phê duyệt, và biến thiên khả dụng L7 (`Trước → Hiện tại`, `Δ`).
4. Bấm **AI giải thích quyết định Blue** (chế độ `Offline`, có `evidence_ids`) và bấm **Mở cấu hình Layer đúng phiên bản v1** để chứng minh liên kết ngược bất biến.

## Phút 3–4: Giám sát con người (Từ chối & Phê duyệt + Audit bất biến)
1. Đăng xuất `demo_analyst`, đăng nhập `demo_admin` (chứng minh nguyên tắc tách biệt người đề xuất – người duyệt).
2. Mở trang **Phê duyệt**:
   - Chọn một đề xuất ảnh hưởng tài sản trọng yếu (`db-01` hoặc cô lập), bấm **Từ chối** và xác nhận — trạng thái tài sản giữ nguyên.
   - Chọn một yêu cầu hợp lệ khác, bấm **Duyệt** và xác nhận.
3. Mở trang **Nhật ký (Audit)** để cho thấy bản ghi bất biến gồm actor, `decision_source = human`, lý do, `trace_id`, trạng thái trước/sau.

## Phút 4–5: Kho Checkpoint PPO, Cổng duyệt AC20 & Bộ nhớ miễn dịch
1. Mở trang **Huấn luyện**, chỉ rõ thanh công bố ngưỡng cổng **AC20** bất biến (`min_f1 >= 0.15`, `min_availability >= 0.65`, `max_f1_drop_vs_baseline <= 0.35`), bảng so sánh **quan sát / ngưỡng** trong `TrainingEvidence`, và cột **Người duyệt / Cổng AC20** chứng minh checkpoint chưa đạt cổng bị chặn cứng `rejected_validation` (không hạ ngưỡng để hợp thức hóa).
2. Mở trang **Bộ nhớ**, lưu kinh nghiệm đã xác minh (`anomaly_score=0.85, priv_anomaly=0.85, error_rate=0.40`), truy xuất Cosine tại mặc định mới P3 `min_similarity = 0.92` (trả khớp + 3 đặc trưng đóng góp lớn nhất), sau đó nâng `min_similarity = 0.99` (với truy vấn lệch `anomaly_score=0.70`) để chứng minh trả về **`Không đủ tương đồng`**.

## Phút 5–6: Bằng chứng thực nghiệm Pareto, Phân rã trần L7, Bộ nhớ 3 tỷ lệ & Phát lại
1. Mở trang **Thí nghiệm**:
   - Chọn thí nghiệm **`PARETO_AUDIT`** (được `scripts\demo.ps1` tự động nạp từ artifact `pareto-research-*` hợp lệ nếu có trên máy; nếu DB chưa có, chạy một lệnh `uv run --offline python -m app.cli import-artifact --dir ..\artifacts\experiments\pareto-research-20261227T161723Z-12d7e6`) để trình bày trực tiếp trên giao diện kèm 2 biểu đồ SVG thực (`Biểu đồ Pareto validation` và `Đường cong ngưỡng bộ nhớ`), đồng thời đối chiếu bảng smoke A/B/C chuẩn `cyberimmune-exp-v2` và tài liệu [`docs/VALIDATION_PARETO_AND_CEILING.md`](VALIDATION_PARETO_AND_CEILING.md) / [`docs/PPO_MEMORY_RESULTS.md`](PPO_MEMORY_RESULTS.md):
     - **Phân rã trần khả dụng (Counterfactuals):** chứng minh nút thắt kiến trúc ở cụm lõi `{api-01, db-01, file-01}` và cơ chế hồi phục `RESTORE`.
     - **Validation Pareto 5-seed & giả thuyết đơn `H1`:** báo cáo cả trung bình, độ lệch chuẩn, CI bootstrap, số cặp hợp lệ và kết luận minh bạch (`0/5` qua cổng AC20 giữ nguyên).
     - **Độ nhạy bộ nhớ 3 tỷ lệ:** tách bạch `retrieved_rate`, `action_changed_rate` và `outcome_improved_rate` theo từng phân tầng (`repeated_anomaly`, `known_variant`, `benign_only`, `novel`).
2. Mở **Trình chiếu / Phát lại (Replay)** trên phiên đã ghi, chỉ rõ nhãn **`Phát lại`** (chỉ đọc từ CSDL, không gọi lại AI hay thực thi hành động mới).

## Phút 6–7: Rollback, Xuất báo cáo kiểm chứng & Hạn chế thực nghiệm
1. Quay lại trang **Cấu hình layer**, bấm **Rollback về v1** để tạo phiên bản mới khôi phục cấu hình gốc.
2. Về trang **Tổng quan**, bấm **Xuất báo cáo Markdown** (gồm phương pháp, quy tắc cổng AC20, `schema_version`, `git_commit`, `manifest_sha256`, số cặp hợp lệ và tách bạch tỷ lệ bộ nhớ).
3. Kiểm tra nhanh bằng CLI `python -m app.cli doctor` và `python -m app.cli verify-artifacts --require-v2` (nếu hội đồng yêu cầu kiểm toán trực tiếp), sau đó tóm tắt phạm vi mô phỏng trong [`docs/LIMITATIONS.md`](LIMITATIONS.md).
