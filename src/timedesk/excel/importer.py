from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.cell.cell import Cell
from openpyxl.utils.datetime import from_excel

from timedesk.domain import AttendanceRecord, Issue


@dataclass(frozen=True, slots=True)
class ColumnMapping:
    employee_id: int = 1
    employee_name: int = 2
    work_date: int = 3
    weekday: int = 4
    check_in: int = 5
    check_out: int = 6


@dataclass(slots=True)
class ImportPreview:
    records: list[AttendanceRecord] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    skipped_rows: list[int] = field(default_factory=list)
    sheet_name: str = ""
    leave_used_before: dict[tuple[str, int, int], Decimal] = field(default_factory=dict)
    wfh_used_before: dict[tuple[str, int, int], Decimal] = field(default_factory=dict)
    employee_profiles: dict[str, dict[str, str | None]] = field(default_factory=dict)
    benefit_history: dict[tuple[str, int, str, int], Decimal] = field(default_factory=dict)
    attendance_history: dict[tuple[str, int, str, int], tuple[int, int]] = field(default_factory=dict)

    @property
    def employee_count(self) -> int:
        return len({record.employee_id for record in self.records})

    @property
    def date_range(self) -> tuple[date, date] | None:
        if not self.records:
            return None
        values = [record.work_date for record in self.records]
        return min(values), max(values)


class TimesheetImporter:
    def __init__(self, mapping: ColumnMapping | None = None) -> None:
        self.mapping = mapping or ColumnMapping()

    def preview(self, path: str | Path, sheet_name: str | None = None) -> ImportPreview:
        source = Path(path)
        result = ImportPreview()
        try:
            workbook = load_workbook(source, data_only=True, read_only=False)
        except Exception as exc:
            result.issues.append(Issue("workbook_open_failed", f"Không thể mở file Excel: {exc}"))
            return result
        worksheet = workbook[sheet_name] if sheet_name else self._select_sheet(workbook)
        result.sheet_name = worksheet.title
        seen: set[tuple[str, date]] = set()
        for row_number in range(1, worksheet.max_row + 1):
            id_cell = worksheet.cell(row_number, self.mapping.employee_id)
            date_cell = worksheet.cell(row_number, self.mapping.work_date)
            employee_id = self._employee_id(id_cell)
            work_date = self._date(date_cell.value, workbook.epoch)
            if not employee_id or work_date is None:
                if any(worksheet.cell(row_number, col).value is not None for col in range(1, 7)):
                    result.skipped_rows.append(row_number)
                continue
            key = (employee_id, work_date)
            if key in seen:
                result.issues.append(Issue("duplicate_record", f"Dòng {row_number}: trùng {employee_id} / {work_date}."))
            seen.add(key)
            try:
                check_in = self._time(worksheet.cell(row_number, self.mapping.check_in).value, workbook.epoch)
                check_out = self._time(worksheet.cell(row_number, self.mapping.check_out).value, workbook.epoch)
            except ValueError as exc:
                result.issues.append(Issue("invalid_time", f"Dòng {row_number}: {exc}"))
                check_in = check_out = None
            employee_name = str(worksheet.cell(row_number, self.mapping.employee_name).value or "").strip()
            weekday = str(worksheet.cell(row_number, self.mapping.weekday).value or "").strip()
            result.records.append(AttendanceRecord(
                employee_id, employee_name, work_date, check_in, check_out, weekday,
                str(source), row_number,
            ))
        if not result.records:
            result.issues.append(Issue("no_records", "Không tìm thấy bản ghi chấm công hợp lệ."))
        else:
            self._read_benefit_history(workbook, result)
        return result

    @staticmethod
    def _read_benefit_history(workbook, result: ImportPreview) -> None:
        periods = {
            (record.employee_id, record.employee_name, record.work_date.year, record.work_date.month)
            for record in result.records
        }
        for employee_id, employee_name, year, month in periods:
            key = (employee_id, year, month)
            leave = TimesheetImporter._used_before_month(workbook, "Phep", employee_name, year, month)
            wfh = TimesheetImporter._used_before_month(workbook, "Sum.WFH", employee_name, year, month)
            if leave is not None:
                result.leave_used_before[key] = leave
            if wfh is not None:
                result.wfh_used_before[key] = wfh
            profile = TimesheetImporter._employee_profile(workbook, employee_name)
            if profile:
                result.employee_profiles[employee_id] = profile
            for kind, sheet_name in (("leave", "Phep"), ("wfh", "Sum.WFH")):
                for history_month, value in TimesheetImporter._monthly_benefits(
                    workbook, sheet_name, employee_name, year,
                ).items():
                    result.benefit_history[(employee_id, year, kind, history_month)] = value
            for threshold in ("9h", "9h30"):
                for history_month, values in TimesheetImporter._annual_attendance(
                    workbook, employee_name, year, threshold,
                ).items():
                    result.attendance_history[(employee_id, year, threshold, history_month)] = values

    @staticmethod
    def _employee_profile(workbook, employee_name: str) -> dict[str, str | None] | None:
        for sheet_name in ("Phep", "Sum.WFH"):
            if sheet_name not in workbook.sheetnames:
                continue
            sheet = workbook[sheet_name]
            rows = [
                row for row in range(5, sheet.max_row + 1)
                if str(sheet.cell(row, 1).value or "").strip() == employee_name.strip()
            ]
            if len(rows) == 1:
                row = rows[0]
                return {
                    "job_title": str(sheet.cell(row, 2).value or "").strip() or None,
                    "department": str(sheet.cell(row, 3).value or "").strip() or None,
                    "hire_date": str(sheet.cell(row, 4).value or "").strip() or None,
                }
        return None

    @staticmethod
    def _monthly_benefits(
        workbook, sheet_name: str, employee_name: str, year: int,
    ) -> dict[int, Decimal]:
        if sheet_name not in workbook.sheetnames:
            return {}
        sheet = workbook[sheet_name]
        if str(year) not in str(sheet["A1"].value or ""):
            return {}
        rows = [
            row for row in range(5, sheet.max_row + 1)
            if str(sheet.cell(row, 1).value or "").strip() == employee_name.strip()
        ]
        if len(rows) != 1:
            return {}
        values: dict[int, Decimal] = {}
        for month in range(1, 13):
            raw = sheet.cell(rows[0], 5 + month).value
            if raw is None or raw == "":
                continue
            try:
                values[month] = Decimal(str(raw))
            except (InvalidOperation, ValueError):
                pass
        return values

    @staticmethod
    def _annual_attendance(
        workbook, employee_name: str, year: int, threshold: str,
    ) -> dict[int, tuple[int, int]]:
        sheet_name = f"Chuyen can {year}.{threshold}-16h"
        if sheet_name not in workbook.sheetnames:
            return {}
        sheet = workbook[sheet_name]
        rows = [
            row for row in range(7, sheet.max_row + 1)
            if str(sheet.cell(row, 2).value or "").strip() == employee_name.strip()
        ]
        if len(rows) != 1:
            return {}
        minute_row = rows[0]
        count_row = minute_row + 1
        values: dict[int, tuple[int, int]] = {}
        for month in range(1, 13):
            minutes = sheet.cell(minute_row, 3 + month).value
            count = sheet.cell(count_row, 3 + month).value
            if isinstance(minutes, (int, float)) and isinstance(count, (int, float)):
                values[month] = (int(minutes), int(count))
        return values

    @staticmethod
    def _used_before_month(workbook, sheet_name: str, employee_name: str, year: int, month: int) -> Decimal | None:
        if sheet_name not in workbook.sheetnames:
            return None
        sheet = workbook[sheet_name]
        if str(year) not in str(sheet["A1"].value or ""):
            return None
        matching_rows = [
            row for row in range(5, sheet.max_row + 1)
            if str(sheet.cell(row, 1).value or "").strip() == employee_name.strip()
        ]
        if len(matching_rows) != 1:
            return None
        if month == 1:
            return Decimal("0")
        values: list[Decimal] = []
        row = matching_rows[0]
        for column in range(6, 5 + month):
            value = sheet.cell(row, column).value
            if value is None or value == "":
                return None
            try:
                values.append(Decimal(str(value)))
            except (InvalidOperation, ValueError):
                return None
        return sum(values, Decimal("0"))

    @staticmethod
    def _select_sheet(workbook):
        return workbook["Cong"] if "Cong" in workbook.sheetnames else workbook.active

    @staticmethod
    def _employee_id(cell: Cell) -> str:
        value = cell.value
        if value is None:
            return ""
        if isinstance(value, bool):
            return ""
        if isinstance(value, int):
            number_format = cell.number_format or ""
            if number_format and set(number_format) <= {"0"}:
                return f"{value:0{len(number_format)}d}"
            return str(value)
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value).strip()

    @staticmethod
    def _date(value: Any, epoch) -> date | None:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, (int, float)) and value > 1:
            try:
                parsed = from_excel(value, epoch)
                return parsed.date() if isinstance(parsed, datetime) else parsed
            except Exception:
                return None
        if isinstance(value, str):
            text = value.strip()
            for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
                try:
                    return datetime.strptime(text, fmt).date()
                except ValueError:
                    pass
        return None

    @staticmethod
    def _time(value: Any, epoch) -> time | None:
        if value is None or value == "":
            return None
        if isinstance(value, datetime):
            return value.time().replace(microsecond=0)
        if isinstance(value, time):
            return value.replace(microsecond=0)
        if isinstance(value, (int, float)):
            parsed = from_excel(value, epoch)
            if isinstance(parsed, datetime):
                return parsed.time().replace(microsecond=0)
            if isinstance(parsed, time):
                return parsed.replace(microsecond=0)
        if isinstance(value, str):
            text = value.strip()
            for fmt in ("%H:%M", "%H:%M:%S"):
                try:
                    return datetime.strptime(text, fmt).time()
                except ValueError:
                    pass
        raise ValueError(f"giờ không hợp lệ: {value!r}")

