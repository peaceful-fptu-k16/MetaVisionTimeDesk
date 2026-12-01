from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.cell.cell import Cell

from timedesk.domain import Issue


@dataclass(slots=True)
class MasterDataPreview:
    profiles: list[dict[str, Any]] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)


class MasterDataImporter:
    SHEET_NAME = "Master data nhan su"

    def preview(self, path: str | Path) -> MasterDataPreview:
        result = MasterDataPreview()
        try:
            workbook = load_workbook(path, data_only=True, read_only=False)
        except Exception as exc:
            result.issues.append(Issue("master_open_failed", f"Không thể mở master data: {exc}"))
            return result
        if self.SHEET_NAME not in workbook.sheetnames:
            result.issues.append(Issue(
                "master_sheet_missing", f"Không tìm thấy sheet '{self.SHEET_NAME}'.",
            ))
            return result
        sheet = workbook[self.SHEET_NAME]
        seen: set[str] = set()
        for row in range(2, sheet.max_row + 1):
            employee_id = self._employee_id(sheet.cell(row, 1))
            if not employee_id:
                continue
            if employee_id in seen:
                result.issues.append(Issue(
                    "master_duplicate_employee", f"Dòng {row}: trùng mã nhân viên {employee_id}.",
                ))
                continue
            seen.add(employee_id)
            full_name = str(sheet.cell(row, 2).value or "").strip()
            gender = str(sheet.cell(row, 3).value or "").strip()
            company_start = self._date(sheet.cell(row, 4).value)
            contract_start = self._date(sheet.cell(row, 5).value)
            if not full_name or company_start is None or contract_start is None:
                result.issues.append(Issue(
                    "master_required_value_missing",
                    f"Dòng {row}: thiếu họ tên, ngày vào công ty hoặc ngày ký hợp đồng.",
                ))
                continue
            childcare_from, childcare_to = self._childcare_dates(sheet.cell(row, 6).value)
            result.profiles.append({
                "employee_id": employee_id,
                "full_name": full_name,
                "gender": gender,
                "company_start_date": company_start,
                "contract_start_date": contract_start,
                "childcare_from": childcare_from,
                "childcare_to": childcare_to,
                "employment_status": "active",
            })
        if not result.profiles:
            result.issues.append(Issue("master_no_profiles", "Không tìm thấy hồ sơ nhân sự hợp lệ."))
        return result

    @staticmethod
    def _employee_id(cell: Cell) -> str:
        value = cell.value
        if value is None or isinstance(value, bool):
            return ""
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            number = int(value)
            number_format = cell.number_format or ""
            width = len(number_format) if number_format and set(number_format) <= {"0"} else 5
            return f"{number:0{width}d}"
        text = str(value).strip()
        return text.zfill(5) if text.isdigit() else text

    @staticmethod
    def _date(value: Any) -> date | None:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
                try:
                    return datetime.strptime(value.strip(), fmt).date()
                except ValueError:
                    pass
        return None

    @classmethod
    def _childcare_dates(cls, value: Any) -> tuple[date | None, date | None]:
        text = str(value or "")
        matches = re.findall(r"\b\d{1,2}/\d{1,2}/\d{4}\b", text)
        if len(matches) < 2:
            return None, None
        return cls._date(matches[0]), cls._date(matches[1])
