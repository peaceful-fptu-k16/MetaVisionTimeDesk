from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill


class CompanyReportExporter:
    """Compact company-wide report generated only from persisted calculations."""

    HEAD_FILL = PatternFill("solid", fgColor="DCE5FF")

    def export(self, data: dict[str, list[dict[str, Any]]], output: str | Path) -> Path:
        target = Path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        workbook = Workbook()
        summary = workbook.active
        summary.title = "Tổng hợp công"
        self._write(summary, (
            "Mã NV", "Họ và tên", "Công thực tế", "Công chốt", "Khấu trừ muộn/sớm",
            "Số lần muộn", "Phép đã dùng", "Phép còn", "WFH đã dùng", "WFH còn", "Chuyên cần",
        ), [(
            row.get("employee_id"), row.get("full_name"), row.get("actual_days"),
            row.get("finalized_days"), row.get("attendance_deduction", "0"), row.get("late_count"),
            row.get("leave_used"), row.get("leave_remaining"), row.get("wfh_used"),
            row.get("wfh_remaining"), row.get("attendance_bonus"),
        ) for row in data.get("summaries", [])])
        balances = workbook.create_sheet("Tồn phép WFH")
        self._write(balances, (
            "Mã NV", "Họ và tên", "Phép đã dùng", "Phép còn", "WFH đã dùng", "WFH còn",
        ), [(
            row.get("employee_id"), row.get("full_name"), row.get("leave_used"),
            row.get("leave_remaining"), row.get("wfh_used"), row.get("wfh_remaining"),
        ) for row in data.get("summaries", [])])
        attendance = workbook.create_sheet("Chuyên cần")
        self._write(attendance, (
            "Mã NV", "Họ và tên", "Số lần muộn", "Phút muộn sau 9h",
            "Phút muộn sau 9h30", "Phút về sớm", "Khấu trừ công", "Thưởng chuyên cần",
        ), [(
            row.get("employee_id"), row.get("full_name"), row.get("late_count"),
            row.get("late_minutes"), row.get("late_930_minutes"), row.get("early_minutes"),
            row.get("attendance_deduction", "0"),
            row.get("attendance_bonus"),
        ) for row in data.get("summaries", [])])
        annual = workbook.create_sheet("Chuyên cần năm")
        self._write(annual, (
            "Mã NV", "Họ và tên", "Tháng", "Số lần muộn", "Phút muộn sau 9h",
            "Phút muộn sau 9h30", "Phút về sớm", "Khấu trừ công", "Thưởng chuyên cần",
        ), [(
            row.get("employee_id"), row.get("full_name"), row.get("month"), row.get("late_count"),
            row.get("late_minutes"), row.get("late_930_minutes"), row.get("early_minutes"),
            row.get("attendance_deduction", "0"),
            row.get("attendance_bonus"),
        ) for row in data.get("annual_summaries", [])])
        requests = workbook.create_sheet("Đơn và quyền lợi")
        self._write(requests, (
            "Mã NV", "Loại", "Từ ngày", "Đến ngày", "Thời lượng", "Nguồn chi trả", "Trạng thái",
        ), [(
            row.get("employee_id"), row.get("request_type"), row.get("start_date"), row.get("end_date"),
            row.get("fraction"), row.get("paid_source"), row.get("status"),
        ) for row in data.get("requests", [])])
        issues = workbook.create_sheet("Ngoại lệ")
        self._write(issues, ("Mã NV", "Ngày", "Mã lỗi", "Mức độ", "Nội dung", "Trạng thái"), [(
            row.get("employee_id"), row.get("work_date"), row.get("code"), row.get("severity"),
            row.get("message"), row.get("state"),
        ) for row in data.get("issues", [])])
        workbook.save(target)
        return target

    def _write(self, sheet, headers: tuple[str, ...], rows: list[tuple[Any, ...]]) -> None:
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="243654")
            cell.fill = self.HEAD_FILL
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for row in rows:
            sheet.append(row)
        decimal_headers = {
            "Công thực tế", "Công chốt", "Khấu trừ muộn/sớm", "Khấu trừ công",
            "Phép đã dùng", "Phép còn", "WFH đã dùng", "WFH còn",
        }
        for column, header in enumerate(headers, 1):
            if header not in decimal_headers:
                continue
            for row in range(2, sheet.max_row + 1):
                cell = sheet.cell(row, column)
                if cell.value in (None, ""):
                    continue
                try:
                    value = Decimal(str(cell.value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                except (InvalidOperation, ValueError):
                    continue
                cell.value = float(value)
                cell.number_format = "0.00"
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for column in sheet.columns:
            width = min(32, max(12, max(len(str(cell.value or "")) for cell in column) + 2))
            sheet.column_dimensions[column[0].column_letter].width = width
