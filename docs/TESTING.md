# Kiểm thử

Chạy:

```bash
python -m pytest
```

Fixture workbook tháng 10/2026 được dùng để kiểm tra import mã `00012`, cấu trúc 2 sheet và khả năng mở lại output bằng `openpyxl`.

## Đã kiểm thử tự động

- Rounding in/out và boundary.
- Lunch overlap cho ca sáng/chiều.
- Late/early dùng punch gốc.
- Các ví dụ 09:00–16:00 và 09:00–20:30.
- Bonus 3/4 lần muộn.
- Cap tháng, WFH conflict, duplicate, invalid/missing punch.
- Phép còn 1 ngày, phép nửa ngày, hết phép và thiếu opening balance.
- Phép theo hợp đồng/thâm niên; WFH giới hạn 3 ngày/tháng và 12 ngày/năm.
- Chuẩn 7 giờ theo thời gian nuôi con nhỏ, ngày lễ hưởng lương và khấu trừ muộn/sớm.
- Import master data, workflow phê duyệt và khóa thay đổi sau khi chốt kỳ.
- Calendar move, cycle và duplicate target.
- Native/string time, leap date, empty/broken workbook.
- Export đúng 2 sheet (`Chi tiết vào ra`, `Tổng hợp`), reopen và no-overwrite.
- Snapshot versioning, audit và backup SQLite.

## Chưa xác minh trong môi trường hiện tại

- Chạy tương tác đầy đủ trên máy Windows 10/11 thực.
- Hiển thị tại Windows scaling 125–150%.
- Mở output bằng Microsoft Excel desktop và recalculation thực tế.
- End-to-end GUI automation.
- Dữ liệu lịch sử/opening balance production.

## Windows build đã xác minh

- Đã cross-build `MetaVision-TimeDesk.exe` bằng Python 3.12.8, PySide6 6.8.1.1 và PyInstaller 6.11.1 trong Wine.
- File được nhận diện là `PE32+ GUI x86-64` và smoke test xác nhận tiến trình khởi động ổn định dưới Wine.
- SHA-256: `8b0ccfc8e8a1dcfa76eeac80e94646279582420e490e4024d1db5493166f3029`.

Workbook mẫu cũ có công thức tổng phút muộn chỉ tới dòng 32; exporter mới ghi kết quả do engine tính toàn tháng vào ô tổng, không sao chép vùng tổng bị thiếu.

