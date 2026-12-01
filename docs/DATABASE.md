# Cơ sở dữ liệu TimeDesk

TimeDesk dùng SQLite cục bộ tại `%LOCALAPPDATA%\MetaVision\TimeDesk\timedesk.db`.
Excel nguồn không bao giờ bị sửa. Schema tách dữ liệu thành bốn lớp để việc tính lại
không cộng dồn sai và mọi giá trị xuất Excel đều truy nguyên được.

## Luồng dữ liệu

```text
source_files → import_batches → attendance_raw
                              ↓
company_calendar_events + adjustments + benefit_ledger
                              ↓
calculation_runs → day_results → monthly_summaries → exports
                         ↘ issues             ↘ period snapshots
```

## Nhóm bảng

| Nhóm | Bảng | Mục đích |
|---|---|---|
| Danh mục | `employees` | Mã nhân viên dạng text, tên, chức vụ, bộ phận, ngày vào công ty |
| Danh mục | `master_data_imports` | Hash và lịch sử các lần nạp master data độc lập |
| Danh mục | `employee_entitlements` | Chế độ cá nhân có ngày bắt đầu/kết thúc, ví dụ chuẩn 7 giờ |
| Quy trình | `hr_requests` | Đơn nghỉ, WFH, BHXH, hiếu hỷ, thai sản và trạng thái phê duyệt |
| Quy trình | `request_attachments` | Bằng chứng cục bộ gắn với đơn |
| Chính sách | `policy_versions` | Phiên bản chính sách có ngày hiệu lực |
| Kỳ công | `periods` | Tháng/năm, công chuẩn, trạng thái, phiên bản và snapshot khi chốt |
| Nguồn | `source_files` | Đường dẫn, SHA-256, kích thước; chống nhập trùng cùng file |
| Nguồn | `import_batches` | Sheet/mapping, phạm vi ngày và thống kê một lần nhập |
| Nguồn | `attendance_raw` | Bản ghi A–F cùng dòng nguồn; không bị điều chỉnh trực tiếp |
| Lịch | `company_calendar_events` | Ngày lễ, đổi ngày, làm bù; phạm vi bắt buộc toàn công ty |
| Lịch | `adjustments` | WFH/phép/nghỉ cá nhân, cả hoặc nửa ngày, revision và soft-delete |
| Quyền lợi | `benefit_opening_balances` | Số mở đầu năm hoặc số dùng đến thời điểm khởi tạo |
| Quyền lợi | `benefit_ledger` | Phát sinh cộng, dùng, sửa tay và hoàn tác phép/WFH |
| Lịch sử | `attendance_monthly_history` | Số phút/số lần chuyên cần các tháng được nhập khi khởi tạo năm |
| Tính toán | `calculation_runs` | Một lần chạy engine gắn với batch, rule và công chuẩn |
| Tính toán | `day_results` | Kết quả từng ngày: block time, phút công, công, muộn/sớm, phép/WFH |
| Tính toán | `monthly_summaries` | Công thực tế/chốt, thưởng, số dư và lũy kế tháng |
| Đối soát | `issues` | Lỗi theo kỳ/người/ngày và trạng thái xử lý |
| Đầu ra | `exports` | Lịch sử Excel/PDF, định dạng, hash output và manifest nội dung; cột hash template được giữ để tương thích dữ liệu cũ |
| Kiểm soát | `audit_events` | Giá trị trước/sau, lý do, người thao tác và thời điểm |

## Nguồn dữ liệu cho workbook 2 sheet

| Sheet | Nguồn chính |
|---|---|
| `Chi tiết vào ra` | `employees`, `attendance_raw`, `day_results`, `adjustments` |
| `Tổng hợp` | `monthly_summaries`, `benefit_opening_balances`, `benefit_ledger` và kết quả 12 tháng đã lưu |

Các số thập phân nghiệp vụ được lưu dưới dạng chuỗi để giữ chính xác `Decimal`.
Ngày và giờ lưu ISO-8601 với offset Việt Nam `+07:00`; dữ liệu UTC từ phiên bản cũ
được tự chuyển sang UTC+7 khi hiển thị. Mỗi lần tính lại thay thế duy nhất lớp kết quả của `run_key`;
dữ liệu nguồn, điều chỉnh và audit không bị nhân đôi.

SQLite chạy theo WAL, ghi theo transaction và có index theo nhân viên/ngày, kỳ/trạng thái.
Với quy mô nội bộ thông thường, vài năm dữ liệu chỉ ở mức hàng trăm nghìn dòng và không
làm chậm giao diện đáng kể. UI chỉ truy vấn đúng kỳ/nhân viên đang xem, không tải toàn bộ DB.

## Quy tắc hiển thị lịch

- Chưa nhập/tính dữ liệu: lịch không tô trạng thái chấm công.
- Ngày lễ đã cấu hình vẫn được tô vì đó là dữ liệu lịch chung, không phải mock data.
- Sau khi tính: màu lấy từ `day_results` của lần chạy hoàn tất gần nhất.
- Điều chỉnh cá nhân lấy từ revision còn hiệu lực trong `adjustments`.

