# Quy tắc tính công đã triển khai

- Ca chuẩn: 09:00–12:00 và 13:15–18:15; 480 phút/ngày.
- Check-in làm tròn lên 5 phút; check-out làm tròn xuống 5 phút.
- Chỉ trừ phần hiện diện giao với 12:00–13:15.
- Đi muộn dùng check-in gốc sau 09:00, tối đa một lần/ngày.
- Mốc 09:30 được tính riêng cho report.
- Về sớm dùng check-out gốc trước 16:00; đúng 16:00 không vi phạm.
- Công thực tế = tổng phút đủ điều kiện / 480.
- Công chốt = `min(công thực tế, công chuẩn kỳ)`.
- 0–3 lần muộn: 300.000đ; từ lần thứ 4: 0đ.
- Phép chỉ phát sinh sau ngày ký hợp đồng: ký trước ngày 15 được tính phép tháng đó; từ ngày 15 tính từ tháng sau.
- Không ứng trước phép. Mỗi đủ 5 năm làm việc được cộng 1 ngày vào hạn mức năm.
- WFH tối đa **3 ngày/tháng** và **12 ngày/năm** theo workbook chính sách mới.
- Nghỉ phép hoặc WFH chỉ được tính công theo số dư còn lại. Còn 0,5 ngày thì chỉ 0,5 công được tính; hết số dư thì ngày nghỉ vượt mức không được tính công.
- Một ngày WFH hợp lệ và còn số dư được tính đủ **1,00 công**; nửa ngày tính **0,50 công**.
- WFH/nghỉ buổi chiều được ghép với punch buổi sáng: mốc về sớm của phần đi làm là **12:00**.
- WFH/nghỉ buổi sáng được ghép với punch buổi chiều: mốc đi muộn là **13:15** và mốc về sớm là **18:15**.
- Công ngày hỗn hợp = phút đi làm hợp lệ / chuẩn ngày + phần WFH/phép được duyệt; trạng thái và ghi chú phải thể hiện cả hai nửa ngày.
- Nhân viên có chế độ nuôi con nhỏ hợp lệ dùng chuẩn **420 phút/ngày** trong đúng khoảng hiệu lực.
- Ngày lễ được cấu hình được tính công hưởng lương; nghỉ BHXH không tính công công ty.
- Công chốt trừ phần quy đổi từ phút muộn sau 09:30 và về trước 16:00 theo workbook mới.
- Số dư được trừ theo thứ tự ngày trong kỳ. Nếu chưa có opening balance/lịch sử đã dùng, kết quả báo `Chưa đủ dữ liệu` thay vì tự coi là 0 hoặc tự cộng công.
- Nếu WFH/phép có đồng thời punch, kết quả bị chặn để HR xử lý.
- Duplicate employee/date không được tự hợp nhất hoặc cộng hai lần.
- Ca qua ngày chưa có policy, nên được đánh dấu lỗi.

## Hiển thị số công

- Engine và SQLite giữ độ chính xác đầy đủ để tổng tháng không sai do làm tròn từng bước.
- UI, Excel và PDF hiển thị số công với 2 chữ số thập phân theo `ROUND_HALF_UP`.

## Cần xác nhận/mở rộng

- Số đã sử dụng trước kỳ vẫn phải có dữ liệu lịch sử hợp lệ; hệ thống không tự đoán.
- Cách hợp nhất nhiều lần quét trong ngày.
- Policy ca qua đêm.
- Quyền hạn người mở chốt trong môi trường chỉ có tài khoản máy cục bộ.

