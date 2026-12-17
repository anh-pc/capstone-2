# AGENTS.md – CyberImmune Capstone 2

## Phạm vi & Quy tắc cốt lõi
- Đọc [CyberImmune_Master_Prompt.md](CyberImmune_Master_Prompt.md), [docs/STATUS.md](docs/STATUS.md), [docs/AC_MATRIX.md](docs/AC_MATRIX.md) và `git status`/`git diff` trước khi thay đổi.
- Red chỉ là bộ phát sự kiện tổng hợp trên trạng thái giả lập. Blue chỉ thực hiện các hành động enum mô phỏng (`MONITOR`, `FLAG`, `RESTRICT_TEMP`, `ISOLATE_LOGICAL`, `RESTORE`). Không xây công cụ khai thác, quét, lấy dữ liệu thật hoặc cho LLM chạy lệnh hệ thống.
- Luôn hiển thị nhãn **Simulation / Mô phỏng** khi chưa có đồng bộ lab thật. Không ghi "co-evolution/self-play" nếu chỉ Blue học.
- Không commit secret, mật khẩu thật hoặc file `.env`. Không gọi API AI trả phí trong CI, setup, test tự động hoặc benchmark.
- Mọi script PowerShell (`.ps1`) phải lưu UTF-8 with BOM và tương thích Windows PowerShell 5.1.
- Không bịa số liệu, không hạ tiêu chí kiểm thử. Ghi rõ phần chưa kiểm chứng.

## Lệnh tiếp tục khi đổi phiên
1. Đọc `CyberImmune_Master_Prompt.md`, `AGENTS.md`, `docs/STATUS.md`, `docs/AC_MATRIX.md` và `git diff`.
2. Đối chiếu bằng chứng với code hiện tại.
3. Tiếp tục từ AC bắt buộc đầu tiên còn thiếu hoặc test lỗi. Không khởi tạo lại dự án.
4. Chạy kiểm thử liên quan sau mỗi thay đổi, cập nhật `docs/STATUS.md`, `docs/AC_MATRIX.md`, `docs/CHANGES.md`.
5. Báo cáo đúng định dạng 6 mục trong `CyberImmune_Master_Prompt.md`.
