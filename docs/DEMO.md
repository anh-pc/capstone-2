# Kịch bản Demo Hội đồng trong 7 Phút (`DEMO.md`)

> **Chuẩn bị trước buổi bảo vệ (1 lệnh duy nhất):**
> ```powershell
> powershell -ExecutionPolicy Bypass -File scripts\demo.ps1
> ```
> Ghi lại 3 tài khoản tạm thời (`demo_admin`, `demo_analyst`, `demo_viewer`) được in trên màn hình PowerShell. Truy cập `http://127.0.0.1:8000`. Nhãn **Simulation (Mô phỏng)** hiển thị xuyên suốt trên thanh tiêu đề.

---

## Phút 0–1: Bản đồ mạng (L2/L3/L7) & Kiến trúc 8 lớp
1. Đăng nhập bằng `demo_analyst`.
2. Mở trang **Bản đồ mạng**, chuyển lần lượt 3 góc nhìn **L2** (VLAN logic 10/20/30/40), **L3** (subnet & kết nối cho phép) và **L7** (đồ thị phụ thuộc dịch vụ NetworkX).
3. Nhấn chọn tài sản trọng yếu `db-01` (có dấu ★), bấm **Thử mất kết nối giả lập** để chỉ ra độ khả dụng dịch vụ L7 giảm ngay lập tức từ `100%` xuống `20%` (mất Portal & Core API, còn SIEM), sau đó bấm **Khôi phục giả lập**.
4. Mở trang **Cấu hình layer → System Layers (L1–L8)** để giới thiệu 8 lớp xử lý, trạng thái runtime và lưu ý L6/L8 không thể tắt.

## Phút 1–2: Model Layers – Đổi riêng Actor, giữ nguyên Critic & Preview thật
1. Chuyển sang tab **2. Model Layers (PPO Actor/Critic)**.
2. Đổi nhánh Actor (`pi`) từ `[64, 64]` sang `[128, 64, 32]` (bấm `+ Thêm lớp ẩn` và chỉnh số nơ-ron), giữ nguyên Critic (`vf`) ở `[64, 64]`.
3. Bấm **Preview Model thật (PyTorch)**.
4. Chỉ cho hội đồng thấy:
   - Shape từng lớp Linear/Tanh của Actor thay đổi còn Critic giữ nguyên.
   - Tổng số tham số trainable khớp chính xác công thức độc lập `(in_features + 1) × out_features` và khớp `model.parameters()` trên thiết bị `cpu`.
   - Lưu **Draft**, bấm **Diff** so sánh với phiên bản active và giải thích vì sao thay đổi kiến trúc bắt buộc phải huấn luyện checkpoint mới (kiểm tra checksum + signature).

## Phút 2–3: Chạy mô phỏng seed cố định & Truy vết quyết định

Kéo thanh chọn bước trong luồng quyết định, chỉ rõ tài sản, điểm khớp và đề xuất trước duyệt. Chọn Theo dõi mới nhất để trở lại tick hiện tại. Khi phát lại, chọn một bước cũ và mở Xem bằng chứng.
1. Mở trang **Mô phỏng**, tạo phiên mới với `seed = 42`, bấm **Start** (hoặc **+1 Tick** vài lần) rồi **Pause**.
2. Nhấn **Xem Trace →** trên một sự kiện bất thường để mở chuỗi đầy đủ L1 → L8 (`trace_id`, đặc trưng L3, truy xuất L4, đề xuất Blue L5, cổng L6, tác động L7/L8).
3. Bấm **AI giải thích quyết định Blue** để minh họa giải thích kèm bằng chứng `evidence_ids` (hiển thị rõ nhãn `Offline` / `Giải thích theo luật (offline)` hoặc `Mock`/`Live` theo cấu hình `.env`).
4. Bấm nút **Mở cấu hình Layer đúng phiên bản v1** để chứng minh liên kết ngược một chạm tới cấu hình bất biến của sự kiện.

## Phút 3–4: Giám sát con người (Từ chối & Phê duyệt + Audit)
1. Đăng xuất `demo_analyst`, đăng nhập `demo_admin` (chứng minh người đề xuất không tự duyệt).
2. Mở trang **Phê duyệt**:
   - Chọn một đề xuất ảnh hưởng tài sản trọng yếu (`db-01` hoặc hành động cô lập), bấm **Từ chối** và xác nhận — trạng thái tài sản giữ nguyên.
   - Chọn một yêu cầu hợp lệ khác, bấm **Duyệt** và xác nhận.
3. Mở trang **Nhật ký (Audit)** để cho thấy bản ghi bất biến gồm actor, nguồn quyết định (`human`), lý do, `trace_id`, trước/sau.

## Phút 4–5: Bộ nhớ miễn dịch & Chứng minh ngưỡng tương đồng
1. Mở trang **Bộ nhớ**, bấm **Lưu kinh nghiệm đã xác minh** với vector bất thường mẫu (`anomaly_score=0.85, priv_anomaly=0.85, error_rate=0.40`).
2. Giữ `min_similarity = 0.72` và bấm **Truy xuất Cosine** → hệ thống trả khớp kèm điểm cosine và 3 đặc trưng đóng góp lớn nhất.
3. Nâng `min_similarity = 0.99` (với vector truy vấn hơi lệch `anomaly_score=0.70`) và bấm **Truy xuất Cosine** → hệ thống trả đúng thông điệp **`Không đủ tương đồng`** và thay đổi đúng feature block 22 chiều.

## Phút 5–6: Kết quả thực nghiệm A/B/C, Small/Base/Deep & Phát lại
1. Trang **Thí nghiệm** đọc lịch sử của DB đang mở. Demo tạo DB riêng. Nếu DB này trống, chạy smoke ABC và Học tiếp trước buổi trình bày. Với kết quả research, mở [báo cáo đã lưu](PPO_MEMORY_RESULTS.md) hoặc dùng server với DB đã chạy CLI. Chọn seed 404 và nhóm lặp lại trong ABC research, cho xem 72/455 tick đổi đề xuất, sau đó chọn seed 101 để đối chiếu. Mở thí nghiệm học tiếp, giải thích vì sao giữ mốc 0 khi thiếu F1.
2. Mở trang **Trình chiếu** (hoặc nút **Phát lại (Replay)** trên trang Mô phỏng) để phát lại phiên đã ghi có gắn nhãn rõ **`Phát lại`** (chỉ đọc từ CSDL, không gọi lại AI hay thực thi lại hành động).

### Tùy chọn minh họa trợ lý nghiên cứu

Trong Trợ lý AI, chọn So sánh ABC khi DB đang dùng đã có thí nghiệm. Chỉ ra số cặp hợp lệ trong phần bằng chứng, sau đó mở Kho bộ nhớ và tải TXT. Phân biệt nhận xét Offline theo luật với câu trả lời Live. Không cần kết nối trả phí khi trình diễn.

## Phút 6–7: Rollback, Xuất báo cáo & Hạn chế thực nghiệm
1. Quay lại trang **Cấu hình layer**, bấm **Rollback về v1** để tạo phiên bản mới khôi phục cấu hình gốc.
2. Về trang **Tổng quan**, bấm **Xuất báo cáo Markdown** (chứa dữ liệu thực, seed, SHA-256, checkpoint).
3. Trình bày ngắn gọn hạn chế mô phỏng (trong `docs/LIMITATIONS.md`) và phân tách phần nhóm tự phát triển so với thư viện mã nguồn mở.
