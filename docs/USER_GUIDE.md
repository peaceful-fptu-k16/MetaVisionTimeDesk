# Hướng dẫn sử dụng

1. Mở **MetaVision TimeDesk**.
2. Vào **Nhập Excel**, chọn tháng và năm của kỳ công. Sau đó chọn file `.xlsx`; ứng dụng không cho nhập file trước khi kỳ được chọn.
3. Bấm **Kiểm tra dữ liệu & Tính công**. File nguồn chỉ được đọc, không bị sửa.
4. Xem **Kiểm tra & Đối soát**. Các lỗi thiếu giờ, trùng record hoặc xung đột điều chỉnh phải được xử lý trước khi chốt chính thức.
5. Vào **Xuất báo cáo**, chọn Excel, PDF hoặc cả hai. Excel được tạo trực tiếp, không cần file mẫu.
6. Bấm **Xuất báo cáo** và chọn thư mục đích. Nếu tên file đã tồn tại, ứng dụng dừng để tránh ghi đè.

## Master data và đơn nhân sự

1. Vào **Nhân viên → Nhập master data** và chọn workbook có sheet `Master data nhan su`.
2. Hồ sơ được nối bằng mã chấm công; dữ liệu chấm công đầu vào không bị thay đổi.
3. Chọn nhân viên để xem công tháng, quyền lợi, tổng hợp năm và audit.
4. Bấm **Tạo đơn**; đơn hợp lệ được chấp thuận và áp dụng ngay, không có bước duyệt/từ chối riêng.
5. Dữ liệu y tế nhạy cảm chỉ hiển thị nhãn hạn chế trong danh sách thông thường.

## Định dạng đầu ra

- **Excel · 2 sheet:** `Chi tiết vào ra` chứa dữ liệu từng ngày; `Tổng hợp` chứa KPI kỳ công, phép/WFH, khấu trừ và lũy kế 12 tháng.
- **PDF · Báo cáo in:** tổng quan công, thưởng, số dư và bảng chi tiết từng ngày; không cần template.
- Có thể chọn đồng thời cả hai. Mỗi file được lưu hash và lịch sử xuất trong SQLite.
- Kỳ công trong file phải trùng tháng/năm HR đã chọn; nếu lệch, ứng dụng dừng và hiển thị thông báo lỗi.
- Thời điểm trên giao diện, audit và báo cáo sử dụng múi giờ Việt Nam UTC+7.

## Input mặc định

| Cột | Dữ liệu |
|---|---|
| A | Mã nhân viên |
| B | Tên nhân viên |
| C | Ngày |
| D | Thứ |
| E | Giờ vào |
| F | Giờ ra |

Giờ nhận định dạng Excel native, `HH:mm` hoặc `HH:mm:ss`. Ngày nhận Excel date, `DD/MM/YYYY` hoặc `YYYY-MM-DD`.

## An toàn dữ liệu

- Không làm việc trực tiếp trên file nguồn.
- Không ghi đè output đã tồn tại.
- Dữ liệu SQLite nằm cục bộ.
- Nên backup database trước khi mở/chốt lại một kỳ.

## Phép và WFH

- Phép phát sinh theo hợp đồng, không ứng trước; mỗi đủ 5 năm được cộng một ngày hạn mức.
- WFH tối đa 3 ngày/tháng và 12 ngày/năm theo workbook chính sách mới.
- HR có thể chỉnh trực tiếp số dư phép/WFH theo nhân viên và năm; thao tác được lưu audit.
- App đọc số đã sử dụng từ các sheet `Phep` và `Sum.WFH` khi workbook có lịch sử hợp lệ.
- Nghỉ vượt số dư không được tính công. Nếu thiếu lịch sử, app báo `Chưa đủ dữ liệu` và không tự đoán.

