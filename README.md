# MetaVision TimeDesk

Ứng dụng Windows desktop chạy offline để nhập Excel chấm công, kiểm tra ngoại lệ, tính công và xuất báo cáo Excel/PDF Meta Vision.

## Trạng thái MVP

- Engine dùng số nguyên phút và `Decimal`, tách khỏi UI.
- Import `.xlsx`, tự bỏ qua hàng ghi chú/tham số và giữ mã có số 0 đầu.
- Tính rounding, lunch overlap, đi muộn, về sớm, cộng dồn/cap tháng và thưởng chuyên cần.
- Phép phát sinh theo ngày ký hợp đồng, không ứng trước, cộng thâm niên mỗi 5 năm.
- WFH tối đa 3 ngày/tháng và 12 ngày/năm theo workbook chính sách mới.
- Phát hiện thiếu punch, giờ sai, bản ghi trùng, xung đột WFH/phép.
- Export workbook mới đúng 2 sheet: `Chi tiết vào ra` và `Tổng hợp`; không cần template và không ghi đè file có sẵn.
- Xuất PDF độc lập hoặc cùng Excel, gồm tổng quan kỳ công và chi tiết từng ngày.
- SQLite cục bộ lưu tách biệt nguồn, điều chỉnh, lịch chung, sổ phép/WFH,
  kết quả ngày/tháng, lỗi, snapshot chốt và lịch sử xuất; xem [DATABASE.md](docs/DATABASE.md).
- PySide6 có bảy màn hình chính, gồm hồ sơ nhân viên, đơn tự áp dụng, đối soát và báo cáo.

Tài liệu nghiệp vụ tổng thể: [TAI_LIEU_NGHIEP_VU.md](docs/TAI_LIEU_NGHIEP_VU.md).

Master data được nhập độc lập với dữ liệu chấm công; kỳ đã chốt bị khóa và mọi quyết định được audit. Xem [TESTING.md](docs/TESTING.md).

## Cài đặt phát triển

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[test,build]"
```

Chạy GUI:

```powershell
metavision-timedesk
```

Chạy CLI để kiểm tra nhanh:

```powershell
timedesk-cli calculate "Timesheet T10.2026.Nguyen_Thanh_Binh.xlsx" --standard-days 22
```

Xuất workbook:

```powershell
timedesk-cli calculate input.xlsx --standard-days 22 --output-dir output
```

## Test

```powershell
pytest
```

## Build Windows

Trên Windows PowerShell:

```powershell
.\scripts\build-windows.ps1
```

Output dự kiến: `dist\MetaVision-TimeDesk.exe`. Môi trường Linux hiện tại không xác minh được EXE Windows.

## Cấu trúc

```text
src/timedesk/
  domain/       model nghiệp vụ
  rules/        calculation engine
  excel/        importer/exporter
  services/     orchestration
  storage/      SQLite/audit/snapshot/backup
  reports/      PDF và báo cáo tổng hợp công ty
  ui/           bảy màn hình PySide6
tests/          unit + integration tests
docs/           hướng dẫn và policy
assets/         logo/mascot
```

Ứng dụng không dùng server, cloud, telemetry, đăng nhập hoặc API bên ngoài.

