from __future__ import annotations

import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image, LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from timedesk.local_time import vietnam_now

from timedesk.domain import MonthlySummary


def report_asset(name: str) -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    return root / "assets" / name


class TimesheetPdfExporter:
    """Create a printable, standards-compliant PDF from calculated data."""

    STATUS_LABELS = {
        "work": "Đi làm", "wfh": "WFH", "leave": "Nghỉ phép",
        "unpaid": "Nghỉ không lương", "other": "Nghỉ khác",
        "holiday": "Ngày lễ hưởng lương", "paid_leave": "Nghỉ hưởng lương",
        "social_insurance": "Nghỉ hưởng BHXH",
    }

    def __init__(self) -> None:
        self._register_fonts()
        base = getSampleStyleSheet()
        self.styles = {
            "title": ParagraphStyle(
                "TitleMV", parent=base["Title"], fontName="TimeDesk-Bold", fontSize=16,
                leading=20, textColor=colors.HexColor("#24344D"), alignment=TA_RIGHT,
            ),
            "eyebrow": ParagraphStyle(
                "EyebrowMV", parent=base["Normal"], fontName="TimeDesk-Bold", fontSize=7.5,
                textColor=colors.HexColor("#4E60BC"), alignment=TA_RIGHT,
            ),
            "employee": ParagraphStyle(
                "EmployeeMV", parent=base["Heading2"], fontName="TimeDesk-Bold", fontSize=11,
                leading=14, textColor=colors.HexColor("#24344D"), spaceAfter=2,
            ),
            "muted": ParagraphStyle(
                "MutedMV", parent=base["Normal"], fontName="TimeDesk", fontSize=7.5,
                leading=10, textColor=colors.HexColor("#748198"),
            ),
            "kpi_label": ParagraphStyle(
                "KpiLabelMV", parent=base["Normal"], fontName="TimeDesk-Bold", fontSize=6.8,
                leading=9, textColor=colors.HexColor("#748198"),
            ),
            "kpi_value": ParagraphStyle(
                "KpiValueMV", parent=base["Normal"], fontName="TimeDesk-Bold", fontSize=12,
                leading=15, textColor=colors.HexColor("#24344D"),
            ),
            "cell": ParagraphStyle(
                "CellMV", parent=base["Normal"], fontName="TimeDesk", fontSize=6.3,
                leading=7.4, textColor=colors.HexColor("#33445E"), alignment=TA_LEFT,
            ),
            "cell_bold": ParagraphStyle(
                "CellBoldMV", parent=base["Normal"], fontName="TimeDesk-Bold", fontSize=6.4,
                leading=7.5, textColor=colors.HexColor("#526078"),
            ),
        }

    def export(
        self, summary: MonthlySummary, output_path: str | Path,
        context: dict | None = None,
    ) -> Path:
        destination = Path(output_path)
        if destination.exists():
            raise FileExistsError(f"File đã tồn tại: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        context = context or {}

        document = SimpleDocTemplate(
            str(destination), pagesize=A4, rightMargin=14 * mm, leftMargin=14 * mm,
            topMargin=8 * mm, bottomMargin=10 * mm,
            title=f"Bao cao cong {summary.month:02d}-{summary.year} - {summary.employee_id}",
            author="MetaVision TimeDesk",
        )
        story = [self._header(summary), Spacer(1, 2.5 * mm)]
        story.extend(self._employee_block(summary, context))
        story.append(Spacer(1, 2.5 * mm))
        story.append(self._kpi_table(summary))
        story.append(Spacer(1, 2 * mm))
        story.append(self._balance_line(summary))
        story.append(Spacer(1, 2.5 * mm))
        story.append(self._detail_table(summary))
        document.build(story, onFirstPage=self._footer, onLaterPages=self._footer)
        return destination

    def _header(self, summary: MonthlySummary) -> Table:
        logo = Image(str(report_asset("metavision-logo-restored.png")))
        ratio = logo.imageWidth / logo.imageHeight
        logo.drawHeight = 13 * mm
        logo.drawWidth = logo.drawHeight * ratio
        title = [
            Paragraph("METAVISION TIMEDESK", self.styles["eyebrow"]),
            Paragraph(f"BÁO CÁO CÔNG THÁNG {summary.month:02d}/{summary.year}", self.styles["title"]),
        ]
        table = Table([[logo, title]], colWidths=[72 * mm, 95 * mm])
        table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (1, 0), (1, 0), "RIGHT"),
            ("LINEBELOW", (0, 0), (-1, -1), 0.6, colors.HexColor("#DDE3EC")),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        return table

    def _employee_block(self, summary: MonthlySummary, context: dict) -> list:
        employee = context.get("employee", {})
        profile = " · ".join(
            str(value) for value in (employee.get("job_title"), employee.get("department")) if value
        ) or "Hồ sơ nhân viên chưa bổ sung"
        return [
            Paragraph(f"{escape(summary.employee_name)} · {escape(summary.employee_id)}", self.styles["employee"]),
            Paragraph(escape(profile), self.styles["muted"]),
        ]

    def _kpi_table(self, summary: MonthlySummary) -> Table:
        values = (
            ("CÔNG CHUẨN", self._decimal(summary.standard_days)),
            ("CÔNG THỰC TẾ", self._decimal(summary.actual_days)),
            ("CÔNG CHỐT", self._decimal(summary.finalized_days)),
            ("THƯỞNG CHUYÊN CẦN", f"{summary.attendance_bonus:,.0f} đ".replace(",", ".")),
        )
        cells = [[
            Paragraph(label, self.styles["kpi_label"]),
            Spacer(1, 2),
            Paragraph(value, self.styles["kpi_value"]),
        ] for label, value in values]
        table = Table([cells], colWidths=[42 * mm] * 4)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F7F8FA")),
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#DDE3EC")),
            ("INNERGRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#DDE3EC")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 9),
            ("RIGHTPADDING", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        return table

    def _balance_line(self, summary: MonthlySummary) -> Paragraph:
        leave = "Chưa đủ dữ liệu" if summary.leave_remaining is None else self._decimal(summary.leave_remaining)
        wfh = "Chưa đủ dữ liệu" if summary.wfh_remaining is None else self._decimal(summary.wfh_remaining)
        value = (
            f"Đi muộn: <b>{summary.late_count} lần / {summary.late_minutes} phút</b>    ·    "
            f"Về sớm: <b>{summary.early_minutes} phút</b>    ·    "
            f"Khấu trừ: <b>{self._decimal(summary.attendance_deduction)} công</b>    ·    "
            f"Phép còn: <b>{leave}</b>    ·    WFH còn: <b>{wfh}</b>"
        )
        return Paragraph(value, self.styles["muted"])

    def _detail_table(self, summary: MonthlySummary) -> LongTable:
        headers = ("Ngày", "Vào", "Ra", "Giờ công", "Công", "Muộn", "Sớm", "Trạng thái")
        rows = [[Paragraph(value, self.styles["cell_bold"]) for value in headers]]
        for result in summary.day_results:
            issue_text = "; ".join(issue.message for issue in result.issues)
            status = self.STATUS_LABELS.get(result.status.value, result.status.value)
            if result.note:
                status = result.note
            if (
                result.status.value == "work" and not result.record.check_in
                and not result.record.check_out and result.credited_days == 0 and not issue_text
            ):
                status = "—"
            if issue_text:
                status = f"Cần xử lý: {issue_text}"
            values = (
                result.record.work_date.strftime("%d/%m/%Y"),
                result.record.check_in.strftime("%H:%M") if result.record.check_in else "—",
                result.record.check_out.strftime("%H:%M") if result.record.check_out else "—",
                f"{result.worked_minutes / 60:.2f}", self._decimal(result.credited_days),
                str(result.late_minutes), str(result.early_minutes), status,
            )
            rows.append([Paragraph(escape(value), self.styles["cell"]) for value in values])
        table = LongTable(
            rows, repeatRows=1,
            colWidths=[23 * mm, 14 * mm, 14 * mm, 18 * mm, 18 * mm, 14 * mm, 14 * mm, 53 * mm],
        )
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF1F6")),
            ("LINEBELOW", (0, 0), (-1, -1), 0.35, colors.HexColor("#E1E5EB")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 5.1),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5.1),
        ]
        for row in range(2, len(rows), 2):
            style.append(("BACKGROUND", (0, row), (-1, row), colors.HexColor("#FAFBFC")))
        table.setStyle(TableStyle(style))
        return table

    def _footer(self, canvas, document) -> None:
        canvas.saveState()
        canvas.setFont("TimeDesk", 6.8)
        canvas.setFillColor(colors.HexColor("#8A96A8"))
        canvas.drawString(14 * mm, 5 * mm, "MetaVision TimeDesk · Báo cáo được tạo từ dữ liệu cục bộ")
        canvas.drawRightString(
            A4[0] - 14 * mm, 5 * mm,
            f"Trang {document.page} · {vietnam_now():%d/%m/%Y %H:%M} · UTC+7",
        )
        canvas.restoreState()

    @staticmethod
    def _decimal(value: Decimal) -> str:
        return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}"

    @staticmethod
    def _register_fonts() -> None:
        if "TimeDesk" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("TimeDesk", str(report_asset("DejaVuSans.ttf"))))
            pdfmetrics.registerFont(TTFont("TimeDesk-Bold", str(report_asset("DejaVuSans-Bold.ttf"))))
