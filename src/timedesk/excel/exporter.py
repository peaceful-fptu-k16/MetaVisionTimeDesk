from __future__ import annotations

from calendar import monthrange
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from timedesk.domain import MonthlySummary


DAY_QUANTUM = Decimal("0.01")


def rounded_days(value: Decimal) -> Decimal:
    return value.quantize(DAY_QUANTUM, rounding=ROUND_HALF_UP)


class TimesheetExporter:
    """Create a self-contained, polished two-sheet workbook."""

    REQUIRED_SHEETS = ("Chi tiết vào ra", "Tổng hợp")
    NAVY = "243654"
    MUTED = "748198"
    BORDER = "D9E1EC"
    HEADER = "DDE6FF"
    HEADER_TEXT = "344A8A"
    WHITE = "FFFFFF"
    WEEKEND = "F1F3F7"
    WFH = "F0EAFE"
    LEAVE = "E6F5EF"
    HOLIDAY = "F9E8EE"
    WARNING = "FFF0DF"

    def export(
        self, summary: MonthlySummary, output_path: str | Path,
        context: dict | None = None,
    ) -> Path:
        destination = Path(output_path)
        if destination.exists():
            raise FileExistsError(f"File đã tồn tại: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        workbook = Workbook()
        detail = workbook.active
        detail.title = self.REQUIRED_SHEETS[0]
        overview = workbook.create_sheet(self.REQUIRED_SHEETS[1])
        self._write_detail(detail, summary)
        self._write_summary(overview, summary, context or {})
        workbook.calculation.fullCalcOnLoad = True
        workbook.calculation.forceFullCalc = True
        workbook.save(destination)
        return destination

    def _write_detail(self, sheet, summary: MonthlySummary) -> None:
        sheet.sheet_view.showGridLines = False
        sheet.freeze_panes = "A6"
        days = monthrange(summary.year, summary.month)[1]
        sheet.auto_filter.ref = f"A5:P{5 + days}"
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.print_title_rows = "1:5"
        sheet.merge_cells("A1:P1")
        sheet["A1"] = f"CHI TIẾT GIỜ VÀO RA · THÁNG {summary.month:02d}/{summary.year}"
        sheet["A1"].font = Font(name="Segoe UI", size=18, bold=True, color=self.WHITE)
        sheet["A1"].fill = PatternFill("solid", fgColor=self.NAVY)
        sheet["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        sheet.row_dimensions[1].height = 34
        sheet.merge_cells("A2:H2")
        sheet["A2"] = f"{summary.employee_name} · {summary.employee_id}"
        sheet["A2"].font = Font(name="Segoe UI", size=12, bold=True, color=self.NAVY)
        sheet["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        sheet.merge_cells("I2:P2")
        sheet["I2"] = "MetaVision TimeDesk · Dữ liệu làm tròn đến 2 chữ số"
        sheet["I2"].font = Font(name="Segoe UI", size=9, color=self.MUTED)
        sheet["I2"].alignment = Alignment(horizontal="right", vertical="center", indent=1)
        sheet.merge_cells("A3:P3")
        sheet["A3"] = "Block vào làm tròn lên 5 phút · Block ra làm tròn xuống 5 phút · Nghỉ trưa 12:00–13:15"
        sheet["A3"].font = Font(name="Segoe UI", size=9, italic=True, color=self.MUTED)
        sheet["A3"].alignment = Alignment(horizontal="left", vertical="center", indent=1)

        headers = (
            "STT", "Ngày", "Thứ", "Giờ vào", "Giờ ra", "Block vào", "Block ra", "Giờ công",
            "Ngày công", "Trạng thái", "Muộn > 9h", "Muộn > 9h30", "Về sớm", "Phép", "WFH", "Ghi chú",
        )
        for column, title in enumerate(headers, 1):
            cell = sheet.cell(5, column, title)
            cell.font = Font(name="Segoe UI", size=9, bold=True, color=self.HEADER_TEXT)
            cell.fill = PatternFill("solid", fgColor=self.HEADER)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = self._border()
        sheet.row_dimensions[5].height = 34

        by_day = {item.record.work_date.day: item for item in summary.day_results}
        for day in range(1, days + 1):
            row = 5 + day
            current = datetime(summary.year, summary.month, day)
            result = by_day.get(day)
            weekend = current.weekday() >= 5
            values: list[object] = [
                day, current, ("Hai", "Ba", "Tư", "Năm", "Sáu", "Bảy", "CN")[current.weekday()],
            ]
            if result:
                note = "; ".join(filter(None, (
                    result.note, "; ".join(issue.message for issue in result.issues),
                )))
                status_label = self._status_label(result.status.value)
                if result.note.startswith("Đi làm"):
                    status_label = "Đi làm + " + (
                        "Nghỉ phép" if result.status.value == "leave" else "WFH"
                    )
                values.extend((
                    result.record.check_in, result.record.check_out, result.rounded_in, result.rounded_out,
                    float((Decimal(result.worked_minutes) / Decimal(60)).quantize(DAY_QUANTUM, rounding=ROUND_HALF_UP)),
                    float(rounded_days(result.credited_days)), status_label,
                    result.late_minutes, result.late_930_minutes, result.early_minutes,
                    float(rounded_days(result.leave_used)), float(rounded_days(result.wfh_used)), note,
                ))
                fill = self._result_fill(result.status.value, bool(result.issues), weekend)
            else:
                values.extend((None, None, None, None, None, None, "Cuối tuần" if weekend else "Chưa có dữ liệu", 0, 0, 0, 0, 0, ""))
                fill = self.WEEKEND if weekend else self.WHITE
            for column, value in enumerate(values, 1):
                cell = sheet.cell(row, column, value)
                cell.font = Font(name="Segoe UI", size=9, color=self.NAVY)
                cell.fill = PatternFill("solid", fgColor=fill)
                cell.border = self._border()
                # Keep operational columns visually scannable. Only the free-form
                # note remains left-aligned, with an inset so text does not touch
                # the cell border.
                cell.alignment = Alignment(
                    horizontal="left" if column == 16 else "center",
                    vertical="center", wrap_text=column == 16,
                    indent=1 if column == 16 else 0,
                )
            sheet.cell(row, 2).number_format = "dd/mm/yyyy"
            for column in (4, 5, 6, 7):
                sheet.cell(row, column).number_format = "hh:mm"
            for column in (8, 9, 14, 15):
                sheet.cell(row, column).number_format = "0.00"
            sheet.row_dimensions[row].height = 30

        widths = (6, 14, 9, 11, 11, 12, 12, 11, 11, 19, 13, 14, 12, 10, 10, 45)
        for index, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(index)].width = width

    def _write_summary(self, sheet, summary: MonthlySummary, context: dict) -> None:
        sheet.sheet_view.showGridLines = False
        sheet.freeze_panes = "A19"
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 1
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        for column, width in enumerate((15, 19, 18, 18, 20, 20, 20, 28), 1):
            sheet.column_dimensions[get_column_letter(column)].width = width

        sheet.merge_cells("A1:H1")
        sheet["A1"] = f"TỔNG HỢP CHẤM CÔNG · THÁNG {summary.month:02d}/{summary.year}"
        sheet["A1"].font = Font(name="Segoe UI", size=18, bold=True, color=self.WHITE)
        sheet["A1"].fill = PatternFill("solid", fgColor=self.NAVY)
        sheet["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        sheet.row_dimensions[1].height = 34
        sheet.merge_cells("A2:F2")
        sheet["A2"] = f"{summary.employee_name} · {summary.employee_id}"
        sheet["A2"].font = Font(name="Segoe UI", size=12, bold=True, color=self.NAVY)
        sheet["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        sheet.merge_cells("G2:H2")
        sheet["G2"] = "Báo cáo nội bộ MetaVision"
        sheet["G2"].font = Font(name="Segoe UI", size=9, color=self.MUTED)
        sheet["G2"].alignment = Alignment(horizontal="right", vertical="center", indent=1)

        cards = (
            ("A4:B4", "A5:B6", "CÔNG CHUẨN", self._decimal(summary.standard_days), "E9EEFF"),
            ("C4:D4", "C5:D6", "CÔNG THỰC TẾ", self._decimal(summary.actual_days), "F1ECFF"),
            ("E4:F4", "E5:F6", "CÔNG CHỐT", self._decimal(summary.finalized_days), "E5F4EF"),
            ("G4:H4", "G5:H6", "CHUYÊN CẦN", f"{summary.attendance_bonus:,.0f} đ".replace(",", "."), "FFF0DF"),
        )
        for label_range, value_range, title, value, fill in cards:
            sheet.merge_cells(label_range)
            sheet.merge_cells(value_range)
            label_cell = sheet[label_range.split(":")[0]]
            value_cell = sheet[value_range.split(":")[0]]
            label_cell.value = title
            value_cell.value = value
            for target_range in (label_range, value_range):
                for row in sheet[target_range]:
                    for cell in row:
                        cell.fill = PatternFill("solid", fgColor=fill)
                        cell.border = self._border()
            label_cell.font = Font(name="Segoe UI", size=9, bold=True, color=self.MUTED)
            value_cell.font = Font(name="Segoe UI", size=18, bold=True, color=self.NAVY)
            label_cell.alignment = value_cell.alignment = Alignment(horizontal="center", vertical="center")

        late_930 = sum(item.late_930_minutes for item in summary.day_results)
        early_count = sum(1 for item in summary.day_results if item.early_minutes > 0)
        late_930_count = sum(1 for item in summary.day_results if item.late_930_minutes > 0)
        self._section(sheet, 8, "PHÉP & WFH", 1, 4)
        self._section(sheet, 8, "CHUYÊN CẦN & KHẤU TRỪ", 5, 8)
        benefit_rows = (
            ("Hạn mức phép năm", self._decimal(summary.leave_entitlement), "Phép tích lũy", self._decimal(summary.leave_accrued)),
            ("Phép dùng tháng này", self._decimal(summary.leave_used), "Phép còn", self._optional_decimal(summary.leave_remaining)),
            ("Hạn mức WFH năm", "12.00", "Giới hạn WFH tháng", "3.00"),
            ("WFH dùng tháng này", self._decimal(summary.wfh_used), "WFH còn", self._optional_decimal(summary.wfh_remaining)),
        )
        attendance_rows = (
            ("Đi muộn sau 9h", f"{summary.late_count} lần", "Tổng phút", str(summary.late_minutes)),
            ("Đi muộn sau 9h30", f"{late_930_count} lần", "Tổng phút", str(late_930)),
            ("Về sớm trước 16h", f"{early_count} lần", "Tổng phút", str(summary.early_minutes)),
            ("Khấu trừ muộn/sớm", self._decimal(summary.attendance_deduction), "Công chốt", self._decimal(summary.finalized_days)),
        )
        self._key_value_grid(sheet, 9, 1, benefit_rows)
        self._key_value_grid(sheet, 9, 5, attendance_rows)

        self._section(sheet, 16, "LŨY KẾ 12 THÁNG", 1, 8)
        headers = ("Tháng", "Phép dùng", "WFH dùng", "Phút 9h", "Số lần 9h", "Phút 9h30", "Số lần 9h30", "Ghi chú")
        for column, title in enumerate(headers, 1):
            cell = sheet.cell(18, column, title)
            cell.font = Font(name="Segoe UI", size=9, bold=True, color=self.HEADER_TEXT)
            cell.fill = PatternFill("solid", fgColor=self.HEADER)
            cell.border = self._border()
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        leave_history = dict(context.get("leave_by_month", {}))
        wfh_history = dict(context.get("wfh_by_month", {}))
        attendance_9h = dict(context.get("attendance_9h", {}))
        attendance_930 = dict(context.get("attendance_930", {}))
        leave_history[summary.month] = summary.leave_used
        wfh_history[summary.month] = summary.wfh_used
        attendance_9h[summary.month] = {
            "minutes": summary.late_minutes + summary.early_minutes,
            "count": sum(1 for item in summary.day_results if item.late_minutes or item.early_minutes),
        }
        attendance_930[summary.month] = {
            "minutes": late_930 + summary.early_minutes,
            "count": sum(1 for item in summary.day_results if item.late_930_minutes or item.early_minutes),
        }
        for month in range(1, 13):
            row = 18 + month
            h9 = attendance_9h.get(month, {})
            h930 = attendance_930.get(month, {})
            values = (
                f"Tháng {month}", self._history_decimal(leave_history.get(month)),
                self._history_decimal(wfh_history.get(month)), h9.get("minutes"), h9.get("count"),
                h930.get("minutes"), h930.get("count"), "Kỳ hiện tại" if month == summary.month else "",
            )
            fill = "F6F8FC" if month % 2 == 0 else self.WHITE
            for column, value in enumerate(values, 1):
                cell = sheet.cell(row, column, value)
                cell.font = Font(name="Segoe UI", size=9, color=self.NAVY)
                cell.fill = PatternFill("solid", fgColor=fill)
                cell.border = self._border()
                cell.alignment = Alignment(horizontal="center", vertical="center")
            for column in (2, 3):
                sheet.cell(row, column).number_format = "0.00"
            sheet.row_dimensions[row].height = 24
        sheet.auto_filter.ref = "A18:H30"

    def _section(self, sheet, row: int, title: str, start: int, end: int) -> None:
        sheet.merge_cells(start_row=row, start_column=start, end_row=row, end_column=end)
        cell = sheet.cell(row, start, title)
        cell.font = Font(name="Segoe UI", size=10, bold=True, color=self.HEADER_TEXT)
        cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        for column in range(start, end + 1):
            target = sheet.cell(row, column)
            target.fill = PatternFill("solid", fgColor=self.HEADER)
            target.border = self._border()

    def _key_value_grid(self, sheet, start_row: int, start_column: int, rows) -> None:
        for offset, values in enumerate(rows):
            row = start_row + offset
            for pair in range(2):
                label_column = start_column + pair * 2
                value_column = label_column + 1
                label_cell = sheet.cell(row, label_column, values[pair * 2])
                value_cell = sheet.cell(row, value_column, values[pair * 2 + 1])
                label_cell.font = Font(name="Segoe UI", size=9, color=self.MUTED)
                value_cell.font = Font(name="Segoe UI", size=9, bold=True, color=self.NAVY)
                for cell in (label_cell, value_cell):
                    cell.fill = PatternFill("solid", fgColor="FAFBFD")
                    cell.border = self._border()
                label_cell.alignment = Alignment(
                    horizontal="left", vertical="center", wrap_text=True, indent=1,
                )
                value_cell.alignment = Alignment(
                    horizontal="center", vertical="center", wrap_text=True,
                )
            sheet.row_dimensions[row].height = 30

    def _result_fill(self, status: str, has_issue: bool, weekend: bool) -> str:
        if has_issue:
            return self.WARNING
        if status == "wfh":
            return self.WFH
        if status in {"leave", "paid_leave"}:
            return self.LEAVE
        if status == "holiday":
            return self.HOLIDAY
        if weekend:
            return self.WEEKEND
        return self.WHITE

    @staticmethod
    def _status_label(status: str) -> str:
        return {
            "work": "Đi làm", "wfh": "WFH", "leave": "Nghỉ phép", "holiday": "Ngày lễ",
            "paid_leave": "Nghỉ hưởng lương", "social_insurance": "Nghỉ BHXH",
            "unpaid": "Nghỉ không lương", "other": "Nghỉ khác",
        }.get(status, status)

    def _border(self) -> Border:
        side = Side(style="thin", color=self.BORDER)
        return Border(left=side, right=side, top=side, bottom=side)

    @staticmethod
    def _decimal(value: Decimal) -> str:
        return f"{rounded_days(value):.2f}"

    @staticmethod
    def _optional_decimal(value: Decimal | None) -> str:
        return "Chưa đủ dữ liệu" if value is None else f"{rounded_days(value):.2f}"

    @staticmethod
    def _history_decimal(value) -> float | None:
        if value is None:
            return None
        return float(rounded_days(Decimal(str(value))))
