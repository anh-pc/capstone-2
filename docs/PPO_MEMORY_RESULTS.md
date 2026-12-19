# Blue thay đổi quyết định khi nào?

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
