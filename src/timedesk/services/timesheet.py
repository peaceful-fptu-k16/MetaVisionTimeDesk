from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path

from timedesk.domain import Adjustment, CompanyCalendar, EmployeePolicy, MonthlySummary
from timedesk.excel import ImportPreview, TimesheetExporter, TimesheetImporter
from timedesk.rules import AttendanceEngine
from timedesk.reports import CompanyReportExporter, TimesheetPdfExporter
from timedesk.storage import Database


@dataclass(frozen=True, slots=True)
class CalculationResult:
    preview: ImportPreview
    summaries: tuple[MonthlySummary, ...]


class TimesheetService:
    def __init__(self, database: Database | None = None) -> None:
        self.database = database
        self.importer = TimesheetImporter()
        self.engine = AttendanceEngine()
        self.exporter = TimesheetExporter()
        self.pdf_exporter = TimesheetPdfExporter()
        self.company_report_exporter = CompanyReportExporter()

    @staticmethod
    def merge_results(existing: CalculationResult | None, incoming: CalculationResult) -> CalculationResult:
        """Accumulate separately imported employee files; the newest row wins on an exact key."""
        if existing is None:
            return incoming
        records = {
            (record.employee_id, record.work_date): record
            for record in existing.preview.records
        }
        records.update({
            (record.employee_id, record.work_date): record
            for record in incoming.preview.records
        })
        preview = ImportPreview(
            records=sorted(records.values(), key=lambda value: (value.employee_id, value.work_date)),
            issues=[*existing.preview.issues, *incoming.preview.issues],
            skipped_rows=[*existing.preview.skipped_rows, *incoming.preview.skipped_rows],
            sheet_name="Nhiều file",
            leave_used_before={**existing.preview.leave_used_before, **incoming.preview.leave_used_before},
            wfh_used_before={**existing.preview.wfh_used_before, **incoming.preview.wfh_used_before},
            employee_profiles={**existing.preview.employee_profiles, **incoming.preview.employee_profiles},
            benefit_history={**existing.preview.benefit_history, **incoming.preview.benefit_history},
            attendance_history={**existing.preview.attendance_history, **incoming.preview.attendance_history},
        )
        summaries = {
            (summary.employee_id, summary.year, summary.month): summary
            for summary in existing.summaries
        }
        summaries.update({
            (summary.employee_id, summary.year, summary.month): summary
            for summary in incoming.summaries
        })
        return CalculationResult(preview, tuple(sorted(
            summaries.values(), key=lambda value: (value.year, value.month, value.employee_name, value.employee_id),
        )))

    def calculate_file(
        self,
        source: str | Path,
        standard_days: Decimal,
        calendar: CompanyCalendar | None = None,
        adjustments: list[Adjustment] | None = None,
        leave_balances: dict[str, Decimal] | None = None,
        wfh_balances: dict[str, Decimal] | None = None,
        leave_used_before: dict[str, Decimal] | None = None,
        wfh_used_before: dict[str, Decimal] | None = None,
        employee_policies: dict[str, EmployeePolicy] | None = None,
    ) -> CalculationResult:
        preview = self.importer.preview(source)
        if self.database:
            preview.records = [
                replace(
                    record,
                    employee_id=self.database.canonical_employee_id(record.employee_id, record.employee_name),
                )
                for record in preview.records
            ]
        grouped: dict[tuple[str, int, int], list] = {}
        for record in preview.records:
            grouped.setdefault((record.employee_id, record.work_date.year, record.work_date.month), []).append(record)
        all_adjustments = list(adjustments or [])
        if self.database:
            periods = {(year, month) for _, year, month in grouped}
            persisted = [
                value for year, month in periods
                for value in self.database.approved_request_adjustments(year, month)
            ]
            existing_keys = {(value.employee_id, value.work_date) for value in all_adjustments}
            all_adjustments.extend(
                value for value in persisted
                if (value.employee_id, value.work_date) not in existing_keys
            )
        summaries = tuple(
            self.engine.calculate_month(
                records,
                standard_days,
                calendar,
                [a for a in all_adjustments if a.employee_id == records[0].employee_id],
                (leave_balances or {}).get(records[0].employee_id) if leave_balances is not None else (
                    self.database.benefit_remaining(
                        records[0].employee_id, records[0].work_date.year, "leave",
                    ) if self.database else None
                ),
                (wfh_balances or {}).get(records[0].employee_id) if wfh_balances is not None else (
                    self.database.benefit_remaining(
                        records[0].employee_id, records[0].work_date.year, "wfh",
                    ) if self.database else None
                ),
                (leave_used_before or {}).get(
                    records[0].employee_id,
                    preview.leave_used_before.get((records[0].employee_id, records[0].work_date.year, records[0].work_date.month)),
                ),
                (wfh_used_before or {}).get(
                    records[0].employee_id,
                    preview.wfh_used_before.get((records[0].employee_id, records[0].work_date.year, records[0].work_date.month)),
                ),
                (employee_policies or {}).get(records[0].employee_id) or (
                    self.database.employee_policy(
                        records[0].employee_id, records[0].work_date.year, records[0].work_date.month,
                    ) if self.database else None
                ),
            )
            for records in grouped.values()
        )
        return CalculationResult(preview, summaries)

    def export_all(self, result: CalculationResult, output_dir: str | Path) -> list[Path]:
        paths: list[Path] = []
        folder = Path(output_dir)
        for summary in result.summaries:
            name = f"MV_Timesheet_{summary.year}-{summary.month:02d}_{summary.employee_id}.xlsx"
            context = self.database.export_context(summary.employee_id, summary.year) if self.database else None
            output = self.exporter.export(summary, folder / name, context)
            paths.append(output)
            if self.database:
                self.database.record_export(
                    summary.employee_id, summary.year, summary.month, output, None,
                    list(self.exporter.REQUIRED_SHEETS),
                )
        return paths

    def export_pdfs(self, result: CalculationResult, output_dir: str | Path) -> list[Path]:
        paths: list[Path] = []
        folder = Path(output_dir)
        for summary in result.summaries:
            name = f"MV_Timesheet_{summary.year}-{summary.month:02d}_{summary.employee_id}.pdf"
            context = self.database.export_context(summary.employee_id, summary.year) if self.database else None
            output = self.pdf_exporter.export(summary, folder / name, context)
            paths.append(output)
            if self.database:
                self.database.record_export(
                    summary.employee_id, summary.year, summary.month, output, None,
                    ["Tổng quan kỳ công", "Chi tiết chấm công theo ngày"], "pdf",
                )
        return paths

    def export_company_report(self, year: int, month: int, output: str | Path) -> Path:
        if not self.database:
            raise ValueError("Báo cáo tổng hợp yêu cầu cơ sở dữ liệu")
        return self.company_report_exporter.export(
            self.database.company_report_data(year, month), output,
        )

