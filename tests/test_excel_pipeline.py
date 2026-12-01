from datetime import date, time
from decimal import Decimal
from pathlib import Path
import re

from openpyxl import Workbook, load_workbook

from timedesk.domain import Adjustment, AttendanceRecord, WorkStatus
from timedesk.excel import TimesheetExporter, TimesheetImporter
from timedesk.rules import AttendanceEngine
from timedesk.reports import TimesheetPdfExporter


REFERENCE = Path("/workspace/attachments/2d1e8405-5c29-4ccc-b5fb-06427edd7064/Timesheet T10.2026.Nguyen_Thanh_Binh.xlsx")


def test_reference_import_preserves_employee_id_and_ignores_parameter_rows():
    preview = TimesheetImporter().preview(REFERENCE)
    assert preview.sheet_name == "Cong"
    assert preview.records
    assert {record.employee_id for record in preview.records} == {"00012"}
    assert preview.records[0].work_date == date(2026, 10, 1)
    assert preview.leave_used_before[("00012", 2026, 10)] == Decimal("9")
    assert preview.wfh_used_before[("00012", 2026, 10)] == Decimal("6.5")
    assert preview.employee_profiles["00012"]["department"] == "Application Development"
    assert preview.benefit_history[("00012", 2026, "leave", 1)] == Decimal("1")
    assert preview.attendance_history[("00012", 2026, "9h", 1)] == (23, 1)


def test_import_supports_native_and_string_times(tmp_path):
    path = tmp_path / "input.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Mã", "Tên", "Ngày", "Thứ", "Vào", "Ra"])
    sheet.append([12, "A", date(2024, 2, 29), "Năm", time(9), "18:15:00"])
    sheet["A2"].number_format = "00000"
    workbook.save(path)
    preview = TimesheetImporter().preview(path)
    assert preview.records[0].employee_id == "00012"
    assert preview.records[0].check_in == time(9)
    assert preview.records[0].check_out == time(18, 15)


def test_empty_workbook_reports_no_records(tmp_path):
    path = tmp_path / "empty.xlsx"
    Workbook().save(path)
    preview = TimesheetImporter().preview(path)
    assert preview.issues[-1].code == "no_records"


def test_broken_workbook_reports_open_failure(tmp_path):
    path = tmp_path / "broken.xlsx"
    path.write_text("not excel")
    preview = TimesheetImporter().preview(path)
    assert preview.issues[0].code == "workbook_open_failed"


def test_export_has_exactly_two_readable_sheets_and_reopens(tmp_path):
    records = [AttendanceRecord("00012", "Nguyễn Thanh Bình", date(2026, 10, 1), time(9), time(18, 15))]
    summary = AttendanceEngine().calculate_month(records, Decimal("22"))
    output = tmp_path / "output.xlsx"
    TimesheetExporter().export(summary, output, {
        "leave_by_month": {1: Decimal("1")},
        "wfh_by_month": {1: Decimal("0.5")},
        "attendance_9h": {1: {"minutes": 23, "count": 1}},
        "attendance_930": {1: {"minutes": 0, "count": 0}},
    })
    workbook = load_workbook(output, data_only=False)
    assert workbook.sheetnames == ["Chi tiết vào ra", "Tổng hợp"]
    detail = workbook["Chi tiết vào ra"]
    overview = workbook["Tổng hợp"]
    assert detail["A6"].value == 1
    assert detail["D6"].value == time(9)
    assert detail["I6"].value == 1
    assert detail.freeze_panes == "A6"
    assert detail["J6"].alignment.horizontal == "center"
    assert detail["P6"].alignment.horizontal == "left"
    assert detail["P6"].alignment.indent == 1
    assert detail.row_dimensions[6].height == 30
    assert overview["A5"].value == "22.00"
    assert overview["B19"].value == 1
    assert overview["D19"].value == 23
    assert overview["B9"].alignment.horizontal == "center"
    assert overview["A9"].alignment.indent == 1


def test_export_refuses_overwrite(tmp_path):
    output = tmp_path / "exists.xlsx"
    output.touch()
    summary = AttendanceEngine().calculate_month(
        [AttendanceRecord("00012", "A", date(2026, 10, 1), time(9), time(18, 15))], Decimal("22")
    )
    try:
        TimesheetExporter().export(summary, output)
    except FileExistsError:
        pass
    else:
        raise AssertionError("Expected FileExistsError")


def test_excel_displays_day_values_with_two_decimal_rounding(tmp_path):
    records = [AttendanceRecord("00012", "A", date(2026, 10, 1), time(9), time(16))]
    summary = AttendanceEngine().calculate_month(records, Decimal("22"))
    output = tmp_path / "rounded.xlsx"
    TimesheetExporter().export(summary, output)
    workbook = load_workbook(output, data_only=False)
    sheet = workbook["Chi tiết vào ra"]
    assert sheet["I6"].value == 0.72
    assert sheet["I6"].number_format == "0.00"
    assert workbook["Tổng hợp"]["C5"].value == "0.72"


def test_valid_wfh_exports_as_one_full_workday(tmp_path):
    record = AttendanceRecord("00012", "A", date(2026, 10, 1), None, None)
    adjustment = Adjustment("00012", record.work_date, WorkStatus.WFH)
    summary = AttendanceEngine().calculate_month(
        [record], Decimal("22"), adjustments=[adjustment], wfh_balance=Decimal("1"),
    )
    output = tmp_path / "wfh.xlsx"
    TimesheetExporter().export(summary, output)
    workbook = load_workbook(output, data_only=False)
    assert workbook["Chi tiết vào ra"]["I6"].value == 1
    assert workbook["Chi tiết vào ra"]["I6"].number_format == "0.00"


def test_half_day_wfh_exports_combined_status_note_and_two_decimals(tmp_path):
    record = AttendanceRecord("00012", "A", date(2026, 10, 29), time(8, 10), time(11))
    adjustment = Adjustment(
        "00012", record.work_date, WorkStatus.WFH, Decimal("0.5"), "afternoon",
    )
    summary = AttendanceEngine().calculate_month(
        [record], Decimal("22"), adjustments=[adjustment], wfh_balance=Decimal("0.5"),
    )
    output = tmp_path / "half-day-wfh.xlsx"
    TimesheetExporter().export(summary, output)
    sheet = load_workbook(output, data_only=False)["Chi tiết vào ra"]
    row = 5 + 29
    assert sheet.cell(row, 9).value == 0.85
    assert sheet.cell(row, 9).number_format == "0.00"
    assert sheet.cell(row, 10).value == "Đi làm + WFH"
    assert "WFH buổi chiều" in sheet.cell(row, 16).value
    assert "về sớm 60 phút" in sheet.cell(row, 16).value


def test_pdf_export_is_standalone_and_refuses_overwrite(tmp_path):
    summary = AttendanceEngine().calculate_month(
        [
            AttendanceRecord("00012", "Nguyễn Thanh Bình", date(2026, 10, day), time(9), time(18, 15))
            for day in range(1, 32)
        ],
        Decimal("22"),
    )
    output = tmp_path / "report.pdf"
    exporter = TimesheetPdfExporter()
    exporter.export(summary, output, {"employee": {"department": "Application Development"}})
    pdf_bytes = output.read_bytes()
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(re.findall(rb"/Type /Page\b", pdf_bytes)) == 1
    assert output.stat().st_size > 10_000
    try:
        exporter.export(summary, output)
    except FileExistsError:
        pass
    else:
        raise AssertionError("Expected FileExistsError")

