from __future__ import annotations

import json
import sys
from calendar import monthcalendar, monthrange
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from PySide6.QtCore import QDate, QLocale, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QFileDialog, QFormLayout, QFrame, QGridLayout,
    QGraphicsDropShadowEffect, QHBoxLayout, QHeaderView, QLabel, QListWidget, QListWidgetItem, QMainWindow,
    QDoubleSpinBox, QLineEdit, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QTabWidget,
    QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)

from timedesk.domain import Adjustment, CompanyCalendar, WorkStatus
from timedesk.excel import MasterDataImporter
from timedesk.local_time import format_vietnam_datetime, vietnam_today
from timedesk.services import CalculationResult, TimesheetService
from timedesk.storage import Database, default_database_path


NAV_ITEMS = (
    ("overview.svg", "Tổng quan"), ("import.svg", "Nhập Excel"), ("employees.svg", "Nhân viên"),
    ("calendar.svg", "Lịch công"),
    ("review.svg", "Kiểm tra & Đối soát"), ("export.svg", "Xuất báo cáo"), ("settings.svg", "Cài đặt"),
)

# Fixed-date holidays; lunar and annually announced days are supplied by the
# company calendar so the app never guesses an incorrect day off.
FIXED_HOLIDAYS_2026 = {
    date(2026, 1, 1): "Tết Dương lịch",
    date(2026, 4, 30): "Ngày Giải phóng miền Nam",
    date(2026, 5, 1): "Ngày Quốc tế Lao động",
    date(2026, 9, 2): "Quốc khánh",
    date(2026, 11, 24): "Ngày Văn hóa Việt Nam",
}

HOLIDAY_POLICIES_2026 = (
    ("Tết Dương lịch", "01 ngày", "01/01/2026", "Đã áp dụng"),
    ("Tết Nguyên đán", "05 ngày", "Theo quyết định hằng năm", "Cần cấu hình"),
    ("Giỗ Tổ Hùng Vương", "01 ngày", "10/03 Âm lịch", "Cần cấu hình"),
    ("Ngày Chiến thắng", "01 ngày", "30/04/2026", "Đã áp dụng"),
    ("Quốc tế Lao động", "01 ngày", "01/05/2026", "Đã áp dụng"),
    ("Ngày Quốc khánh", "02 ngày", "02/09 + 01 ngày liền kề", "Cần cấu hình"),
    ("Ngày Văn hóa Việt Nam", "01 ngày", "24/11/2026", "Đã áp dụng"),
)


def asset_path(name: str) -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    return root / "assets" / name


def label(text: str, role: str = "body") -> QLabel:
    widget = QLabel(text)
    widget.setProperty("role", role)
    widget.setWordWrap(True)
    return widget


def button(text: str, role: str = "secondary") -> QPushButton:
    widget = QPushButton(text)
    widget.setProperty("role", role)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


def configure_date_input(widget: QDateEdit) -> None:
    """Keep date fields and their popup calendar independent of OS dark mode."""
    widget.setLocale(QLocale(QLocale.Language.Vietnamese, QLocale.Country.Vietnam))
    widget.setCalendarPopup(True)
    widget.setDisplayFormat("dd/MM/yyyy")
    widget.calendarWidget().setFirstDayOfWeek(Qt.DayOfWeek.Monday)


def decimal_text(value: object, empty: str = "—") -> str:
    """Render business figures consistently without reducing engine precision."""
    if value is None or value == "":
        return empty
    try:
        number = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return str(value)
    return f"{number:.2f}"


def card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setProperty("card", True)
    shadow = QGraphicsDropShadowEffect(frame)
    shadow.setBlurRadius(16)
    shadow.setOffset(0, 2)
    shadow.setColor(QColor(24, 39, 75, 18))
    frame.setGraphicsEffect(shadow)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(12)
    return frame, layout


class FileDropZone(QFrame):
    file_dropped = Signal(str)

    def __init__(self) -> None:
        super().__init__(objectName="dropZone")
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        urls = event.mimeData().urls()
        if urls and urls[0].isLocalFile():
            self.file_dropped.emit(urls[0].toLocalFile())
            event.acceptProposedAction()


class CalendarCell(QFrame):
    clicked = Signal()

    def mousePressEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class PopupDialog(QDialog):
    """Branded modal used for success, warning, error and information states."""

    VARIANTS = {
        "success": ("✓", "#58AD98", "#EAF8F4"),
        "warning": ("!", "#D59659", "#FFF4E8"),
        "error": ("×", "#D97589", "#FCECEF"),
        "info": ("i", "#6D78D2", "#EEF0FC"),
    }

    def __init__(self, parent: QWidget, title: str, message: str, variant: str = "info", details: str = "") -> None:
        super().__init__(parent)
        self.setObjectName("popupOverlay")
        symbol, accent, tint = self.VARIANTS.get(variant, self.VARIANTS["info"])
        self.setModal(True)
        self.setWindowTitle(title)
        self.setWindowIcon(QIcon(str(asset_path("metavision-app-icon.png"))))
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(448)

        shell = QVBoxLayout(self)
        shell.setContentsMargins(18, 18, 18, 18)
        panel = QFrame(objectName="popupCard")
        panel.setProperty("variant", variant)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(24, 22, 24, 22)
        panel_layout.setSpacing(16)

        header = QHBoxLayout()
        icon = QLabel(symbol, objectName="popupIcon")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setFixedSize(42, 42)
        icon.setStyleSheet(
            f"color:{accent};background:{tint};border:1px solid {accent};border-radius:21px;"
            "font-size:20px;font-weight:800;"
        )
        header.addWidget(icon, alignment=Qt.AlignmentFlag.AlignTop)
        copy = QVBoxLayout()
        copy.setSpacing(5)
        copy.addWidget(label(title, "popupTitle"))
        copy.addWidget(label(message, "popupMessage"))
        header.addLayout(copy, 1)
        close = button("×", "popupClose")
        close.setFixedSize(32, 32)
        close.clicked.connect(self.accept)
        header.addWidget(close, alignment=Qt.AlignmentFlag.AlignTop)
        panel_layout.addLayout(header)

        if details:
            detail = label(details, "popupDetails")
            detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            panel_layout.addWidget(detail)

        confirm = button("Đã hiểu", "primary")
        confirm.setFixedHeight(42)
        confirm.clicked.connect(self.accept)
        panel_layout.addWidget(confirm)
        shell.addWidget(panel)


def show_popup(parent: QWidget, title: str, message: str, variant: str = "info", details: str = "") -> None:
    PopupDialog(parent, title, message, variant, details).exec()


class RequestDialog(QDialog):
    TYPES = (
        ("Nghỉ phép", "annual_leave", "company"), ("WFH", "wfh", "company"),
        ("Việc riêng hưởng lương", "paid_personal", "company"),
        ("Bản thân kết hôn", "marriage", "company"),
        ("Con kết hôn", "child_marriage", "company"), ("Tang gia", "bereavement", "company"),
        ("Nghỉ ốm", "sick", "social_insurance"),
        ("Chăm con ốm", "child_sick", "social_insurance"),
        ("Thai sản", "maternity", "social_insurance"),
        ("Khám thai", "prenatal", "social_insurance"),
        ("Nghỉ không lương", "unpaid", "unpaid"),
        ("Lao động nữ về từ 15:30", "female_early_leave", "company"),
        ("Phúc lợi công ty", "company_welfare", "company"),
    )

    def __init__(self, parent: QWidget, employee_name: str) -> None:
        super().__init__(parent)
        self.setObjectName("formDialog")
        self.setWindowTitle("Tạo đơn nhân sự")
        self.setWindowIcon(QIcon(str(asset_path("metavision-app-icon.png"))))
        self.setModal(True)
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)
        layout.addWidget(label("Tạo đơn & quyền lợi", "popupTitle"))
        layout.addWidget(label(employee_name, "sectionSubtitle"))
        form = QFormLayout()
        self.request_type = QComboBox()
        for text, value, source in self.TYPES:
            self.request_type.addItem(text, (value, source))
        self.start_date = QDateEdit(QDate.currentDate())
        configure_date_input(self.start_date)
        self.end_date = QDateEdit(QDate.currentDate())
        configure_date_input(self.end_date)
        self.duration = QComboBox()
        self.duration.addItem("Cả ngày · 1,00", ("1", "full"))
        self.duration.addItem("Buổi sáng · 0,50", ("0.5", "morning"))
        self.duration.addItem("Buổi chiều · 0,50", ("0.5", "afternoon"))
        self.reason = QTextEdit()
        self.reason.setFixedHeight(72)
        self.reason.setPlaceholderText("Lý do hoặc ghi chú nghiệp vụ")
        self.planned_work = QTextEdit()
        self.planned_work.setFixedHeight(64)
        self.planned_work.setPlaceholderText("Kế hoạch công việc (bắt buộc khi WFH)")
        self.completed_work = QTextEdit()
        self.completed_work.setFixedHeight(64)
        self.completed_work.setPlaceholderText("Kết quả công việc cuối ngày WFH")
        self.evidence_paths: list[str] = []
        evidence_row = QHBoxLayout()
        self.evidence_label = QLineEdit()
        self.evidence_label.setReadOnly(True)
        self.evidence_label.setPlaceholderText("Ảnh check-in/check-out hoặc giấy tờ")
        choose_evidence = button("Chọn file", "secondary")
        choose_evidence.clicked.connect(self._choose_evidence)
        evidence_row.addWidget(self.evidence_label, 1)
        evidence_row.addWidget(choose_evidence)
        form.addRow("Loại đơn", self.request_type)
        form.addRow("Từ ngày", self.start_date)
        form.addRow("Đến ngày", self.end_date)
        form.addRow("Thời lượng", self.duration)
        form.addRow("Lý do", self.reason)
        form.addRow("Kế hoạch WFH", self.planned_work)
        form.addRow("Kết quả WFH", self.completed_work)
        form.addRow("Minh chứng", evidence_row)
        layout.addLayout(form)
        actions = QHBoxLayout()
        cancel = button("Hủy", "secondary")
        cancel.clicked.connect(self.reject)
        submit = button("Gửi duyệt", "primary")
        submit.clicked.connect(self.accept)
        actions.addStretch()
        actions.addWidget(cancel)
        actions.addWidget(submit)
        layout.addLayout(actions)

    def values(self) -> dict[str, object]:
        request_type, paid_source = self.request_type.currentData()
        fraction, period = self.duration.currentData()
        return {
            "request_type": request_type,
            "paid_source": paid_source,
            "start_date": self.start_date.date().toPython(),
            "end_date": self.end_date.date().toPython(),
            "fraction": Decimal(fraction),
            "period": period,
            "reason": self.reason.toPlainText().strip(),
            "planned_work": self.planned_work.toPlainText().strip(),
            "completed_work": self.completed_work.toPlainText().strip(),
            "sensitive": request_type in {"sick", "child_sick", "maternity", "prenatal"},
            "evidence_paths": list(self.evidence_paths),
        }

    def _choose_evidence(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Chọn minh chứng", "", "Tệp minh chứng (*.png *.jpg *.jpeg *.pdf);;Tất cả (*.*)",
        )
        if paths:
            self.evidence_paths = paths
            self.evidence_label.setText(f"{len(paths)} tệp đã chọn")


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MetaVision TimeDesk — Công cụ tính công")
        self.resize(1440, 900)
        self.setMinimumSize(1180, 720)
        self.setWindowIcon(QIcon(str(asset_path("metavision-app-icon.png"))))
        self.database = Database(default_database_path())
        self._seed_bundled_master_data()
        self.service = TimesheetService(self.database)
        self.master_importer = MasterDataImporter()
        self.source_path: Path | None = None
        self.result: CalculationResult | None = None
        self.company_holidays = dict(FIXED_HOLIDAYS_2026)
        self.company_holidays.update(self.database.company_holidays(2026))
        today = vietnam_today()
        self.selected_year: int | None = None
        self.selected_month: int | None = None
        self.calendar_year = today.year
        self.calendar_month = today.month
        self.selected_calendar_date: date | None = None
        self.calendar_notes: dict[date, str] = {}
        self.calendar_durations: dict[date, str] = {}
        self.calendar_cells: dict[date, CalendarCell] = {}
        # Calendar states are populated only from imported/calculated data or
        # persisted adjustments. Never seed production UI with demo records.
        self.calendar_statuses: dict[date, tuple[str, str]] = {}
        self._page_scrolls: list[QScrollArea] = []
        self._period_badges: list[QLabel] = []
        self._build_ui()
        icons = {
            "__CHEVRON_DOWN__": "chevron-down.svg",
            "__CHEVRON_LEFT__": "chevron-left.svg",
            "__CHEVRON_RIGHT__": "chevron-right.svg",
        }
        stylesheet = ENTERPRISE_STYLE
        for placeholder, filename in icons.items():
            stylesheet = stylesheet.replace(
                placeholder, str(asset_path(f"icons/{filename}")).replace("\\", "/"),
            )
        self.setStyleSheet(stylesheet)
        self._refresh_employees()

    def _seed_bundled_master_data(self) -> None:
        source = asset_path("master-data.json")
        if not source.is_file():
            return
        raw_profiles = json.loads(source.read_text(encoding="utf-8"))
        profiles = []
        for raw in raw_profiles:
            profile = dict(raw)
            for key in ("company_start_date", "contract_start_date", "childcare_from", "childcare_to"):
                if profile.get(key):
                    profile[key] = date.fromisoformat(profile[key])
            profile["employment_status"] = "active"
            profiles.append(profile)
        self.database.save_master_profiles(profiles, source, "system-bootstrap")

    def _build_ui(self) -> None:
        root = QWidget(objectName="root")
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        shell.addWidget(self._sidebar())
        self.stack = QStackedWidget(objectName="contentStack")
        self.stack.addWidget(self._dashboard())
        self.stack.addWidget(self._import_screen())
        self.stack.addWidget(self._employees_screen())
        self.stack.addWidget(self._calendar_screen())
        self.stack.addWidget(self._reconciliation_screen())
        self.stack.addWidget(self._export_screen())
        self.stack.addWidget(self._settings_screen())
        shell.addWidget(self.stack, 1)
        self.setCentralWidget(root)

    def _sidebar(self) -> QWidget:
        sidebar = QFrame(objectName="sidebar")
        sidebar.setFixedWidth(270)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(16)
        brand = QFrame(objectName="brandPanel")
        brand_layout = QVBoxLayout(brand)
        brand_layout.setContentsMargins(14, 12, 14, 12)
        brand_layout.setSpacing(6)
        mark = QLabel(objectName="companyLogo")
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setPixmap(QPixmap(str(asset_path("metavision-logo-restored.png"))).scaled(
            196, 74, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
        ))
        brand_layout.addWidget(mark)
        product_row = QHBoxLayout()
        product_row.addWidget(label("TIMEDESK", "productBadge"))
        product_row.addStretch()
        product_row.addWidget(label("HR WORKSPACE", "productMeta"))
        brand_layout.addLayout(product_row)
        layout.addWidget(brand)
        layout.addWidget(label("KHÔNG GIAN LÀM VIỆC", "sideCaption"))
        self.navigation = QListWidget(objectName="navigation")
        self.navigation.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.navigation.setSpacing(4)
        self.navigation.setIconSize(QSize(20, 20))
        for icon_name, text in NAV_ITEMS:
            item = QListWidgetItem(QIcon(str(asset_path(f"icons/{icon_name}"))), f"  {text}")
            item.setSizeHint(QSize(210, 48))
            self.navigation.addItem(item)
        self.navigation.setCurrentRow(0)
        self.navigation.currentRowChanged.connect(self._navigate)
        layout.addWidget(self.navigation, 1)
        user_card = QFrame(objectName="userCard")
        user = QHBoxLayout(user_card)
        user.setContentsMargins(10, 9, 10, 9)
        user.setSpacing(10)
        avatar = QLabel("HR", objectName="avatar")
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setFixedSize(38, 38)
        user.addWidget(avatar)
        user_text = QVBoxLayout()
        user_text.setSpacing(1)
        user_text.addWidget(label("Phòng Nhân sự", "sideUser"))
        user_text.addWidget(label("Máy cục bộ", "sideMuted"))
        user.addLayout(user_text, 1)
        layout.addWidget(user_card)
        return sidebar

    def _scroll_page(self, title: str, subtitle: str, eyebrow: str) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget(objectName="page")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._page_scrolls.append(scroll)
        content = QWidget(objectName="pageContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(34, 28, 34, 34)
        layout.setSpacing(20)
        header = QHBoxLayout()
        heading_group = QVBoxLayout()
        heading_group.setSpacing(4)
        heading_group.addWidget(label(eyebrow.upper(), "eyebrow"))
        heading_group.addWidget(label(title, "pageTitle"))
        heading_group.addWidget(label(subtitle, "pageSubtitle"))
        header.addLayout(heading_group, 1)
        period = QLabel("CHƯA CHỌN KỲ", objectName="periodBadge")
        period.setAlignment(Qt.AlignmentFlag.AlignCenter)
        period.setFixedSize(150, 38)
        self._period_badges.append(period)
        header.addWidget(period, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        return page, layout

    def _stat_card(self, title: str, value: str, note: str, color: str, tone: str) -> tuple[QFrame, QLabel]:
        frame, layout = card()
        frame.setProperty("stat", True)
        frame.setProperty("tone", tone)
        top = QHBoxLayout()
        top.addWidget(label(title, "statTitle"), 1)
        dot = QLabel("●")
        dot.setStyleSheet(f"color:{color};font-size:16px;background:transparent;")
        top.addWidget(dot)
        layout.addLayout(top)
        value_label = label(value, "statValue")
        layout.addWidget(value_label)
        layout.addWidget(label(note, "statNote"))
        return frame, value_label

    def _dashboard(self) -> QWidget:
        page, layout = self._scroll_page(
            "Tổng quan kỳ công", "Theo dõi toàn bộ quy trình tính công tại một nơi.", "TimeDesk workspace",
        )
        hero = QFrame(objectName="hero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(26, 22, 26, 22)
        hero_layout.setSpacing(24)
        hero_copy = QVBoxLayout()
        hero_copy.setSpacing(7)
        status_row = QHBoxLayout()
        status = QLabel("●  ĐANG CHUẨN BỊ", objectName="heroStatus")
        status.setFixedHeight(28)
        status_row.addWidget(status)
        status_row.addStretch()
        hero_copy.addLayout(status_row)
        self.hero_period_title = label("Chưa chọn kỳ công", "heroTitle")
        hero_copy.addWidget(self.hero_period_title)
        hero_copy.addWidget(label(
            "Nhập file Excel để TimeDesk kiểm tra, đối soát và xuất báo cáo 2 sheet dễ đọc.", "heroText",
        ))
        progress = QHBoxLayout()
        progress.setSpacing(0)
        for index, (number, title) in enumerate((("1", "Nhập dữ liệu"), ("2", "Đối soát"), ("3", "Chốt & xuất"))):
            step = QLabel(f"{number}   {title}", objectName="progressStep")
            step.setProperty("complete", index == 0)
            progress.addWidget(step)
            if index < 2:
                line = QFrame(objectName="progressLine")
                line.setFixedSize(34, 2)
                progress.addWidget(line)
        progress.addStretch()
        hero_copy.addSpacing(7)
        hero_copy.addLayout(progress)
        hero_layout.addLayout(hero_copy, 1)
        open_import = button("Nhập Excel  →", "hero")
        open_import.setFixedSize(148, 44)
        open_import.clicked.connect(lambda: self.navigation.setCurrentRow(1))
        hero_layout.addWidget(open_import, alignment=Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(hero)
        stats = QGridLayout()
        stats.setHorizontalSpacing(14)
        employees, self.stat_employees = self._stat_card("NHÂN VIÊN", "—", "Chưa có dữ liệu", "#6F7BD9", "periwinkle")
        records, self.stat_records = self._stat_card("BẢN GHI", "—", "Trong kỳ hiện tại", "#A78BFA", "lavender")
        issues, self.stat_issues = self._stat_card("CẦN XỬ LÝ", "—", "Ngoại lệ chưa xác nhận", "#E8A76C", "peach")
        days, self.stat_days = self._stat_card("CÔNG CHUẨN", "22", "Có thể điều chỉnh", "#58BFA7", "mint")
        for column, widget in enumerate((employees, records, issues, days)):
            stats.addWidget(widget, 0, column)
            stats.setColumnStretch(column, 1)
        layout.addLayout(stats)
        columns = QHBoxLayout()
        columns.setSpacing(16)
        workflow, workflow_layout = card()
        workflow_layout.addWidget(label("Quy trình tính công", "sectionTitle"))
        workflow_layout.addWidget(label("Ba bước rõ ràng, dữ liệu luôn có thể kiểm tra lại.", "sectionSubtitle"))
        for number, title, detail, row in (
            ("01", "Nhập dữ liệu chấm công", "Excel .xlsx · Giữ nguyên file nguồn", 1),
            ("02", "Kiểm tra và đối soát", "Thiếu giờ, trùng bản ghi và xung đột", 4),
            ("03", "Chốt kỳ và xuất báo cáo", "Excel 2 sheet · Không ghi đè", 5),
        ):
            item = QFrame(objectName="workflowItem")
            row_layout = QHBoxLayout(item)
            row_layout.setContentsMargins(12, 11, 10, 11)
            badge = QLabel(number, objectName="numberBadge")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFixedSize(34, 34)
            row_layout.addWidget(badge)
            copy = QVBoxLayout()
            copy.setSpacing(1)
            copy.addWidget(label(title, "itemTitle"))
            copy.addWidget(label(detail, "itemNote"))
            row_layout.addLayout(copy, 1)
            go = button("›", "icon")
            go.setFixedSize(34, 34)
            go.clicked.connect(lambda _checked=False, target=row: self.navigation.setCurrentRow(target))
            row_layout.addWidget(go)
            workflow_layout.addWidget(item)
        columns.addWidget(workflow, 3)
        policy, policy_layout = card()
        policy.setObjectName("policyCard")
        policy_header = QHBoxLayout()
        company_mark = QLabel()
        company_mark.setPixmap(QPixmap(str(asset_path("metavision-logo-restored.png"))).scaled(
            76, 34, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
        ))
        policy_header.addWidget(company_mark)
        policy_copy = QVBoxLayout()
        policy_copy.setSpacing(2)
        policy_copy.addWidget(label("CHÍNH SÁCH META VISION", "policyEyebrow"))
        policy_copy.addWidget(label("Quyền lợi tích lũy", "policyTitle"))
        policy_header.addLayout(policy_copy, 1)
        policy_layout.addLayout(policy_header)
        policy_layout.addWidget(label(
            "Phép được tích lũy theo hợp đồng; WFH áp dụng hạn mức năm và giới hạn tháng.", "policyText",
        ))
        for title, accrual, cap, tone in (
            ("Nghỉ phép", "+1 ngày / tháng", "Tối đa 12 ngày / năm", "leave"),
            ("Làm việc tại nhà", "≤ 3 ngày / tháng", "Tối đa 12 ngày / năm", "wfh"),
        ):
            quota = QFrame(objectName="quotaRow")
            quota.setProperty("tone", tone)
            quota_layout = QHBoxLayout(quota)
            quota_layout.setContentsMargins(13, 11, 13, 11)
            quota_copy = QVBoxLayout()
            quota_copy.setSpacing(2)
            quota_copy.addWidget(label(title, "itemTitle"))
            quota_copy.addWidget(label(cap, "itemNote"))
            quota_layout.addLayout(quota_copy, 1)
            accrual_badge = QLabel(accrual, objectName="quotaBadge")
            accrual_badge.setProperty("tone", tone)
            quota_layout.addWidget(accrual_badge)
            policy_layout.addWidget(quota)
        policy_layout.addStretch()
        policy_layout.addWidget(label("Vượt số dư hiện có sẽ không được tính công.", "policyFootnote"))
        columns.addWidget(policy, 2)
        layout.addLayout(columns)
        return page

    def _import_screen(self) -> QWidget:
        page, layout = self._scroll_page(
            "Nhập dữ liệu chấm công", "Đọc trực tiếp Excel, xem trước và kiểm tra trước khi tính.", "Bước 1 / 3",
        )
        period_card, period_layout = card()
        period_header = QHBoxLayout()
        period_copy = QVBoxLayout()
        period_copy.setSpacing(3)
        period_copy.addWidget(label("Chọn kỳ công trước khi nhập file", "sectionTitle"))
        self.period_helper = label(
            "Tháng và năm được dùng để kiểm tra file, tính công chuẩn và lưu dữ liệu đúng kỳ.",
            "sectionSubtitle",
        )
        period_copy.addWidget(self.period_helper)
        period_header.addLayout(period_copy, 1)
        selector = QHBoxLayout()
        selector.setSpacing(10)
        self.period_month = QComboBox()
        self.period_month.setObjectName("periodSelect")
        self.period_month.setMinimumWidth(150)
        self.period_month.addItem("Chọn tháng", None)
        for month in range(1, 13):
            self.period_month.addItem(f"Tháng {month:02d}", month)
        self.period_year = QComboBox()
        self.period_year.setObjectName("periodSelect")
        self.period_year.setMinimumWidth(130)
        self.period_year.addItem("Chọn năm", None)
        current_year = vietnam_today().year
        for year in range(current_year - 6, current_year + 6):
            self.period_year.addItem(str(year), year)
        self.period_month.currentIndexChanged.connect(self._period_selection_changed)
        self.period_year.currentIndexChanged.connect(self._period_selection_changed)
        selector.addWidget(self.period_month)
        selector.addWidget(self.period_year)
        period_header.addLayout(selector)
        period_layout.addLayout(period_header)
        layout.addWidget(period_card)

        drop = FileDropZone()
        drop.file_dropped.connect(self._set_source_path)
        drop_layout = QVBoxLayout(drop)
        drop_layout.setContentsMargins(28, 28, 28, 28)
        drop_layout.setSpacing(8)
        cloud = QLabel("⇩", objectName="dropIcon")
        cloud.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(cloud, alignment=Qt.AlignmentFlag.AlignCenter)
        title = label("Kéo thả file Excel vào đây", "dropTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(title)
        hint = label("Hỗ trợ .xlsx · Một hoặc nhiều nhân viên · File nguồn không bị thay đổi", "dropHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(hint)
        self.choose_source_button = button("Chọn file từ máy", "primary")
        self.choose_source_button.setFixedWidth(168)
        self.choose_source_button.setEnabled(False)
        self.choose_source_button.clicked.connect(self._choose_source)
        drop_layout.addWidget(self.choose_source_button, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(drop)
        controls = QHBoxLayout()
        file_card, file_layout = card()
        file_layout.addWidget(label("FILE ĐANG CHỌN", "fieldLabel"))
        self.source_label = label("Chưa có file nào", "fileName")
        file_layout.addWidget(self.source_label)
        file_layout.addWidget(label("Dữ liệu chỉ được đọc và lưu cục bộ.", "fieldHint"))
        controls.addWidget(file_card, 2)
        rule_card, rule_layout = card()
        rule_layout.addWidget(label("CẤU HÌNH KỲ CÔNG", "fieldLabel"))
        rule_row = QHBoxLayout()
        rule_row.addWidget(label("Số ngày công chuẩn"))
        self.standard_days = QSpinBox()
        self.standard_days.setRange(1, 31)
        self.standard_days.setValue(1)
        self.standard_days.setEnabled(False)
        rule_row.addWidget(self.standard_days)
        rule_layout.addLayout(rule_row)
        self.calculate_button = button("Kiểm tra & tính công", "primary")
        self.calculate_button.setEnabled(False)
        self.calculate_button.clicked.connect(self._calculate)
        rule_layout.addWidget(self.calculate_button)
        controls.addWidget(rule_card, 1)
        layout.addLayout(controls)
        preview, preview_layout = card()
        preview_header = QHBoxLayout()
        preview_header.addWidget(label("Xem trước dữ liệu", "sectionTitle"), 1)
        self.preview_count = QLabel("0 bản ghi", objectName="softBadge")
        preview_header.addWidget(self.preview_count)
        preview_layout.addLayout(preview_header)
        self.preview_table = self._table(6, ("Mã NV", "Họ và tên", "Ngày", "Thứ", "Giờ vào", "Giờ ra"))
        self.preview_table.setMinimumHeight(300)
        preview_layout.addWidget(self.preview_table)
        layout.addWidget(preview)
        return page

    def _employees_screen(self) -> QWidget:
        page, layout = self._scroll_page(
            "Nhân viên", "Hồ sơ, công theo tháng, phép/WFH, quyền lợi và lịch sử trên một màn hình.",
            "Hồ sơ nhân sự",
        )
        toolbar = QHBoxLayout()
        self.employee_count_badge = QLabel("0 nhân viên", objectName="softBadge")
        toolbar.addWidget(self.employee_count_badge)
        toolbar.addStretch()
        import_master = button("Nhập master data", "secondary")
        import_master.clicked.connect(self._import_master_data)
        toolbar.addWidget(import_master)
        new_request = button("+  Tạo đơn", "primary")
        new_request.clicked.connect(self._create_hr_request)
        toolbar.addWidget(new_request)
        layout.addLayout(toolbar)

        split = QHBoxLayout()
        split.setSpacing(16)
        directory, directory_layout = card()
        directory.setMinimumWidth(500)
        directory.setMaximumWidth(620)
        directory_layout.addWidget(label("Danh sách nhân viên", "sectionTitle"))
        self.employee_search = QLineEdit()
        self.employee_search.setPlaceholderText("Tìm mã hoặc họ tên")
        self.employee_search.textChanged.connect(self._refresh_employees)
        directory_layout.addWidget(self.employee_search)
        self.employee_table = self._table(4, ("Mã NV", "Họ và tên", "Phòng ban", "Trạng thái"))
        self.employee_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.employee_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.employee_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.employee_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.employee_table.setMinimumHeight(520)
        self.employee_table.currentCellChanged.connect(self._employee_selected)
        directory_layout.addWidget(self.employee_table)
        split.addWidget(directory)

        detail, detail_layout = card()
        profile_header = QHBoxLayout()
        self.employee_profile_avatar = QLabel("—", objectName="employeeAvatarLarge")
        self.employee_profile_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.employee_profile_avatar.setFixedSize(52, 52)
        profile_header.addWidget(self.employee_profile_avatar)
        profile_copy = QVBoxLayout()
        self.employee_name = label("Chọn một nhân viên", "sectionTitle")
        self.employee_meta = label("Master data sẽ được quản lý độc lập với dữ liệu chấm công.", "sectionSubtitle")
        profile_copy.addWidget(self.employee_name)
        profile_copy.addWidget(self.employee_meta)
        profile_header.addLayout(profile_copy, 1)
        year_box = QFrame(objectName="employeeYearBox")
        year_layout = QHBoxLayout(year_box)
        year_layout.setContentsMargins(10, 6, 8, 6)
        year_layout.setSpacing(8)
        year_layout.addWidget(label("NĂM DỮ LIỆU", "fieldLabel"))
        self.employee_year = QSpinBox()
        self.employee_year.setRange(2000, 2200)
        self.employee_year.setValue(2026)
        self.employee_year.setFixedWidth(104)
        self.employee_year.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.employee_year.valueChanged.connect(self._refresh_employee_detail)
        year_layout.addWidget(self.employee_year)
        profile_header.addWidget(year_box)
        detail_layout.addLayout(profile_header)

        metric_row = QHBoxLayout()
        metric_row.setSpacing(10)
        self.employee_metric_values: dict[str, QLabel] = {}
        for key, title, tone in (
            ("finalized", "Công chốt gần nhất", "periwinkle"),
            ("leave", "Phép còn", "mint"),
            ("wfh", "WFH còn", "lavender"),
            ("pending", "Đơn đã ghi nhận", "peach"),
        ):
            metric = QFrame(objectName="employeeMetric")
            metric.setProperty("tone", tone)
            metric_layout = QVBoxLayout(metric)
            metric_layout.setContentsMargins(13, 10, 13, 10)
            metric_layout.setSpacing(3)
            metric_layout.addWidget(label(title.upper(), "employeeMetricLabel"))
            value = label("—", "employeeMetricValue")
            self.employee_metric_values[key] = value
            metric_layout.addWidget(value)
            metric_row.addWidget(metric, 1)
        detail_layout.addLayout(metric_row)

        self.employee_tabs = QTabWidget(objectName="settingsTabs")
        overview = QWidget()
        overview_layout = QGridLayout(overview)
        overview_layout.setContentsMargins(20, 20, 20, 20)
        overview_layout.setHorizontalSpacing(12)
        overview_layout.setVerticalSpacing(12)
        self.profile_values: dict[str, QLabel] = {}
        for index, (key, title) in enumerate((
            ("employee_id", "Mã chấm công"), ("gender", "Giới tính"),
            ("company_start_date", "Ngày vào công ty"), ("contract_start_date", "Ngày ký hợp đồng"),
            ("department", "Phòng ban"), ("job_title", "Chức vụ"),
            ("employment_status", "Trạng thái"), ("standard", "Công chuẩn hiện tại"),
        )):
            field = QFrame(objectName="profileField")
            field_layout = QVBoxLayout(field)
            field_layout.setContentsMargins(14, 11, 14, 11)
            field_layout.setSpacing(4)
            field_layout.addWidget(label(title.upper(), "fieldLabel"))
            value = label("—", "itemTitle")
            self.profile_values[key] = value
            field_layout.addWidget(value)
            overview_layout.addWidget(field, index // 2, index % 2)
        self.employee_tabs.addTab(overview, "Tổng quan")

        attendance = QWidget()
        attendance_layout = QVBoxLayout(attendance)
        attendance_layout.setContentsMargins(18, 18, 18, 18)
        self.employee_month_table = self._table(7, (
            "Tháng", "Công thực tế", "Công chốt", "Khấu trừ", "Lần muộn", "Phép", "WFH",
        ))
        attendance_layout.addWidget(self.employee_month_table)
        self.employee_tabs.addTab(attendance, "Chấm công")

        benefits = QWidget()
        benefits_layout = QVBoxLayout(benefits)
        benefits_layout.setContentsMargins(18, 18, 18, 18)
        self.employee_balance_note = label("Chưa có dữ liệu tính công.", "sectionSubtitle")
        benefits_layout.addWidget(self.employee_balance_note)
        balance_editor = QFrame(objectName="profileField")
        balance_editor_layout = QHBoxLayout(balance_editor)
        balance_editor_layout.addWidget(label("SỐ DƯ ÁP DỤNG CHO NĂM", "fieldLabel"))
        self.leave_balance_input = QDoubleSpinBox()
        self.leave_balance_input.setRange(0, 999)
        self.leave_balance_input.setDecimals(2)
        self.leave_balance_input.setSuffix(" ngày phép")
        self.leave_balance_input.setMinimumWidth(145)
        balance_editor_layout.addWidget(self.leave_balance_input)
        self.wfh_balance_input = QDoubleSpinBox()
        self.wfh_balance_input.setRange(0, 999)
        self.wfh_balance_input.setDecimals(2)
        self.wfh_balance_input.setSuffix(" ngày WFH")
        self.wfh_balance_input.setMinimumWidth(145)
        balance_editor_layout.addWidget(self.wfh_balance_input)
        save_balance = button("Lưu số dư", "primary")
        save_balance.clicked.connect(self._save_employee_balances)
        balance_editor_layout.addWidget(save_balance)
        benefits_layout.addWidget(balance_editor)
        self.employee_request_table = self._table(7, (
            "ID", "Loại", "Từ ngày", "Đến ngày", "Thời lượng", "Trạng thái", "Ghi chú",
        ))
        self.employee_request_table.setColumnHidden(0, True)
        benefits_layout.addWidget(self.employee_request_table)
        benefits_layout.addWidget(label(
            "Đơn được chấp thuận và áp dụng ngay khi tạo; không có bước duyệt riêng.", "fieldHint",
        ))
        self.employee_tabs.addTab(benefits, "Phép && WFH")

        rights = QWidget()
        rights_layout = QVBoxLayout(rights)
        rights_layout.setContentsMargins(18, 18, 18, 18)
        rights_layout.addWidget(label(
            "Chế độ có hiệu lực theo thời gian; dữ liệu y tế nhạy cảm không hiển thị nội dung chi tiết.",
            "sectionSubtitle",
        ))
        self.employee_entitlement_table = self._table(4, ("Chế độ", "Từ ngày", "Đến ngày", "Trạng thái"))
        rights_layout.addWidget(self.employee_entitlement_table)
        self.employee_tabs.addTab(rights, "Quyền lợi")

        annual = QWidget()
        annual_layout = QVBoxLayout(annual)
        annual_layout.setContentsMargins(18, 18, 18, 18)
        self.employee_annual_table = self._table(6, (
            "Tháng", "Công chốt", "Chuyên cần", "Phép còn", "WFH còn", "Ngoại lệ",
        ))
        annual_layout.addWidget(self.employee_annual_table)
        self.employee_tabs.addTab(annual, "Tổng hợp năm")

        history = QWidget()
        history_layout = QVBoxLayout(history)
        history_layout.setContentsMargins(18, 18, 18, 18)
        self.employee_history_table = self._table(4, ("Thời điểm", "Thao tác", "Đối tượng", "Lý do"))
        history_layout.addWidget(self.employee_history_table)
        self.employee_tabs.addTab(history, "Lịch sử")
        detail_layout.addWidget(self.employee_tabs)
        split.addWidget(detail, 1)
        layout.addLayout(split)
        return page

    def _refresh_employees(self, *_args) -> None:
        if not hasattr(self, "employee_table"):
            return
        selected_id = self._selected_employee_id()
        query = self.employee_search.text().strip().casefold() if hasattr(self, "employee_search") else ""
        employees = [
            row for row in self.database.list_employees()
            if not query or query in row["employee_id"].casefold() or query in row["full_name"].casefold()
        ]
        self.employee_table.blockSignals(True)
        self.employee_table.setRowCount(len(employees))
        selected_row = -1
        for row_index, employee in enumerate(employees):
            values = (
                employee["employee_id"], employee["full_name"], employee["department"] or "—",
                "Hoạt động" if employee["employment_status"] == "active" else employee["employment_status"],
            )
            for column, value in enumerate(values):
                self.employee_table.setItem(row_index, column, QTableWidgetItem(str(value or "—")))
            self.employee_table.setRowHeight(row_index, 42)
            if employee["employee_id"] == selected_id:
                selected_row = row_index
        self.employee_table.blockSignals(False)
        self.employee_count_badge.setText(f"{len(employees)} nhân viên")
        if employees:
            self.employee_table.setCurrentCell(selected_row if selected_row >= 0 else 0, 0)
            self._refresh_employee_detail()
        else:
            self.employee_name.setText("Chưa có master data")
            self.employee_meta.setText("Nhấn “Nhập master data” để nạp hồ sơ nhân sự.")
            self.employee_profile_avatar.setText("—")
            for value in self.employee_metric_values.values():
                value.setText("—")

    def _selected_employee_id(self) -> str | None:
        if not hasattr(self, "employee_table"):
            return None
        row = self.employee_table.currentRow()
        item = self.employee_table.item(row, 0) if row >= 0 else None
        return item.text() if item else None

    def _employee_selected(self, *_args) -> None:
        self._refresh_employee_detail()

    def _refresh_employee_detail(self, *_args) -> None:
        employee_id = self._selected_employee_id()
        if not employee_id:
            return
        employee = self.database.employee_profile(employee_id)
        if not employee:
            return
        self.employee_name.setText(employee["full_name"])
        employment_label = "Đang làm việc" if employee["employment_status"] == "active" else employee["employment_status"]
        self.employee_meta.setText(f"{employee_id} · {employment_label}")
        initials = "".join(part[0] for part in employee["full_name"].split()[-2:] if part) or "NV"
        self.employee_profile_avatar.setText(initials.upper())
        values = {
            "employee_id": employee_id,
            "gender": employee["gender"] or "—",
            "company_start_date": employee["company_start_date"] or employee["hire_date"] or "—",
            "contract_start_date": employee["contract_start_date"] or "—",
            "department": employee["department"] or "—",
            "job_title": employee["job_title"] or "—",
            "employment_status": "Đang làm việc" if employee["employment_status"] == "active" else employee["employment_status"],
        }
        policy = self.database.employee_policy(employee_id, self.employee_year.value(), self.calendar_month)
        probe_date = date(self.employee_year.value(), self.calendar_month, 1)
        values["standard"] = "7 giờ/ngày" if policy.standard_minutes_on(probe_date) == 420 else "8 giờ/ngày"
        for key, widget in self.profile_values.items():
            widget.setText(str(values.get(key, "—")))

        summaries = self.database.employee_monthly_summaries(employee_id, self.employee_year.value())
        self.employee_month_table.setRowCount(len(summaries))
        self.employee_annual_table.setRowCount(len(summaries))
        for row_index, summary in enumerate(summaries):
            month_values = (
                f"Tháng {summary['month']}", decimal_text(summary["actual_days"]),
                decimal_text(summary["finalized_days"]), decimal_text(summary["attendance_deduction"]),
                summary["late_count"], decimal_text(summary["leave_used"]), decimal_text(summary["wfh_used"]),
            )
            annual_values = (
                f"Tháng {summary['month']}", decimal_text(summary["finalized_days"]),
                f"{int(summary['attendance_bonus']):,}đ".replace(",", "."),
                decimal_text(summary["leave_remaining"]), decimal_text(summary["wfh_remaining"]), "—",
            )
            for column, value in enumerate(month_values):
                self.employee_month_table.setItem(row_index, column, QTableWidgetItem(str(value)))
            for column, value in enumerate(annual_values):
                self.employee_annual_table.setItem(row_index, column, QTableWidgetItem(str(value)))
        if summaries:
            latest = summaries[-1]
            self.employee_balance_note.setText(
                f"Tháng {latest['month']}: phép còn {decimal_text(latest['leave_remaining'])} · "
                f"WFH còn {decimal_text(latest['wfh_remaining'])}"
            )
            self.employee_metric_values["finalized"].setText(decimal_text(latest["finalized_days"]))
            self.employee_metric_values["leave"].setText(decimal_text(latest["leave_remaining"]))
            self.employee_metric_values["wfh"].setText(decimal_text(latest["wfh_remaining"]))
        else:
            self.employee_balance_note.setText("Chưa có dữ liệu tính công trong năm đã chọn.")
            for key in ("finalized", "leave", "wfh"):
                self.employee_metric_values[key].setText("—")

        leave_override = self.database.benefit_remaining(employee_id, self.employee_year.value(), "leave")
        wfh_override = self.database.benefit_remaining(employee_id, self.employee_year.value(), "wfh")
        self.leave_balance_input.setValue(float(leave_override if leave_override is not None else 0))
        self.wfh_balance_input.setValue(float(wfh_override if wfh_override is not None else 0))

        requests = self.database.list_requests(employee_id, self.employee_year.value())
        self.employee_request_table.setRowCount(len(requests))
        request_labels = {
            "annual_leave": "Nghỉ phép", "wfh": "WFH", "paid_personal": "Việc riêng hưởng lương",
            "social_insurance": "BHXH", "unpaid": "Không lương", "sick": "Nghỉ ốm",
            "child_sick": "Chăm con ốm", "maternity": "Thai sản", "prenatal": "Khám thai",
            "marriage": "Kết hôn", "child_marriage": "Con kết hôn", "bereavement": "Tang gia",
            "female_early_leave": "Về sớm hợp lệ", "company_welfare": "Phúc lợi công ty",
        }
        status_labels = {"pending": "Chờ duyệt", "approved": "Đã duyệt", "rejected": "Từ chối", "cancelled": "Đã hủy"}
        for row_index, request in enumerate(requests):
            note = "Thông tin hạn chế" if request["sensitive"] else (request["reason"] or "—")
            row_values = (
                request["id"], request_labels.get(request["request_type"], request["request_type"]),
                request["start_date"], request["end_date"], decimal_text(request["fraction"]),
                status_labels.get(request["status"], request["status"]), note,
            )
            for column, value in enumerate(row_values):
                self.employee_request_table.setItem(row_index, column, QTableWidgetItem(str(value)))
        self.employee_metric_values["pending"].setText(
            str(sum(1 for request in requests if request["status"] == "approved"))
        )

        entitlements = self.database.employee_entitlements(employee_id)
        self.employee_entitlement_table.setRowCount(len(entitlements))
        for row_index, entitlement in enumerate(entitlements):
            row_values = (
                "Nuôi con nhỏ · chuẩn 7 giờ" if entitlement["entitlement_type"] == "childcare_7h" else entitlement["entitlement_type"],
                entitlement["effective_from"], entitlement["effective_to"] or "Không thời hạn",
                "Đang áp dụng" if entitlement["active"] else "Ngừng áp dụng",
            )
            for column, value in enumerate(row_values):
                self.employee_entitlement_table.setItem(row_index, column, QTableWidgetItem(str(value)))

        history = self.database.employee_audit_history(employee_id)
        self.employee_history_table.setRowCount(len(history))
        for row_index, event in enumerate(history):
            for column, value in enumerate((
                format_vietnam_datetime(event["occurred_at"]), event["action"],
                f"{event['entity_type']} · {event['entity_id']}", event["reason"],
            )):
                self.employee_history_table.setItem(row_index, column, QTableWidgetItem(str(value)))
        if hasattr(self, "export_preview_table"):
            self._update_export_preview()

    def _save_employee_balances(self) -> None:
        employee_id = self._selected_employee_id()
        if not employee_id:
            show_popup(self, "Chưa chọn nhân viên", "Hãy chọn nhân viên cần điều chỉnh số dư.", "warning")
            return
        year = self.employee_year.value()
        try:
            self.database.set_benefit_remaining(
                employee_id, year, "leave", Decimal(str(self.leave_balance_input.value())),
                "HR điều chỉnh trực tiếp trên hồ sơ nhân viên",
            )
            self.database.set_benefit_remaining(
                employee_id, year, "wfh", Decimal(str(self.wfh_balance_input.value())),
                "HR điều chỉnh trực tiếp trên hồ sơ nhân viên",
            )
        except Exception as exc:
            show_popup(self, "Không thể lưu số dư", str(exc), "error")
            return
        self._refresh_employee_detail()
        show_popup(
            self, "Đã cập nhật số dư",
            f"Đã áp dụng số dư phép và WFH cho {self.employee_name.text()} trong năm {year}.", "success",
        )

    def _import_master_data(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Chọn master data nhân sự", "", "Excel (*.xlsx)")
        if not path:
            return
        preview = self.master_importer.preview(path)
        errors = [issue for issue in preview.issues if issue.severity == "error"]
        if errors:
            show_popup(self, "Master data chưa hợp lệ", errors[0].message, "error")
            return
        count = self.database.save_master_profiles(preview.profiles, path)
        self._refresh_employees()
        show_popup(
            self, "Đã cập nhật master data", f"Đã lưu {count} hồ sơ nhân sự vào database cục bộ.", "success",
        )

    def _create_hr_request(self) -> None:
        employee_id = self._selected_employee_id()
        if not employee_id:
            show_popup(self, "Chưa chọn nhân viên", "Hãy chọn một nhân viên trước khi tạo đơn.", "warning")
            return
        employee = self.database.employee_profile(employee_id)
        dialog = RequestDialog(self, f"{employee['full_name']} · {employee_id}")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        evidence_paths = values.pop("evidence_paths")
        if values["request_type"] == "wfh":
            missing = []
            if not values["planned_work"]:
                missing.append("kế hoạch công việc")
            if not values["completed_work"]:
                missing.append("kết quả cuối ngày")
            if not evidence_paths:
                missing.append("minh chứng check-in/check-out")
            if missing:
                show_popup(self, "Đơn WFH chưa đủ", "Cần bổ sung " + ", ".join(missing) + ".", "warning")
                return
        try:
            request_id = self.database.create_request(employee_id=employee_id, **values)
            for evidence_path in evidence_paths:
                self.database.add_request_attachment(request_id, "evidence", evidence_path)
            self.database.decide_request(request_id, "approved", "Tự động chấp thuận khi tạo đơn")
        except Exception as exc:
            show_popup(self, "Không thể tạo đơn", str(exc), "error")
            return
        self._refresh_employee_detail()
        show_popup(self, "Đã ghi nhận đơn", "Đơn đã được chấp thuận và áp dụng ngay.", "success")

    def _decide_selected_request(self, decision: str) -> None:
        row = self.employee_request_table.currentRow()
        item = self.employee_request_table.item(row, 0) if row >= 0 else None
        if not item:
            show_popup(self, "Chưa chọn đơn", "Hãy chọn một đơn trong danh sách.", "warning")
            return
        try:
            self.database.decide_request(int(item.text()), decision, "HR xác nhận trên TimeDesk")
        except Exception as exc:
            show_popup(self, "Không thể cập nhật đơn", str(exc), "error")
            return
        self._refresh_employee_detail()
        show_popup(
            self, "Đã cập nhật đơn", "Đơn đã được duyệt." if decision == "approved" else "Đơn đã bị từ chối.",
            "success" if decision == "approved" else "warning",
        )

    def _calendar_screen(self) -> QWidget:
        page, layout = self._scroll_page(
            "Lịch công", "Quản lý lịch chung, WFH và nghỉ phép trên cùng một dòng thời gian.", "Điều chỉnh kỳ công",
        )
        toolbar = QHBoxLayout()
        month_group = QFrame(objectName="monthNavGroup")
        month_layout = QHBoxLayout(month_group)
        month_layout.setContentsMargins(4, 4, 4, 4)
        month_layout.setSpacing(4)
        self.previous_month_button = button("←", "monthNav")
        self.previous_month_button.setFixedSize(38, 38)
        self.previous_month_button.setToolTip("Tháng trước")
        self.previous_month_button.setAccessibleName("Đi tới tháng trước")
        self.previous_month_button.setEnabled(False)
        self.previous_month_button.clicked.connect(lambda: self._change_calendar_month(-1))
        month_layout.addWidget(self.previous_month_button)
        self.calendar_month_label = QLabel("", objectName="calendarMonthLabel")
        self.calendar_month_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.calendar_month_label.setFixedWidth(156)
        month_layout.addWidget(self.calendar_month_label)
        self.next_month_button = button("→", "monthNav")
        self.next_month_button.setFixedSize(38, 38)
        self.next_month_button.setToolTip("Tháng sau")
        self.next_month_button.setAccessibleName("Đi tới tháng sau")
        self.next_month_button.setEnabled(False)
        self.next_month_button.clicked.connect(lambda: self._change_calendar_month(1))
        month_layout.addWidget(self.next_month_button)
        toolbar.addWidget(month_group)
        toolbar.addStretch()
        self.calendar_employee = QComboBox()
        self.calendar_employee.setMinimumWidth(330)
        self.calendar_employee.view().setMinimumWidth(430)
        self.calendar_employee.addItem("Chưa có dữ liệu", None)
        self.calendar_employee.setEnabled(False)
        self.calendar_employee.currentIndexChanged.connect(self._refresh_calendar_statuses)
        toolbar.addWidget(self.calendar_employee)
        self.add_adjustment = button("Nhập Excel để bắt đầu  →", "primary")
        self.add_adjustment.clicked.connect(self._focus_calendar_inspector)
        toolbar.addWidget(self.add_adjustment)
        layout.addLayout(toolbar)
        split = QHBoxLayout()
        split.setSpacing(16)
        calendar_card, calendar_layout = card()
        calendar_layout.addWidget(label(
            "Chọn một ngày để xem hoặc sửa. WFH và nghỉ phép vẫn được tính công trong số dư; "
            "nghỉ không lương không tính công. Ca nửa ngày phải có giờ vào/ra ở đúng buổi còn lại.",
            "sectionSubtitle",
        ))
        legend = QHBoxLayout()
        for tone, text in (
            ("work", "Đi làm"), ("wfh", "WFH"), ("leave", "Nghỉ phép"),
            ("issue", "Cần xử lý / không lương"), ("holiday", "Ngày lễ"),
        ):
            item = QLabel(text, objectName="legendBadge")
            item.setProperty("tone", tone)
            legend.addWidget(item)
        legend.addStretch()
        calendar_layout.addLayout(legend)
        self.calendar_table = QTableWidget(0, 7, objectName="calendarTable")
        self.calendar_table.setHorizontalHeaderLabels(("T2", "T3", "T4", "T5", "T6", "T7", "CN"))
        self.calendar_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.calendar_table.verticalHeader().setVisible(False)
        self.calendar_table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.calendar_table.setShowGrid(False)
        self.calendar_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.calendar_table.setMinimumHeight(430)
        self._render_calendar()
        calendar_layout.addWidget(self.calendar_table)
        split.addWidget(calendar_card, 3)
        inspector, inspector_layout = card()
        inspector_layout.addWidget(label("Chi tiết ngày", "sectionTitle"))
        self.calendar_inspector_hint = label(
            "Chưa có nhân viên. Hãy nhập Excel để bắt đầu điều chỉnh.", "sectionSubtitle",
        )
        inspector_layout.addWidget(self.calendar_inspector_hint)
        self.calendar_date_badge = QLabel("CHƯA CHỌN NGÀY", objectName="dateBadge")
        self.calendar_date_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        inspector_layout.addWidget(self.calendar_date_badge)
        form = QFormLayout()
        self.calendar_status = QComboBox()
        self.calendar_status.addItems(("Đi làm", "WFH", "Nghỉ phép", "Nghỉ không lương", "Ngày lễ"))
        self.calendar_duration = QComboBox()
        self.calendar_duration.addItems(("Cả ngày · 1,00", "Buổi sáng · 0,50", "Buổi chiều · 0,50"))
        form.addRow("Trạng thái", self.calendar_status)
        form.addRow("Thời lượng", self.calendar_duration)
        inspector_layout.addLayout(form)
        self.calendar_note = QTextEdit()
        self.calendar_note.setPlaceholderText("Ghi chú điều chỉnh (không bắt buộc)")
        self.calendar_note.setFixedHeight(88)
        inspector_layout.addWidget(self.calendar_note)
        adjustment_actions = QHBoxLayout()
        self.delete_adjustment_button = button("Xóa điều chỉnh", "secondary")
        self.delete_adjustment_button.setEnabled(False)
        self.delete_adjustment_button.clicked.connect(self._delete_adjustment)
        adjustment_actions.addWidget(self.delete_adjustment_button)
        self.apply_adjustment = button("Lưu thay đổi", "primary")
        self.apply_adjustment.setEnabled(False)
        self.apply_adjustment.clicked.connect(self._save_adjustment)
        adjustment_actions.addWidget(self.apply_adjustment, 1)
        inspector_layout.addLayout(adjustment_actions)
        inspector_layout.addStretch()
        split.addWidget(inspector, 1)
        layout.addLayout(split)
        self._reset_calendar_inspector()
        return page

    def _render_calendar(self) -> None:
        weeks = monthcalendar(self.calendar_year, self.calendar_month)
        self.calendar_month_label.setText(f"Tháng {self.calendar_month} / {self.calendar_year}")
        self.calendar_table.clearContents()
        self.calendar_table.setRowCount(len(weeks))
        self.calendar_cells = {}
        for row in range(len(weeks)):
            week = weeks[row]
            for column, day in enumerate(week):
                if not day:
                    self.calendar_table.setItem(row, column, QTableWidgetItem(""))
                    continue
                work_date = date(self.calendar_year, self.calendar_month, day)
                holiday_name = self.company_holidays.get(work_date)
                status_text, tone = self.calendar_statuses.get(work_date, ("", ""))
                if holiday_name:
                    status_text, tone = holiday_name, "holiday"
                cell = CalendarCell(objectName="calendarCell")
                cell.setProperty("weekend", column >= 5)
                if tone:
                    cell.setProperty("tone", tone)
                    cell.setToolTip(
                        f"{day:02d}/{self.calendar_month:02d}/{self.calendar_year} · {status_text}"
                    )
                cell_layout = QVBoxLayout(cell)
                cell_layout.setContentsMargins(8, 6, 8, 6)
                day_label = QLabel(str(day), objectName="calendarDay")
                if tone:
                    day_label.setProperty("tone", tone)
                cell_layout.addWidget(day_label)
                cell_layout.addStretch()
                cell.clicked.connect(lambda selected=work_date: self._select_calendar_date(selected))
                self.calendar_table.setCellWidget(row, column, cell)
                self.calendar_cells[work_date] = cell
        if self.selected_calendar_date in self.calendar_cells:
            selected_cell = self.calendar_cells[self.selected_calendar_date]
            selected_cell.setProperty("selected", True)
            selected_cell.style().unpolish(selected_cell)
            selected_cell.style().polish(selected_cell)

    def _change_calendar_month(self, offset: int) -> None:
        month_index = self.calendar_year * 12 + self.calendar_month - 1 + offset
        self.calendar_year, month_zero_based = divmod(month_index, 12)
        self.calendar_month = month_zero_based + 1
        self.selected_calendar_date = None
        self._refresh_calendar_statuses()
        self._reset_calendar_inspector()

    def _reconciliation_screen(self) -> QWidget:
        page, layout = self._scroll_page(
            "Kiểm tra & Đối soát", "Giải quyết ngoại lệ trước khi chốt kỳ công.", "Bước 2 / 3",
        )
        banner = QFrame(objectName="reviewBanner")
        banner_layout = QHBoxLayout(banner)
        banner_layout.setContentsMargins(20, 16, 20, 16)
        icon = QLabel("✓", objectName="reviewIcon")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setFixedSize(42, 42)
        banner_layout.addWidget(icon)
        copy = QVBoxLayout()
        copy.setSpacing(2)
        copy.addWidget(label("Chưa có dữ liệu cần đối soát", "itemTitle"))
        copy.addWidget(label("Sau khi tính công, các ngoại lệ sẽ xuất hiện tại đây.", "itemNote"))
        banner_layout.addLayout(copy, 1)
        layout.addWidget(banner)
        filters = QHBoxLayout()
        for values in (("Tất cả nhân viên",), ("Tất cả loại lỗi", "Thiếu giờ", "Trùng bản ghi", "Xung đột"), ("Chưa xử lý", "Đã xác nhận")):
            combo = QComboBox()
            combo.addItems(values)
            filters.addWidget(combo)
        filters.addStretch()
        recalculate = button("↻  Tính lại", "secondary")
        recalculate.clicked.connect(self._calculate)
        filters.addWidget(recalculate)
        close_period = button("Chốt kỳ công", "primary")
        close_period.clicked.connect(self._close_current_period)
        filters.addWidget(close_period)
        reopen_period = button("Mở lại kỳ", "secondary")
        reopen_period.clicked.connect(self._reopen_current_period)
        filters.addWidget(reopen_period)
        layout.addLayout(filters)
        issues_card, issues_layout = card()
        header = QHBoxLayout()
        header.addWidget(label("Danh sách ngoại lệ", "sectionTitle"), 1)
        self.issue_count = QLabel("0 ngoại lệ", objectName="softBadge")
        header.addWidget(self.issue_count)
        issues_layout.addLayout(header)
        self.issue_table = self._table(3, ("Mức độ", "Mã lỗi", "Nội dung"))
        self.issue_table.setMinimumHeight(350)
        issues_layout.addWidget(self.issue_table)
        layout.addWidget(issues_card)
        return page

    def _export_screen(self) -> QWidget:
        page, layout = self._scroll_page(
            "Xuất báo cáo", "Tạo Excel 2 sheet gọn gàng, PDF để in hoặc xuất đồng thời cả hai.", "Bước 3 / 3",
        )
        split = QHBoxLayout()
        split.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(16)
        config, config_layout = card()
        config_layout.addWidget(label("Cấu hình xuất", "sectionTitle"))
        config_layout.addWidget(label("Excel được TimeDesk tự thiết kế, không cần chọn file mẫu.", "sectionSubtitle"))
        template_row = QFrame(objectName="fileRow")
        template_layout = QHBoxLayout(template_row)
        template_layout.setContentsMargins(14, 12, 14, 12)
        template_layout.addWidget(label("▤", "fileIcon"))
        template_copy = QVBoxLayout()
        template_copy.setSpacing(1)
        template_copy.addWidget(label("Workbook 2 sheet", "itemTitle"))
        self.template_label = label("Chi tiết vào ra + Tổng hợp", "itemNote")
        template_copy.addWidget(self.template_label)
        template_layout.addLayout(template_copy, 1)
        ready_badge = QLabel("SẴN SÀNG", objectName="softBadge")
        template_layout.addWidget(ready_badge)
        config_layout.addWidget(template_row)
        config_layout.addWidget(label("Định dạng đầu ra", "fieldLabel"))
        format_row = QHBoxLayout()
        self.export_excel_option = QCheckBox("Excel · 2 sheet")
        self.export_excel_option.setChecked(True)
        self.export_pdf_option = QCheckBox("PDF · Báo cáo in")
        self.export_excel_option.stateChanged.connect(self._update_export_preview)
        self.export_pdf_option.stateChanged.connect(self._update_export_preview)
        format_row.addWidget(self.export_excel_option)
        format_row.addWidget(self.export_pdf_option)
        format_row.addStretch()
        config_layout.addLayout(format_row)
        config_layout.addWidget(label("Phạm vi xuất", "fieldLabel"))
        self.export_scope = QComboBox()
        self.export_scope.addItem("Tất cả nhân viên trong kỳ", "all")
        self.export_scope.addItem("Nhân viên đang chọn", "selected")
        self.export_scope.currentIndexChanged.connect(self._update_export_preview)
        config_layout.addWidget(self.export_scope)
        export = button("Xuất báo cáo  →", "primary")
        export.setFixedHeight(44)
        export.clicked.connect(self._export)
        config_layout.addWidget(export)
        company_export = button("Xuất tổng hợp toàn công ty", "secondary")
        company_export.clicked.connect(self._export_company_report)
        config_layout.addWidget(company_export)
        left.addWidget(config)
        checks, checks_layout = card()
        checks_layout.addWidget(label("Kiểm tra trước khi xuất", "sectionTitle"))
        checks_layout.addWidget(label("TimeDesk sẽ xác nhận ba điều kiện bắt buộc.", "sectionSubtitle"))
        for title, detail in (
            ("Đã tính công", "Dữ liệu kỳ công đã được xử lý"),
            ("Không ghi đè", "Luôn tạo file đầu ra mới"),
            ("Lưu cục bộ", "Không gửi dữ liệu ra ngoài máy tính"),
        ):
            check_row = QFrame(objectName="checkRow")
            check_layout = QHBoxLayout(check_row)
            check_layout.setContentsMargins(12, 9, 12, 9)
            check_layout.addWidget(label("✓", "check"))
            check_copy = QVBoxLayout()
            check_copy.setSpacing(1)
            check_copy.addWidget(label(title, "itemTitle"))
            check_copy.addWidget(label(detail, "itemNote"))
            check_layout.addLayout(check_copy, 1)
            checks_layout.addWidget(check_row)
        left.addWidget(checks)
        left.addStretch()
        split.addLayout(left, 3)
        preview, preview_layout = card()
        preview.setObjectName("reportPreviewCard")
        preview_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        preview_header = QHBoxLayout()
        preview_copy = QVBoxLayout()
        preview_copy.setSpacing(3)
        preview_copy.addWidget(label("Xem trước gói báo cáo", "sectionTitle"))
        preview_copy.addWidget(label(
            "Đối chiếu phạm vi, số liệu và cấu trúc trước khi tạo file.", "sectionSubtitle",
        ))
        preview_header.addLayout(preview_copy, 1)
        self.export_preview_badge = QLabel("CHƯA CÓ DỮ LIỆU", objectName="exportStateBadge")
        preview_header.addWidget(self.export_preview_badge, alignment=Qt.AlignmentFlag.AlignTop)
        preview_layout.addLayout(preview_header)

        preview_metrics = QHBoxLayout()
        preview_metrics.setSpacing(8)
        self.export_preview_period = label("—", "previewMetricValue")
        self.export_preview_employees = label("0", "previewMetricValue")
        self.export_preview_records = label("0", "previewMetricValue")
        for title, value in (
            ("KỲ CÔNG", self.export_preview_period),
            ("NHÂN VIÊN", self.export_preview_employees),
            ("BẢN GHI", self.export_preview_records),
        ):
            metric = QFrame(objectName="previewMetric")
            metric_layout = QVBoxLayout(metric)
            metric_layout.setContentsMargins(10, 8, 10, 8)
            metric_layout.setSpacing(2)
            metric_layout.addWidget(label(title, "fieldLabel"))
            metric_layout.addWidget(value)
            preview_metrics.addWidget(metric, 1)
        preview_layout.addLayout(preview_metrics)

        preview_layout.addWidget(label("SỐ LIỆU SẼ XUẤT", "fieldLabel"))
        self.export_preview_table = self._table(4, (
            "Nhân viên", "Công thực tế", "Công chốt", "Kiểm tra",
        ))
        self.export_preview_table.setMinimumHeight(210)
        self.export_preview_table.setMaximumHeight(260)
        self.export_preview_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3):
            self.export_preview_table.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents,
            )
        preview_layout.addWidget(self.export_preview_table)

        preview_layout.addWidget(label("CẤU TRÚC FILE", "fieldLabel"))
        sheets = ("Chi tiết vào ra", "Tổng hợp")
        for index, sheet in enumerate(sheets, 1):
            sheet_row = QFrame(objectName="previewSheetRow")
            row = QHBoxLayout(sheet_row)
            row.setContentsMargins(10, 8, 10, 8)
            number = QLabel(f"{index:02d}", objectName="sheetNumber")
            number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            number.setFixedSize(28, 28)
            row.addWidget(number)
            row.addWidget(label(sheet, "itemTitle"), 1)
            row.addWidget(label("✓", "check"))
            preview_layout.addWidget(sheet_row)
        pdf_row = QFrame(objectName="pdfOutputRow")
        pdf_layout = QHBoxLayout(pdf_row)
        pdf_layout.setContentsMargins(12, 10, 12, 10)
        pdf_layout.addWidget(label("PDF", "productBadge"))
        pdf_layout.addWidget(label("Tổng quan + chi tiết từng ngày", "itemTitle"), 1)
        pdf_layout.addWidget(label("TÙY CHỌN", "fieldLabel"))
        preview_layout.addWidget(pdf_row)
        preview_layout.addWidget(label(
            "Preview chỉ đọc dữ liệu đã tính; file thật chỉ được tạo sau khi bạn bấm Xuất báo cáo.",
            "previewFootnote",
        ))
        split.addWidget(preview, 2)
        layout.addLayout(split)
        self._update_export_preview()
        return page

    def _settings_screen(self) -> QWidget:
        page, layout = self._scroll_page(
            "Cài đặt", "Quản lý chính sách tính công và lịch chung toàn công ty.", "Quản trị cục bộ",
        )
        tabs = QTabWidget(objectName="settingsTabs")
        rules = QWidget()
        rules_layout = QGridLayout(rules)
        rules_layout.setContentsMargins(22, 22, 22, 22)
        rules_layout.setHorizontalSpacing(18)
        rules_layout.setVerticalSpacing(18)
        rules_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        settings = (
            ("Giờ bắt đầu", "09:00", "Mốc xác định đi muộn"),
            ("Giờ kết thúc chuẩn", "18:15", "Tổng 8 giờ làm việc"),
            ("Nghỉ trưa", "12:00 — 13:15", "Không tính vào giờ công"),
            ("Làm tròn", "5 phút", "Vào lên · Ra xuống"),
            ("Phép tích lũy", "1 ngày / tháng", "Tối đa 12 ngày / năm"),
            ("WFH", "Tối đa 3 ngày / tháng", "Tối đa 12 ngày / năm"),
        )
        for index, (title, value, note) in enumerate(settings):
            item, item_layout = card()
            item.setMinimumHeight(138)
            item.setMaximumHeight(150)
            item_layout.addWidget(label(title.upper(), "fieldLabel"))
            item_layout.addWidget(label(value, "settingValue"))
            item_layout.addWidget(label(note, "fieldHint"))
            rules_layout.addWidget(item, index // 3, index % 3)
        policy_note = QFrame(objectName="policyNotice")
        policy_note_layout = QHBoxLayout(policy_note)
        policy_note_layout.setContentsMargins(16, 13, 16, 13)
        policy_note_layout.addWidget(label("✓", "check"))
        policy_note_layout.addWidget(label(
            "Phép phát sinh theo hợp đồng và thâm niên; WFH áp dụng hạn mức workbook mới.", "policyText",
        ), 1)
        rules_layout.addWidget(policy_note, 2, 0, 1, 3)
        tabs.addTab(rules, "Quy tắc tính công")
        company = QWidget()
        company_layout = QVBoxLayout(company)
        company_layout.setContentsMargins(22, 22, 22, 22)
        company_layout.setSpacing(14)
        notice = QFrame(objectName="infoNotice")
        notice_layout = QHBoxLayout(notice)
        notice_layout.addWidget(label("ⓘ", "infoIcon"))
        notice_layout.addWidget(label(
            "Ngày cố định được áp dụng tự động. Ngày âm lịch và lịch do Chính phủ quyết định cần được HR xác nhận hằng năm."
        ), 1)
        company_layout.addWidget(notice)
        add_event = button("+  Cấu hình ngày nghỉ / nghỉ bù", "primary")
        add_event.clicked.connect(self._configure_company_holiday)
        company_layout.addWidget(add_event, alignment=Qt.AlignmentFlag.AlignLeft)
        events = self._table(4, ("Ngày nghỉ", "Thời lượng", "Mốc thời gian", "Trạng thái"))
        events.setRowCount(len(HOLIDAY_POLICIES_2026))
        for row, holiday in enumerate(HOLIDAY_POLICIES_2026):
            for column, value in enumerate(holiday):
                item = QTableWidgetItem(value)
                if column == 3:
                    item.setForeground(QColor("#34816F" if value == "Đã áp dụng" else "#A36B37"))
                events.setItem(row, column, item)
            events.setRowHeight(row, 42)
        events.setMinimumHeight(342)
        company_layout.addWidget(events)
        tabs.addTab(company, "Lịch chung công ty")
        data_tab = QWidget()
        data_layout = QVBoxLayout(data_tab)
        data_layout.setContentsMargins(22, 22, 22, 22)
        data_layout.setSpacing(14)
        data_layout.addWidget(label("Sao lưu & phục hồi", "sectionTitle"))
        data_layout.addWidget(label(
            "Bản sao lưu chứa hồ sơ, kỳ công, đơn, audit và cấu hình. File Excel nguồn không bị thay đổi.",
            "sectionSubtitle",
        ))
        backup = button("Tạo bản sao lưu database", "primary")
        backup.clicked.connect(self._backup_database)
        restore = button("Phục hồi từ bản sao lưu", "secondary")
        restore.clicked.connect(self._restore_database)
        data_layout.addWidget(backup, alignment=Qt.AlignmentFlag.AlignLeft)
        data_layout.addWidget(restore, alignment=Qt.AlignmentFlag.AlignLeft)
        data_layout.addStretch()
        tabs.addTab(data_tab, "Dữ liệu & sao lưu")
        layout.addWidget(tabs)
        return page

    def _export_summaries(self) -> tuple:
        if not self.result:
            return tuple()
        summaries = self.result.summaries
        if hasattr(self, "export_scope") and self.export_scope.currentData() == "selected":
            employee_id = self._selected_employee_id()
            summaries = tuple(item for item in summaries if item.employee_id == employee_id)
        return tuple(summaries)

    def _update_export_preview(self, *_args) -> None:
        if not hasattr(self, "export_preview_table"):
            return
        summaries = self._export_summaries()
        if not summaries:
            self.export_preview_badge.setText("CHƯA CÓ DỮ LIỆU")
            self.export_preview_period.setText("—")
            self.export_preview_employees.setText("0")
            self.export_preview_records.setText("0")
            self.export_preview_table.setRowCount(0)
            return
        first = summaries[0]
        self.export_preview_period.setText(f"{first.month:02d}/{first.year}")
        self.export_preview_employees.setText(str(len(summaries)))
        record_keys = {
            (record.employee_id, record.work_date)
            for record in self.result.preview.records
            if any(summary.employee_id == record.employee_id for summary in summaries)
        }
        self.export_preview_records.setText(str(len(record_keys)))
        issue_count = sum(
            len(summary.issues) + sum(len(day.issues) for day in summary.day_results)
            for summary in summaries
        )
        self.export_preview_badge.setText("CẦN ĐỐI SOÁT" if issue_count else "SẴN SÀNG XUẤT")
        self.export_preview_table.setRowCount(len(summaries))
        for row, summary in enumerate(summaries):
            has_issue = bool(summary.issues or any(day.issues for day in summary.day_results))
            values = (
                f"{summary.employee_name} · {summary.employee_id}",
                decimal_text(summary.actual_days), decimal_text(summary.finalized_days),
                "Cần kiểm tra" if has_issue else "Sẵn sàng",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column in {1, 2, 3}:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.export_preview_table.setItem(row, column, item)
            self.export_preview_table.setRowHeight(row, 40)

    @staticmethod
    def _table(columns: int, headers: tuple[str, ...]) -> QTableWidget:
        table = QTableWidget(0, columns)
        table.setHorizontalHeaderLabels(headers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.verticalHeader().setVisible(False)
        table.setShowGrid(False)
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        return table

    def _configure_company_holiday(self) -> None:
        dialog = QDialog(self)
        dialog.setObjectName("formDialog")
        dialog.setWindowTitle("Cấu hình ngày nghỉ")
        dialog.setWindowIcon(QIcon(str(asset_path("metavision-app-icon.png"))))
        dialog.setMinimumWidth(440)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.addWidget(label("Thêm ngày nghỉ hưởng lương", "sectionTitle"))
        layout.addWidget(label(
            "Dùng cho Tết Âm lịch, Giỗ Tổ và ngày liền kề Quốc khánh sau khi HR xác nhận.",
            "sectionSubtitle",
        ))
        form = QFormLayout()
        holiday_date = QDateEdit(QDate(self.calendar_year, 1, 1))
        configure_date_input(holiday_date)
        holiday_name = QLineEdit()
        holiday_name.setPlaceholderText("Tên ngày nghỉ")
        form.addRow("Ngày", holiday_date)
        form.addRow("Tên", holiday_name)
        layout.addLayout(form)
        actions = QHBoxLayout()
        cancel = button("Hủy", "secondary")
        cancel.clicked.connect(dialog.reject)
        save = button("Lưu ngày nghỉ", "primary")
        save.clicked.connect(dialog.accept)
        actions.addStretch()
        actions.addWidget(cancel)
        actions.addWidget(save)
        layout.addLayout(actions)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name = holiday_name.text().strip()
        if not name:
            show_popup(self, "Thiếu tên ngày nghỉ", "Hãy nhập tên ngày nghỉ trước khi lưu.", "warning")
            return
        selected = holiday_date.date().toPython()
        self.database.save_company_holiday(selected, name, "HR cấu hình lịch nghỉ")
        self.company_holidays[selected] = name
        self._refresh_calendar_statuses()
        show_popup(self, "Đã lưu ngày nghỉ", f"{selected:%d/%m/%Y} · {name}", "success")

    def _navigate(self, index: int) -> None:
        if 0 <= index < self.stack.count():
            self.stack.setCurrentIndex(index)
            self._page_scrolls[index].verticalScrollBar().setValue(0)

    def _choose_source(self) -> None:
        if self.selected_year is None or self.selected_month is None:
            show_popup(self, "Chưa chọn kỳ công", "Hãy chọn tháng và năm trước khi chọn file Excel.", "warning")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Chọn Excel chấm công", "", "Excel (*.xlsx)")
        if path:
            self._set_source_path(path)

    def _period_selection_changed(self, *_args) -> None:
        month = self.period_month.currentData() if hasattr(self, "period_month") else None
        year = self.period_year.currentData() if hasattr(self, "period_year") else None
        if month is None or year is None:
            self.selected_month = None
            self.selected_year = None
            self._update_period_labels()
            if hasattr(self, "choose_source_button"):
                self.choose_source_button.setEnabled(False)
                self.standard_days.setEnabled(False)
                self.calculate_button.setEnabled(False)
            if hasattr(self, "previous_month_button"):
                self.previous_month_button.setEnabled(False)
                self.next_month_button.setEnabled(False)
            return
        changed = (self.selected_year, self.selected_month) != (int(year), int(month))
        self.selected_year, self.selected_month = int(year), int(month)
        self.calendar_year, self.calendar_month = self.selected_year, self.selected_month
        self.company_holidays = dict(FIXED_HOLIDAYS_2026) if self.selected_year == 2026 else {}
        self.company_holidays.update(self.database.company_holidays(self.selected_year))
        if changed and self.source_path is not None:
            self.source_path = None
            self.result = None
            if hasattr(self, "source_label"):
                self.source_label.setText("Chưa có file nào")
                self.source_label.setToolTip("")
        standard_value = sum(
            1 for day in range(1, monthrange(self.selected_year, self.selected_month)[1] + 1)
            if date(self.selected_year, self.selected_month, day).weekday() < 5
            and date(self.selected_year, self.selected_month, day) not in self.company_holidays
        )
        self.standard_days.setValue(max(1, standard_value))
        self.standard_days.setEnabled(True)
        self.choose_source_button.setEnabled(True)
        self.calculate_button.setEnabled(self.source_path is not None)
        if hasattr(self, "previous_month_button"):
            self.previous_month_button.setEnabled(True)
            self.next_month_button.setEnabled(True)
        self.period_helper.setText(
            f"Đã chọn tháng {self.selected_month:02d}/{self.selected_year} · "
            f"{standard_value} ngày làm việc theo lịch hiện tại."
        )
        if hasattr(self, "employee_year"):
            self.employee_year.setValue(self.selected_year)
        if hasattr(self, "calendar_table"):
            self.selected_calendar_date = None
            self._refresh_calendar_statuses()
            self._reset_calendar_inspector()
        self._update_period_labels()

    def _update_period_labels(self) -> None:
        if self.selected_year is None or self.selected_month is None:
            badge_text = "CHƯA CHỌN KỲ"
            hero_text = "Chưa chọn kỳ công"
        else:
            badge_text = f"THÁNG {self.selected_month:02d} · {self.selected_year}"
            hero_text = f"Kỳ công tháng {self.selected_month:02d}/{self.selected_year}"
        for badge in self._period_badges:
            badge.setText(badge_text)
        if hasattr(self, "hero_period_title"):
            self.hero_period_title.setText(hero_text)

    def _set_source_path(self, path: str) -> None:
        if self.selected_year is None or self.selected_month is None:
            show_popup(self, "Chưa chọn kỳ công", "Hãy chọn tháng và năm trước khi nhập file Excel.", "warning")
            return
        source = Path(path)
        if source.suffix.lower() != ".xlsx":
            show_popup(
                self,
                "Định dạng không được hỗ trợ",
                "TimeDesk chỉ nhận file Excel có phần mở rộng .xlsx.",
                "warning",
            )
            return
        if not source.is_file():
            show_popup(self, "Không tìm thấy file", "File đã chọn không còn tồn tại trên máy.", "error")
            return
        self.source_path = source
        self.source_label.setText(source.name)
        self.source_label.setToolTip(str(source))
        self.calculate_button.setEnabled(True)

    def _calculate(self) -> None:
        if self.selected_year is None or self.selected_month is None:
            show_popup(self, "Chưa chọn kỳ công", "Hãy chọn tháng và năm trước khi tính công.", "warning")
            return
        if not self.source_path:
            show_popup(
                self, "Chưa chọn file chấm công", "Hãy chọn một file Excel trước khi kiểm tra và tính công.", "warning",
            )
            return
        try:
            preview = self.service.importer.preview(self.source_path)
            record_periods = {(item.work_date.year, item.work_date.month) for item in preview.records}
            expected_period = (self.selected_year, self.selected_month)
            if record_periods and record_periods != {expected_period}:
                found = ", ".join(f"{month:02d}/{year}" for year, month in sorted(record_periods))
                show_popup(
                    self, "File không đúng kỳ đã chọn",
                    f"Bạn đã chọn {self.selected_month:02d}/{self.selected_year}, nhưng file chứa kỳ {found}.",
                    "error",
                )
                return
            standard_days = Decimal(self.standard_days.value())
            saved_adjustments: list[Adjustment] = []
            periods = {
                (record.employee_id, record.work_date.year, record.work_date.month)
                for record in preview.records
            }
            for employee_id, year, month in periods:
                for row in self.database.current_adjustments(employee_id, year, month):
                    saved_adjustments.append(Adjustment(
                        employee_id=employee_id,
                        work_date=date.fromisoformat(row["work_date"]),
                        status=WorkStatus(row["status"]),
                        fraction=Decimal(row["fraction"]),
                        period=row["period"],
                        reason=row["reason"],
                        confirmed=bool(row["confirmed"]),
                    ))
            incoming_result = self.service.calculate_file(
                self.source_path, standard_days,
                calendar=CompanyCalendar(holidays=set(self.company_holidays)),
                adjustments=saved_adjustments,
            )
            batch_id = self.database.save_import_preview(self.source_path, incoming_result.preview, standard_days)
            if batch_id is not None and incoming_result.summaries:
                self.database.save_calculation(batch_id, incoming_result, standard_days)
            self.result = self.service.merge_results(self.result, incoming_result)
        except Exception as exc:
            show_popup(
                self, "Không thể đọc dữ liệu", "TimeDesk gặp lỗi khi xử lý file Excel đã chọn.", "error", str(exc),
            )
            return
        records = self.result.preview.records[:200]
        self.preview_table.setRowCount(len(records))
        for row, record in enumerate(records):
            values = (
                record.employee_id, record.employee_name, record.work_date.strftime("%d/%m/%Y"),
                record.weekday_label, record.check_in.isoformat(timespec="minutes") if record.check_in else "—",
                record.check_out.isoformat(timespec="minutes") if record.check_out else "—",
            )
            for column, value in enumerate(values):
                self.preview_table.setItem(row, column, QTableWidgetItem(value))
            self.preview_table.setRowHeight(row, 40)
        self.preview_count.setText(f"{len(records)} bản ghi")
        issues = list(self.result.preview.issues)
        for summary in self.result.summaries:
            issues.extend(summary.issues)
            for day in summary.day_results:
                issues.extend(day.issues)
        self.issue_table.setRowCount(len(issues))
        for row, issue in enumerate(issues):
            severity = "Nghiêm trọng" if issue.severity == "error" else "Cảnh báo"
            for column, value in enumerate((severity, issue.code, issue.message)):
                self.issue_table.setItem(row, column, QTableWidgetItem(value))
            self.issue_table.setRowHeight(row, 42)
        self.issue_count.setText(f"{len(issues)} ngoại lệ")
        self.stat_employees.setText(str(self.result.preview.employee_count))
        self.stat_records.setText(str(len(self.result.preview.records)))
        self.stat_issues.setText(str(len(issues)))
        self.stat_days.setText(str(self.standard_days.value()))
        self._populate_calendar_employees()
        self._update_export_preview()
        if issues:
            show_popup(
                self,
                "Đã tính công, cần đối soát",
                f"Đã đọc {len(self.result.preview.records)} bản ghi và phát hiện {len(issues)} ngoại lệ cần kiểm tra.",
                "warning",
            )
        else:
            show_popup(
                self,
                "Tính công hoàn tất",
                f"Đã xử lý {len(self.result.preview.records)} bản ghi. Không phát hiện ngoại lệ cần xử lý.",
                "success",
            )
        self.navigation.setCurrentRow(4 if issues else 0)

    def _populate_calendar_employees(self) -> None:
        self.calendar_employee.blockSignals(True)
        self.calendar_employee.clear()
        if not self.result or not self.result.summaries:
            self.calendar_employee.addItem("Chưa có dữ liệu", None)
            self.calendar_employee.setEnabled(False)
        else:
            for summary in sorted(self.result.summaries, key=lambda value: value.employee_id):
                self.calendar_employee.addItem(
                    f"{summary.employee_name} · {summary.employee_id}", summary.employee_id,
                )
            self.calendar_employee.addItem("Tất cả nhân viên", "__all__")
            self.calendar_employee.setEnabled(True)
            first = self.result.summaries[0]
            self.calendar_year, self.calendar_month = first.year, first.month
        self.calendar_employee.blockSignals(False)
        self._refresh_calendar_statuses()

    def _update_calendar_controls(self) -> None:
        employee_id = self.calendar_employee.currentData()
        if not employee_id:
            self.add_adjustment.setText("Nhập Excel để bắt đầu  →")
            self.calendar_inspector_hint.setText(
                "Chưa có nhân viên. Hãy nhập Excel để bắt đầu điều chỉnh.",
            )
        elif employee_id == "__all__":
            self.add_adjustment.setText("+  Thêm điều chỉnh")
            self.calendar_inspector_hint.setText("Chọn một nhân viên cụ thể để điều chỉnh.")
        else:
            self.add_adjustment.setText("+  Thêm điều chỉnh")
            self.calendar_inspector_hint.setText("Chọn một ngày để điều chỉnh.")

    def _refresh_calendar_statuses(self) -> None:
        self.calendar_statuses = {}
        self.calendar_notes = {}
        self.calendar_durations = {}
        employee_id = self.calendar_employee.currentData() if hasattr(self, "calendar_employee") else None
        if employee_id and employee_id != "__all__":
            status_display = {
                "work": ("Đi làm", "work"),
                "wfh": ("WFH", "wfh"),
                "leave": ("Nghỉ phép", "leave"),
                "unpaid": ("Nghỉ không lương", "issue"),
                "other": ("Cần xử lý", "issue"),
                "holiday": ("Ngày lễ", "holiday"),
                "paid_leave": ("Nghỉ hưởng lương", "leave"),
                "social_insurance": ("Nghỉ BHXH", "issue"),
            }
            for row in self.database.calendar_rows(employee_id, self.calendar_year, self.calendar_month):
                work_date = date.fromisoformat(row["work_date"])
                if (
                    row["status"] == "work" and not row["check_in"] and not row["check_out"]
                    and Decimal(row["credited_days"]) == 0 and not row["has_issue"]
                ):
                    # Template rows with no punch on a non-scheduled day are not a status.
                    continue
                text, tone = status_display.get(row["status"], ("Cần kiểm tra", "issue"))
                if row["has_issue"]:
                    text, tone = "Cần xử lý", "issue"
                elif row["late_minutes"] or row["early_minutes"]:
                    text, tone = "Cần kiểm tra", "warning"
                self.calendar_statuses[work_date] = (text, tone)
            for row in self.database.current_adjustments(employee_id, self.calendar_year, self.calendar_month):
                work_date = date.fromisoformat(row["work_date"])
                text, tone = status_display.get(row["status"], ("Cần xử lý", "issue"))
                if row["period"] in {"morning", "afternoon"} and row["status"] in {"wfh", "leave"}:
                    text = f"Đi làm + {text}"
                self.calendar_statuses[work_date] = (text, tone)
                if row["period"] in {"morning", "afternoon"}:
                    period_text = "buổi sáng" if row["period"] == "morning" else "buổi chiều"
                    automatic_note = f"{text.replace('Đi làm + ', '')} {period_text}"
                else:
                    automatic_note = text
                self.calendar_notes[work_date] = row["reason"] or automatic_note
                self.calendar_durations[work_date] = {
                    "full": "Cả ngày · 1,00", "morning": "Buổi sáng · 0,50", "afternoon": "Buổi chiều · 0,50",
                }.get(row["period"], "Cả ngày · 1,00")
        if hasattr(self, "calendar_table"):
            self._render_calendar()
            self._update_calendar_controls()

    def _select_calendar_date(self, selected: date) -> None:
        if self.selected_calendar_date in self.calendar_cells:
            previous = self.calendar_cells[self.selected_calendar_date]
            previous.setProperty("selected", False)
            previous.style().unpolish(previous)
            previous.style().polish(previous)
        self.selected_calendar_date = selected
        current = self.calendar_cells.get(selected)
        if current:
            current.setProperty("selected", True)
            current.style().unpolish(current)
            current.style().polish(current)

        weekdays = ("THỨ HAI", "THỨ BA", "THỨ TƯ", "THỨ NĂM", "THỨ SÁU", "THỨ BẢY", "CHỦ NHẬT")
        self.calendar_date_badge.setText(f"{selected:%d/%m/%Y}  ·  {weekdays[selected.weekday()]}")
        holiday_name = self.company_holidays.get(selected)
        if holiday_name:
            self.calendar_status.setCurrentText("Ngày lễ")
            self.calendar_note.setPlainText(holiday_name)
            enabled = False
        else:
            status_text = self.calendar_statuses.get(selected, ("Đi làm", "work"))[0]
            if "WFH" in status_text:
                display_status = "WFH"
            elif "Nghỉ phép" in status_text:
                display_status = "Nghỉ phép"
            else:
                display_status = status_text if status_text in {"Đi làm", "Nghỉ không lương"} else "Nghỉ không lương"
            self.calendar_status.setCurrentText(display_status)
            self.calendar_note.setPlainText(self.calendar_notes.get(selected, ""))
            employee_id = self.calendar_employee.currentData()
            enabled = bool(employee_id and employee_id != "__all__")
        self.calendar_duration.setCurrentText(self.calendar_durations.get(selected, "Cả ngày · 1,00"))
        self.calendar_status.setEnabled(enabled)
        self.calendar_duration.setEnabled(enabled)
        self.calendar_note.setReadOnly(not enabled)
        self.apply_adjustment.setEnabled(enabled)
        employee_id = self.calendar_employee.currentData()
        has_adjustment = bool(
            enabled and employee_id and any(
                date.fromisoformat(row["work_date"]) == selected
                for row in self.database.current_adjustments(employee_id, selected.year, selected.month)
            )
        )
        self.delete_adjustment_button.setEnabled(has_adjustment)
        self._update_calendar_controls()

    def _reset_calendar_inspector(self) -> None:
        self.calendar_date_badge.setText("CHƯA CHỌN NGÀY")
        self.calendar_status.setCurrentText("Đi làm")
        self.calendar_status.setEnabled(False)
        self.calendar_duration.setCurrentText("Cả ngày · 1,00")
        self.calendar_duration.setEnabled(False)
        self.calendar_note.clear()
        self.calendar_note.setReadOnly(True)
        self.apply_adjustment.setEnabled(False)
        self.delete_adjustment_button.setEnabled(False)

    def _focus_calendar_inspector(self) -> None:
        employee_id = self.calendar_employee.currentData()
        if not employee_id:
            self.navigation.setCurrentRow(1)
            show_popup(
                self,
                "Nhập dữ liệu chấm công trước",
                "Hãy chọn hoặc kéo thả file Excel. Sau khi tính công, danh sách nhân viên sẽ xuất hiện trên lịch.",
                "info",
            )
            return
        if employee_id == "__all__":
            show_popup(
                self, "Chọn một nhân viên", "Điều chỉnh WFH/phép phải gắn với một nhân viên cụ thể.", "info",
            )
            self.calendar_employee.setFocus()
            return
        if self.selected_calendar_date is None:
            show_popup(
                self,
                "Chọn ngày cần điều chỉnh",
                "Bấm vào một ô ngày trên lịch, sau đó chọn trạng thái và thời lượng ở bảng chi tiết.",
                "info",
            )
        else:
            self.calendar_status.setFocus()

    def _save_adjustment(self) -> None:
        if self.selected_calendar_date is None:
            show_popup(self, "Chưa chọn ngày", "Hãy chọn ngày cần điều chỉnh trên lịch.", "warning")
            return
        employee_id = self.calendar_employee.currentData()
        if not employee_id or employee_id == "__all__":
            show_popup(
                self,
                "Cần chọn một nhân viên",
                "Điều chỉnh cá nhân không thể áp dụng khi bộ lọc đang ở Tất cả nhân viên.",
                "warning",
            )
            return
        if self.selected_calendar_date in self.company_holidays:
            show_popup(
                self,
                "Không thể sửa ngày lễ tại đây",
                "Hãy chỉnh ngày lễ trong Cài đặt → Lịch chung công ty.",
                "warning",
            )
            return
        status_text = self.calendar_status.currentText()
        tone_by_status = {"Đi làm": "work", "WFH": "wfh", "Nghỉ phép": "leave", "Nghỉ không lương": "issue"}
        status_value = {
            "Đi làm": "work", "WFH": "wfh", "Nghỉ phép": "leave", "Nghỉ không lương": "unpaid",
        }[status_text]
        duration = self.calendar_duration.currentText()
        fraction = Decimal("1") if duration == "Cả ngày · 1,00" else Decimal("0.5")
        period = {
            "Cả ngày · 1,00": "full", "Buổi sáng · 0,50": "morning", "Buổi chiều · 0,50": "afternoon",
        }[duration]
        reason = self.calendar_note.toPlainText().strip()
        try:
            self.database.save_adjustment(
                employee_id, self.selected_calendar_date, status_value, fraction, period, reason,
            )
        except Exception as exc:
            show_popup(
                self, "Không thể lưu điều chỉnh", "Dữ liệu chưa được ghi vào cơ sở dữ liệu cục bộ.", "error", str(exc),
            )
            return
        self.calendar_statuses[self.selected_calendar_date] = (status_text, tone_by_status[status_text])
        self.calendar_notes[self.selected_calendar_date] = reason
        self.calendar_durations[self.selected_calendar_date] = duration
        selected = self.selected_calendar_date
        self._render_calendar()
        self._select_calendar_date(selected)
        show_popup(
            self,
            "Đã lưu điều chỉnh",
            f"{self.calendar_employee.currentText()} · {selected:%d/%m/%Y} · {status_text}",
            "success",
        )

    def _delete_adjustment(self) -> None:
        employee_id = self.calendar_employee.currentData()
        selected = self.selected_calendar_date
        if not employee_id or employee_id == "__all__" or selected is None:
            return
        try:
            deleted = self.database.delete_adjustment(employee_id, selected)
        except Exception as exc:
            show_popup(self, "Không thể xóa điều chỉnh", str(exc), "error")
            return
        if not deleted:
            show_popup(self, "Không có điều chỉnh", "Ngày này không có điều chỉnh thủ công để xóa.", "info")
            return
        self.calendar_statuses.pop(selected, None)
        self.calendar_notes.pop(selected, None)
        self.calendar_durations.pop(selected, None)
        self._refresh_calendar_statuses()
        self._select_calendar_date(selected)
        show_popup(self, "Đã xóa điều chỉnh", f"Đã khôi phục dữ liệu gốc ngày {selected:%d/%m/%Y}.", "success")

    def closeEvent(self, event) -> None:  # type: ignore[no-untyped-def]
        self.database.close()
        super().closeEvent(event)

    def _close_current_period(self) -> None:
        if not self.result or not self.result.summaries:
            show_popup(self, "Chưa có kết quả", "Hãy tính công và xử lý ngoại lệ trước khi chốt kỳ.", "warning")
            return
        first = self.result.summaries[0]
        if self.database.is_period_closed(first.year, first.month):
            show_popup(self, "Kỳ đã được chốt", "Dữ liệu kỳ này đang ở trạng thái chỉ đọc.", "info")
            return
        snapshot = {
            "year": first.year, "month": first.month,
            "employees": [{
                "employee_id": item.employee_id,
                "actual_days": str(item.actual_days),
                "finalized_days": str(item.finalized_days),
                "attendance_bonus": item.attendance_bonus,
            } for item in self.result.summaries],
        }
        version = self.database.close_period(
            first.year, first.month, snapshot, "HR chốt kỳ công trên TimeDesk", "local-user",
        )
        show_popup(
            self, "Đã chốt kỳ công",
            f"Tháng {first.month}/{first.year} đã được khóa ở phiên bản {version}. Mọi thay đổi tiếp theo sẽ bị chặn.",
            "success",
        )

    def _reopen_current_period(self) -> None:
        if not self.result or not self.result.summaries:
            show_popup(self, "Chưa chọn kỳ", "Hãy tính hoặc mở dữ liệu của kỳ cần thao tác.", "warning")
            return
        first = self.result.summaries[0]
        dialog = QDialog(self)
        dialog.setObjectName("formDialog")
        dialog.setWindowTitle("Mở lại kỳ công")
        dialog.setMinimumWidth(440)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.addWidget(label(f"Mở lại tháng {first.month}/{first.year}", "sectionTitle"))
        layout.addWidget(label("Thao tác được ghi audit và bắt buộc nhập lý do.", "sectionSubtitle"))
        reason = QTextEdit()
        reason.setFixedHeight(80)
        reason.setPlaceholderText("Lý do mở lại kỳ")
        layout.addWidget(reason)
        actions = QHBoxLayout()
        cancel = button("Hủy", "secondary")
        cancel.clicked.connect(dialog.reject)
        confirm = button("Mở lại kỳ", "primary")
        confirm.clicked.connect(dialog.accept)
        actions.addStretch()
        actions.addWidget(cancel)
        actions.addWidget(confirm)
        layout.addLayout(actions)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            version = self.database.reopen_period(
                first.year, first.month, reason.toPlainText().strip(), "local-user",
            )
        except Exception as exc:
            show_popup(self, "Không thể mở lại kỳ", str(exc), "error")
            return
        show_popup(self, "Đã mở lại kỳ", f"Phiên bản {version} đã được mở để hiệu chỉnh.", "success")

    def _export_company_report(self) -> None:
        year, month = self.calendar_year, self.calendar_month
        if self.result and self.result.summaries:
            year, month = self.result.summaries[0].year, self.result.summaries[0].month
        path, _ = QFileDialog.getSaveFileName(
            self, "Xuất báo cáo toàn công ty",
            f"MetaVision_TongHop_{year}-{month:02d}.xlsx", "Excel (*.xlsx)",
        )
        if not path:
            return
        try:
            output = self.service.export_company_report(year, month, path)
        except Exception as exc:
            show_popup(self, "Không thể xuất báo cáo", str(exc), "error")
            return
        show_popup(self, "Đã xuất báo cáo", "Báo cáo tổng hợp toàn công ty đã được tạo.", "success", str(output))

    def _backup_database(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu bản sao database", "MetaVision-TimeDesk-backup.db", "Database (*.db)",
        )
        if not path:
            return
        try:
            output = self.database.backup(path)
        except Exception as exc:
            show_popup(self, "Không thể sao lưu", str(exc), "error")
            return
        show_popup(self, "Sao lưu hoàn tất", "Database đã được sao lưu an toàn.", "success", str(output))

    def _restore_database(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Chọn bản sao database", "", "Database (*.db)")
        if not path:
            return
        destination = default_database_path()
        try:
            self.database.close()
            Database.restore(path, destination)
            self.database = Database(destination)
            self.service.database = self.database
        except Exception as exc:
            self.database = Database(destination)
            self.service.database = self.database
            show_popup(self, "Không thể phục hồi", str(exc), "error")
            return
        self._refresh_employees()
        show_popup(self, "Phục hồi hoàn tất", "Dữ liệu đã được nạp lại từ bản sao lưu.", "success")

    def _export(self) -> None:
        export_excel = self.export_excel_option.isChecked()
        export_pdf = self.export_pdf_option.isChecked()
        if not export_excel and not export_pdf:
            show_popup(
                self, "Chưa chọn định dạng", "Hãy chọn ít nhất một định dạng Excel hoặc PDF.", "warning",
            )
            return
        if not self.result:
            show_popup(
                self,
                "Chưa đủ điều kiện xuất",
                "Hãy tính dữ liệu kỳ công trước khi tạo báo cáo.",
                "warning",
            )
            return
        summaries = self._export_summaries()
        if not summaries:
            show_popup(
                self, "Không có dữ liệu trong phạm vi đã chọn",
                "Hãy chọn Tất cả nhân viên hoặc chọn một nhân viên có kết quả trong kỳ.", "warning",
            )
            return
        export_result = CalculationResult(self.result.preview, summaries)
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục xuất")
        if not folder:
            return
        try:
            paths: list[Path] = []
            if export_excel:
                paths.extend(self.service.export_all(export_result, folder))
            if export_pdf:
                paths.extend(self.service.export_pdfs(export_result, folder))
        except Exception as exc:
            show_popup(self, "Không thể xuất báo cáo", "Đã xảy ra lỗi khi tạo file đầu ra.", "error", str(exc))
            return
        show_popup(
            self,
            "Xuất báo cáo thành công",
            f"Đã tạo {len(paths)} file báo cáo và lưu lịch sử xuất trong cơ sở dữ liệu.",
            "success",
            "\n".join(str(path) for path in paths),
        )


LEGACY_STYLE = r"""
* { outline: none; }
QWidget { font-family: "Segoe UI", "Inter", sans-serif; font-size: 13px; color: #17304F; }
QWidget#root, QWidget#page, QWidget#pageContent, QStackedWidget#contentStack, QScrollArea, QScrollArea > QWidget > QWidget { background: #F4F7FB; }
QFrame#sidebar { background: #0A2442; border: none; }
QLabel[role="brandMeta"] { color: #9FB3CC; font-size: 10px; font-weight: 700; background: transparent; }
QLabel[role="brandProduct"] { color: white; font-size: 21px; font-weight: 700; background: transparent; }
QLabel[role="sideCaption"] { color: #7189A6; font-size: 10px; font-weight: 700; background: transparent; }
QFrame#sideDivider { background: #1A3A5D; border: none; }
QListWidget#navigation { background: transparent; border: none; color: #AFC0D4; padding: 0; }
QListWidget#navigation::item { border-radius: 10px; padding-left: 10px; margin: 1px 0; }
QListWidget#navigation::item:hover { background: #102F52; color: white; }
QListWidget#navigation::item:selected { background: #1769E0; color: white; font-weight: 600; }
QFrame#securityCard { background: #102F52; border: 1px solid #1D426B; border-radius: 12px; }
QLabel[role="securityTitle"] { color: #6FE0C6; font-size: 10px; font-weight: 700; background: transparent; }
QLabel[role="securityText"] { color: #AFC0D4; font-size: 11px; background: transparent; }
QLabel#avatar { color: #DCEAFF; background: #173C64; border: 1px solid #2A527D; border-radius: 19px; font-weight: 700; }
QLabel[role="sideUser"] { color: white; font-weight: 600; background: transparent; }
QLabel[role="sideMuted"] { color: #7E96B1; font-size: 11px; background: transparent; }
QLabel[role="eyebrow"] { color: #1769E0; font-size: 10px; font-weight: 800; }
QLabel[role="pageTitle"] { color: #102F57; font-size: 28px; font-weight: 700; }
QLabel[role="pageSubtitle"] { color: #718198; font-size: 13px; }
QLabel#periodBadge { color: #31506F; background: #E9F0F8; border: 1px solid #D8E3EF; border-radius: 9px; font-size: 11px; font-weight: 700; }
QFrame[card="true"] { background: white; border: 1px solid #DDE6F0; border-radius: 14px; }
QFrame[card="true"][stat="true"] { min-height: 110px; }
QFrame#hero { background: #0D3158; border: 1px solid #173F69; border-radius: 16px; }
QLabel#heroStatus { color: #6FE0C6; background: #123F65; border-radius: 7px; padding: 5px 9px; font-size: 10px; font-weight: 700; }
QLabel[role="heroTitle"] { color: white; font-size: 23px; font-weight: 700; background: transparent; }
QLabel[role="heroText"] { color: #B9CAE0; font-size: 12px; background: transparent; }
QLabel#progressStep { color: #829AB5; background: transparent; padding: 5px 8px; font-size: 11px; font-weight: 600; }
QLabel#progressStep[complete="true"] { color: white; }
QFrame#progressLine { background: #315270; border: none; }
QLabel[role="statTitle"], QLabel[role="fieldLabel"] { color: #7A8BA0; font-size: 10px; font-weight: 800; }
QLabel[role="statValue"] { color: #102F57; font-size: 27px; font-weight: 700; }
QLabel[role="statNote"], QLabel[role="fieldHint"] { color: #8A99AA; font-size: 11px; }
QLabel[role="sectionTitle"] { color: #183552; font-size: 17px; font-weight: 700; }
QLabel[role="sectionSubtitle"] { color: #7A8BA0; font-size: 12px; }
QFrame#workflowItem, QFrame#fileRow { background: #F8FAFD; border: 1px solid #E6EDF5; border-radius: 10px; }
QLabel#numberBadge { color: #1769E0; background: #EAF2FF; border-radius: 9px; font-size: 11px; font-weight: 700; }
QLabel[role="itemTitle"] { color: #183552; font-weight: 600; }
QLabel[role="itemNote"] { color: #7B8A9C; font-size: 11px; }
QFrame#policyCard { background: #F3F7FD; border: 1px solid #D6E3F3; }
QLabel[role="policyEyebrow"] { color: #1769E0; font-size: 10px; font-weight: 800; }
QLabel[role="policyTitle"] { color: #102F57; font-size: 18px; font-weight: 700; }
QLabel[role="policyText"] { color: #5B708A; font-size: 12px; }
QLabel[role="policyFootnote"] { color: #6C7E91; font-size: 11px; font-style: italic; }
QFrame#quotaRow { background: white; border: 1px solid #DCE6F1; border-radius: 10px; }
QLabel#quotaBadge { color: #1769E0; background: #EAF2FF; border-radius: 8px; padding: 6px 9px; font-size: 10px; font-weight: 800; }
QLabel#quotaBadge[tone="leave"] { color: #087E6A; background: #E7F7F3; }
QPushButton { min-height: 36px; border-radius: 9px; padding: 0 15px; font-weight: 600; }
QPushButton[role="primary"] { color: white; background: #1769E0; border: 1px solid #1769E0; }
QPushButton[role="primary"]:hover { background: #0E59C5; }
QPushButton[role="secondary"] { color: #234563; background: white; border: 1px solid #CFDBE8; }
QPushButton[role="secondary"]:hover { background: #F3F7FB; }
QPushButton[role="hero"] { color: #102F57; background: white; border: none; }
QPushButton[role="hero"]:hover { background: #EAF2FF; }
QPushButton[role="icon"] { color: #54708D; background: #F2F6FA; border: 1px solid #DCE5EF; padding: 0; font-size: 19px; }
QPushButton[role="popupClose"] { color: #718198; background: transparent; border: none; padding: 0; font-size: 22px; }
QPushButton[role="popupClose"]:hover { color: #17304F; background: #EEF3F8; }
QFrame#dropZone { background: #F8FBFF; border: 2px dashed #B8CBE1; border-radius: 15px; }
QLabel#dropIcon { color: #1769E0; font-size: 31px; background: #EAF2FF; border-radius: 28px; min-width: 56px; min-height: 56px; max-width: 56px; max-height: 56px; }
QLabel[role="dropTitle"] { color: #173A5E; font-size: 18px; font-weight: 700; }
QLabel[role="dropHint"] { color: #7A8BA0; font-size: 12px; }
QLabel[role="fileName"] { color: #173A5E; font-size: 15px; font-weight: 600; }
QLabel#softBadge { color: #4E6680; background: #EEF3F8; border-radius: 8px; padding: 5px 9px; font-size: 11px; font-weight: 600; }
QSpinBox, QComboBox, QTextEdit { color: #173A5E; background: white; border: 1px solid #CFDBE8; border-radius: 8px; padding: 7px 10px; min-height: 22px; }
QSpinBox:focus, QComboBox:focus, QTextEdit:focus { border: 1px solid #1769E0; }
QComboBox::drop-down { border: none; width: 26px; }
QTableWidget { background: white; alternate-background-color: #F8FAFC; border: 1px solid #E1E8F0; border-radius: 9px; color: #2D4864; selection-background-color: #E6F0FF; selection-color: #173A5E; }
QHeaderView::section { color: #61768D; background: #F2F6FA; border: none; border-bottom: 1px solid #DDE6EF; padding: 10px; font-size: 10px; font-weight: 800; }
QTableWidget::item { border: none; padding: 8px; }
QTableWidget#calendarTable::item { padding: 9px; border: 1px solid #EDF1F5; }
QTableWidget#calendarTable::item:selected { background: #EAF2FF; color: #174B85; }
QLabel#dateBadge { color: #1769E0; background: #EAF2FF; border-radius: 10px; padding: 12px; font-size: 12px; font-weight: 700; }
QFrame#reviewBanner { background: #F0F9F6; border: 1px solid #CDECE3; border-radius: 12px; }
QLabel#reviewIcon { color: white; background: #16A085; border-radius: 21px; font-size: 20px; font-weight: 700; }
QLabel[role="fileIcon"] { color: #1769E0; font-size: 23px; }
QLabel#sheetNumber { color: #31506F; background: #EDF3F8; border-radius: 7px; font-size: 10px; font-weight: 700; }
QLabel[role="check"] { color: #16A085; font-size: 16px; font-weight: 700; }
QFrame#checkRow { background: #F8FAFD; border: 1px solid #E6EDF5; border-radius: 9px; }
QTabWidget#settingsTabs::pane { background: white; border: 1px solid #DDE6F0; border-radius: 12px; top: -1px; }
QTabWidget#settingsTabs QTabBar::tab { color: #6C7E91; background: #EAF0F6; border: none; padding: 11px 18px; margin-right: 3px; }
QTabWidget#settingsTabs QTabBar::tab:selected { color: #1769E0; background: white; font-weight: 700; }
QLabel[role="settingValue"] { color: #102F57; font-size: 19px; font-weight: 700; }
QFrame#infoNotice { background: #EEF5FF; border: 1px solid #D6E7FF; border-radius: 10px; }
QFrame#policyNotice { background: #F0F9F6; border: 1px solid #CDECE3; border-radius: 10px; }
QLabel[role="infoIcon"] { color: #1769E0; font-size: 18px; }
QDialog { background: #F7F8FB; color: #24324A; }
QDialog#popupOverlay { background: transparent; }
QFrame#popupCard { background: white; border: 1px solid #D8E2ED; border-radius: 16px; }
QLabel[role="popupTitle"] { color: #102F57; font-size: 19px; font-weight: 700; }
QLabel[role="popupMessage"] { color: #5F7288; font-size: 13px; }
QLabel[role="popupDetails"] { color: #536A82; background: #F4F7FB; border: 1px solid #E0E8F0; border-radius: 8px; padding: 10px; font-size: 11px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #C6D2DF; min-height: 30px; border-radius: 5px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""


STYLE = r"""
* { outline: none; }
QWidget { font-family: "Segoe UI", "Inter", sans-serif; font-size: 13px; color: #293751; }
QWidget#root, QWidget#page, QWidget#pageContent, QStackedWidget#contentStack,
QScrollArea, QScrollArea > QWidget > QWidget { background: #F8F7FC; }

/* Pastel navigation rail */
QFrame#sidebar { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #F2F0FA, stop:1 #EDF4FA); border-right: 1px solid #DDE3EF; }
QFrame#brandPanel { background: #FFFFFF; border: 1px solid #E0E4F0; border-radius: 16px; }
QLabel#companyLogo { background: transparent; }
QLabel[role="productBadge"] { color: #5D68C7; background: #ECEEFD; border-radius: 7px; padding: 4px 8px; font-size: 10px; font-weight: 800; }
QLabel[role="productMeta"] { color: #95A0B3; font-size: 9px; font-weight: 700; }
QLabel[role="sideCaption"] { color: #8792A8; font-size: 10px; font-weight: 800; padding-left: 4px; }
QListWidget#navigation { background: transparent; border: none; color: #5E6B82; padding: 0; }
QListWidget#navigation::item { border: 1px solid transparent; border-radius: 11px; padding-left: 10px; margin: 1px 0; }
QListWidget#navigation::item:hover { background: #F9FAFD; border-color: #E1E5F0; color: #3D4B66; }
QListWidget#navigation::item:selected { background: #E5E8FB; border-color: #CCD2F4; color: #5260BE; font-weight: 700; }
QFrame#securityCard { background: #E8F7F2; border: 1px solid #C9E9DE; border-radius: 13px; }
QLabel[role="securityTitle"] { color: #368E7A; font-size: 10px; font-weight: 800; background: transparent; }
QLabel[role="securityText"] { color: #66877F; font-size: 11px; background: transparent; }
QFrame#userCard { background: rgba(255,255,255,185); border: 1px solid #E0E5EF; border-radius: 12px; }
QLabel#avatar { color: #5D68C7; background: #E6E9FC; border: 1px solid #CDD3F4; border-radius: 19px; font-weight: 800; }
QLabel[role="sideUser"] { color: #33415B; font-weight: 700; background: transparent; }
QLabel[role="sideMuted"] { color: #8D98AA; font-size: 11px; background: transparent; }

/* Typography and surfaces */
QLabel[role="eyebrow"] { color: #6975CE; font-size: 10px; font-weight: 800; }
QLabel[role="pageTitle"] { color: #273754; font-size: 28px; font-weight: 750; }
QLabel[role="pageSubtitle"] { color: #7E899E; font-size: 13px; }
QLabel#periodBadge { color: #59677E; background: #F0F1F9; border: 1px solid #DDE1EE; border-radius: 10px; font-size: 11px; font-weight: 700; }
QFrame[card="true"] { background: #FFFFFF; border: 1px solid #E2E4EF; border-radius: 15px; }
QFrame[card="true"][stat="true"] { min-height: 110px; }
QFrame[card="true"][stat="true"][tone="periwinkle"] { background: #F0F2FF; border-color: #DDE1FA; }
QFrame[card="true"][stat="true"][tone="lavender"] { background: #F6F0FF; border-color: #E6D9FA; }
QFrame[card="true"][stat="true"][tone="peach"] { background: #FFF4EA; border-color: #F6DFCB; }
QFrame[card="true"][stat="true"][tone="mint"] { background: #EBF8F4; border-color: #D0ECE3; }
QLabel[role="statTitle"], QLabel[role="fieldLabel"] { color: #7F8AA0; font-size: 10px; font-weight: 800; }
QLabel[role="statValue"] { color: #293957; font-size: 27px; font-weight: 750; }
QLabel[role="statNote"], QLabel[role="fieldHint"] { color: #8C97A9; font-size: 11px; }
QLabel[role="sectionTitle"] { color: #2B3B57; font-size: 17px; font-weight: 750; }
QLabel[role="sectionSubtitle"] { color: #8791A4; font-size: 12px; }
QLabel[role="itemTitle"] { color: #34435D; font-weight: 650; }
QLabel[role="itemNote"] { color: #8893A6; font-size: 11px; }

/* Pastel dashboard */
QFrame#hero { background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #E9EDFF, stop:0.55 #F1ECFC, stop:1 #FBEFF4); border: 1px solid #D9DBF0; border-radius: 17px; }
QLabel#heroStatus { color: #317F6E; background: #DDF3EC; border-radius: 7px; padding: 5px 9px; font-size: 10px; font-weight: 800; }
QLabel[role="heroTitle"] { color: #293957; font-size: 23px; font-weight: 750; background: transparent; }
QLabel[role="heroText"] { color: #6E7890; font-size: 12px; background: transparent; }
QLabel#progressStep { color: #9299AE; background: transparent; padding: 5px 8px; font-size: 11px; font-weight: 650; }
QLabel#progressStep[complete="true"] { color: #5B67C5; }
QFrame#progressLine { background: #CBCFE2; border: none; }
QFrame#workflowItem, QFrame#fileRow { background: #FAFAFE; border: 1px solid #E7E7F1; border-radius: 11px; }
QLabel#numberBadge { color: #6672CA; background: #EDEFFD; border-radius: 9px; font-size: 11px; font-weight: 800; }
QFrame#policyCard { background: #F3F0FA; border: 1px solid #E0DAF0; }
QLabel[role="policyEyebrow"] { color: #7C67BD; font-size: 10px; font-weight: 800; }
QLabel[role="policyTitle"] { color: #323E59; font-size: 18px; font-weight: 750; }
QLabel[role="policyText"] { color: #727E93; font-size: 12px; }
QLabel[role="policyFootnote"] { color: #8791A3; font-size: 11px; font-style: italic; }
QFrame#quotaRow { background: rgba(255,255,255,210); border: 1px solid #E3DFEE; border-radius: 10px; }
QLabel#quotaBadge { color: #5E69C2; background: #E8EBFC; border-radius: 8px; padding: 6px 9px; font-size: 10px; font-weight: 800; }
QLabel#quotaBadge[tone="leave"] { color: #388B78; background: #DFF3EC; }

/* Controls */
QPushButton { min-height: 36px; border-radius: 10px; padding: 0 15px; font-weight: 650; }
QPushButton[role="primary"] { color: white; background: #6D78D2; border: 1px solid #6D78D2; }
QPushButton[role="primary"]:hover { background: #5D68C5; }
QPushButton[role="secondary"] { color: #59677F; background: #FFFFFF; border: 1px solid #D6DAE7; }
QPushButton[role="secondary"]:hover { background: #F5F4FB; border-color: #C9CDE0; }
QPushButton[role="hero"] { color: #5661BD; background: #FFFFFF; border: 1px solid #D5D8EC; }
QPushButton[role="hero"]:hover { background: #F8F7FD; }
QPushButton[role="icon"] { color: #6E7890; background: #F3F2F8; border: 1px solid #E0E1EB; padding: 0; font-size: 19px; }
QPushButton[role="popupClose"] { color: #8B94A6; background: transparent; border: none; padding: 0; font-size: 22px; }
QPushButton[role="popupClose"]:hover { color: #43506A; background: #F0F0F6; }
QSpinBox, QComboBox, QTextEdit { color: #3B4962; background: #FFFFFF; border: 1px solid #D8DCE8; border-radius: 9px; padding: 7px 10px; min-height: 22px; }
QSpinBox:focus, QComboBox:focus, QTextEdit:focus { border: 1px solid #8A93D8; }
QComboBox::drop-down { border: none; width: 26px; }

/* Import, review and export */
QFrame#dropZone { background: #F6F3FD; border: 2px dashed #C8C5E6; border-radius: 16px; }
QLabel#dropIcon { color: #6874CC; background: #E8EAFB; border-radius: 28px; min-width: 56px; min-height: 56px; max-width: 56px; max-height: 56px; font-size: 31px; }
QLabel[role="dropTitle"] { color: #35435E; font-size: 18px; font-weight: 750; }
QLabel[role="dropHint"] { color: #8791A4; font-size: 12px; }
QLabel[role="fileName"] { color: #394861; font-size: 15px; font-weight: 650; }
QLabel#softBadge { color: #667087; background: #F0F1F6; border-radius: 8px; padding: 5px 9px; font-size: 11px; font-weight: 650; }
QFrame#reviewBanner, QFrame#policyNotice { background: #EAF8F3; border: 1px solid #CDEADF; border-radius: 12px; }
QLabel#reviewIcon { color: white; background: #69BBA6; border-radius: 21px; font-size: 20px; font-weight: 800; }
QFrame#checkRow { background: #FAFAFD; border: 1px solid #E7E7F0; border-radius: 9px; }
QLabel[role="fileIcon"] { color: #6874CC; font-size: 23px; }
QLabel#sheetNumber { color: #626DAF; background: #ECEEFA; border-radius: 7px; font-size: 10px; font-weight: 800; }
QLabel[role="check"] { color: #58AD98; font-size: 16px; font-weight: 800; }

/* Tables and calendar badges */
QTableWidget { background: #FFFFFF; alternate-background-color: #FBFAFD; border: 1px solid #E3E5EE; border-radius: 10px; color: #44516A; selection-background-color: #EEEFFD; selection-color: #3B4862; }
QHeaderView::section { color: #6D7890; background: #F1F0F7; border: none; border-bottom: 1px solid #E1E2EB; padding: 10px; font-size: 10px; font-weight: 800; }
QTableWidget::item { border: none; padding: 8px; }
QTableWidget#calendarTable::item { padding: 0; border: 1px solid #EEEFF4; }
QWidget#calendarCell { background: #FFFFFF; border: none; }
QWidget#calendarCell[weekend="true"] { background: #FBFAFD; }
QWidget#calendarCell[tone="work"] { background: #EEF0FC; border: 1px solid #DDE1F7; }
QWidget#calendarCell[tone="wfh"] { background: #F2EAF9; border: 1px solid #E5D8F1; }
QWidget#calendarCell[tone="leave"] { background: #E4F5EF; border: 1px solid #CEEADF; }
QWidget#calendarCell[tone="issue"] { background: #FAE8EC; border: 1px solid #F0D3DA; }
QWidget#calendarCell[tone="warning"] { background: #FBEEDD; border: 1px solid #F1DDC4; }
QWidget#calendarCell[tone="holiday"] { background: #F8DDE4; border: 1px solid #EDC5CF; }
QLabel#calendarDay { color: #495873; background: transparent; font-size: 12px; font-weight: 650; }
QLabel#calendarDay[tone="work"] { color: #5363B5; }
QLabel#calendarDay[tone="wfh"] { color: #765BB2; }
QLabel#calendarDay[tone="leave"] { color: #34816F; }
QLabel#calendarDay[tone="issue"], QLabel#calendarDay[tone="holiday"] { color: #B34F65; }
QLabel#calendarDay[tone="warning"] { color: #9B6533; }
QLabel#legendBadge { border-radius: 7px; padding: 3px 7px; font-size: 9px; font-weight: 800; }
QLabel#legendBadge { padding: 5px 9px; font-size: 10px; }
QLabel#legendBadge[tone="work"] { color: #5363B5; background: #E7EAFB; }
QLabel#legendBadge[tone="wfh"] { color: #765BB2; background: #F0E7FA; }
QLabel#legendBadge[tone="leave"] { color: #34816F; background: #DFF3EC; }
QLabel#legendBadge[tone="issue"] { color: #B3576A; background: #F9E3E8; }
QLabel#legendBadge[tone="holiday"] { color: #A9465B; background: #F5D7DF; }
QLabel#dateBadge { color: #5F69C3; background: #EAECFB; border-radius: 10px; padding: 12px; font-size: 12px; font-weight: 800; }

/* Settings and dialogs */
QTabWidget#settingsTabs::pane { background: #FFFFFF; border: 1px solid #E1E3ED; border-radius: 13px; top: -1px; }
QTabWidget#settingsTabs QTabBar::tab { color: #7C879B; background: #ECECF4; border: none; padding: 11px 18px; margin-right: 3px; }
QTabWidget#settingsTabs QTabBar::tab:selected { color: #5E69C4; background: #FFFFFF; font-weight: 750; }
QLabel[role="settingValue"] { color: #34425D; font-size: 19px; font-weight: 750; }
QFrame#infoNotice { background: #EEF0FC; border: 1px solid #D9DDF3; border-radius: 10px; }
QLabel[role="infoIcon"] { color: #6874CC; font-size: 18px; }
QDialog { background: #F7F8FB; color: #24324A; }
QDialog#popupOverlay { background: transparent; }
QFrame#popupCard { background: #FFFFFF; border: 1px solid #E0E2EC; border-radius: 17px; }
QLabel[role="popupTitle"] { color: #34425C; font-size: 19px; font-weight: 750; }
QLabel[role="popupMessage"] { color: #6F7B91; font-size: 13px; }
QLabel[role="popupDetails"] { color: #637087; background: #F5F4F9; border: 1px solid #E4E3EB; border-radius: 8px; padding: 10px; font-size: 11px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #C9C9DC; min-height: 30px; border-radius: 5px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""


ENTERPRISE_STYLE = r"""
* { outline: none; }
QWidget { font-family: "Segoe UI", "Inter", sans-serif; font-size: 13px; color: #24324A; }
QWidget#root, QWidget#page, QWidget#pageContent, QStackedWidget#contentStack,
QScrollArea, QScrollArea > QWidget > QWidget { background: #F5F6F8; }

QFrame#sidebar { background: #FFFFFF; border-right: 1px solid #E2E6EC; }
QFrame#brandPanel { background: #F8F9FB; border: 1px solid #E5E8EE; border-radius: 12px; }
QLabel#companyLogo { background: transparent; }
QLabel[role="productBadge"] { color: #4054B2; background: #E9EDFF; border-radius: 5px; padding: 4px 8px; font-size: 9px; font-weight: 800; }
QLabel[role="productMeta"] { color: #8A94A6; font-size: 9px; font-weight: 700; }
QLabel[role="sideCaption"] { color: #929BAA; font-size: 9px; font-weight: 800; padding: 3px 4px; }
QListWidget#navigation { background: transparent; border: none; color: #536174; padding: 0; }
QListWidget#navigation::item { border: 1px solid transparent; border-radius: 8px; padding-left: 12px; margin: 1px 0; }
QListWidget#navigation::item:hover { background: #F5F6F9; color: #26354D; }
QListWidget#navigation::item:selected { background: #EEF1FF; border-color: #DCE2FF; color: #3449A4; font-weight: 700; }
QFrame#userCard { background: #F8F9FB; border: 1px solid #E5E8EE; border-radius: 10px; }
QLabel#avatar { color: #3F51B5; background: #E8ECFF; border: 1px solid #D5DCFF; border-radius: 19px; font-weight: 800; }
QLabel#employeeAvatarLarge { color: #4054B2; background: #E9EDFF; border: 1px solid #D7DEFA; border-radius: 26px; font-size: 15px; font-weight: 800; }
QFrame#employeeYearBox { background: #F7F8FA; border: 1px solid #E1E5EB; border-radius: 8px; }
QFrame#employeeMetric { background: #F8F9FB; border: 1px solid #E4E7ED; border-left: 3px solid #6172C9; border-radius: 8px; }
QFrame#employeeMetric[tone="mint"] { border-left-color: #4A9A87; }
QFrame#employeeMetric[tone="lavender"] { border-left-color: #8874C7; }
QFrame#employeeMetric[tone="peach"] { border-left-color: #C98A52; }
QLabel[role="employeeMetricLabel"] { color: #858FA0; font-size: 8px; font-weight: 800; }
QLabel[role="employeeMetricValue"] { color: #26364F; font-size: 19px; font-weight: 750; }
QFrame#profileField { background: #F8F9FB; border: 1px solid #E5E8EE; border-radius: 8px; min-height: 58px; }
QLabel[role="sideUser"] { color: #2C3A50; font-weight: 700; background: transparent; }
QLabel[role="sideMuted"] { color: #929BAA; font-size: 11px; background: transparent; }

QLabel[role="eyebrow"] { color: #5365C4; font-size: 9px; font-weight: 800; }
QLabel[role="pageTitle"] { color: #1E2D45; font-size: 28px; font-weight: 750; }
QLabel[role="pageSubtitle"] { color: #748096; font-size: 13px; }
QLabel#periodBadge { color: #4E5E75; background: #FFFFFF; border: 1px solid #DDE2EA; border-radius: 8px; font-size: 11px; font-weight: 700; }
QFrame[card="true"] { background: #FFFFFF; border: 1px solid #E1E5EB; border-radius: 12px; }
QFrame[card="true"][stat="true"] { min-height: 108px; border-top: 3px solid #D9DDEA; }
QFrame[card="true"][stat="true"][tone="periwinkle"] { border-top-color: #6172C9; }
QFrame[card="true"][stat="true"][tone="lavender"] { border-top-color: #8874C7; }
QFrame[card="true"][stat="true"][tone="peach"] { border-top-color: #C98A52; }
QFrame[card="true"][stat="true"][tone="mint"] { border-top-color: #4A9A87; }
QLabel[role="statTitle"], QLabel[role="fieldLabel"] { color: #7E899B; font-size: 9px; font-weight: 800; }
QLabel[role="statValue"] { color: #21314B; font-size: 27px; font-weight: 750; }
QLabel[role="statNote"], QLabel[role="fieldHint"] { color: #8B95A5; font-size: 11px; }
QLabel[role="sectionTitle"] { color: #26364F; font-size: 17px; font-weight: 750; }
QLabel[role="sectionSubtitle"] { color: #7F8A9C; font-size: 12px; }
QLabel[role="itemTitle"] { color: #304058; font-weight: 650; }
QLabel[role="itemNote"] { color: #8490A2; font-size: 11px; }

QFrame#hero { background: #FFFFFF; border: 1px solid #DDE2EA; border-left: 4px solid #5365C4; border-radius: 12px; }
QLabel#heroStatus { color: #267863; background: #E6F4EF; border-radius: 5px; padding: 5px 8px; font-size: 9px; font-weight: 800; }
QLabel[role="heroTitle"] { color: #21314A; font-size: 22px; font-weight: 750; background: transparent; }
QLabel[role="heroText"] { color: #6F7B90; font-size: 12px; background: transparent; }
QLabel#progressStep { color: #8A94A5; background: transparent; padding: 5px 8px; font-size: 11px; font-weight: 650; }
QLabel#progressStep[complete="true"] { color: #4054B2; }
QFrame#progressLine { background: #DDE2EA; border: none; }
QFrame#workflowItem, QFrame#fileRow, QFrame#checkRow { background: #F8F9FB; border: 1px solid #E5E8EE; border-radius: 8px; }
QLabel#numberBadge, QLabel#sheetNumber { color: #4054B2; background: #E9EDFF; border-radius: 6px; font-size: 10px; font-weight: 800; }
QFrame#policyCard { background: #FFFFFF; border: 1px solid #E1E5EB; }
QLabel[role="policyEyebrow"] { color: #5365C4; font-size: 9px; font-weight: 800; }
QLabel[role="policyTitle"] { color: #26364F; font-size: 18px; font-weight: 750; }
QLabel[role="policyText"] { color: #6F7C90; font-size: 12px; }
QLabel[role="policyFootnote"] { color: #818C9E; font-size: 11px; }
QFrame#quotaRow { background: #F8F9FB; border: 1px solid #E5E8EE; border-radius: 8px; }
QLabel#quotaBadge { color: #4054B2; background: #E9EDFF; border-radius: 6px; padding: 6px 9px; font-size: 10px; font-weight: 800; }
QLabel#quotaBadge[tone="leave"] { color: #287B68; background: #E5F3EF; }

QPushButton { min-height: 36px; border-radius: 7px; padding: 0 15px; font-weight: 650; }
QPushButton[role="primary"] { color: #FFFFFF; background: #4E60BC; border: 1px solid #4E60BC; }
QPushButton[role="primary"]:hover { background: #4253AA; }
QPushButton[role="primary"]:pressed { background: #374797; }
QPushButton[role="primary"]:disabled { color: #A5ADBC; background: #ECEEF2; border-color: #E0E3E8; }
QPushButton[role="secondary"] { color: #40506A; background: #FFFFFF; border: 1px solid #D5DBE4; }
QPushButton[role="secondary"]:hover { color: #4054B2; background: #F2F4FF; border-color: #BBC4EB; }
QPushButton[role="secondary"]:pressed { background: #E8EBFA; }
QPushButton[role="hero"] { color: #4054B2; background: #FFFFFF; border: 1px solid #CDD5F2; }
QPushButton[role="icon"] { color: #526078; background: #F7F8FA; border: 1px solid #DDE2E9; padding: 0; font-size: 18px; }
QPushButton[role="monthNav"] { color: #4C5DB7; background: #FFFFFF; border: 1px solid #D8DEEE; border-radius: 7px; padding: 0; font-size: 17px; font-weight: 800; }
QPushButton[role="monthNav"]:hover { background: #EEF1FF; border-color: #AEB8E3; }
QPushButton[role="monthNav"]:pressed { background: #E2E6FA; }
QPushButton[role="monthNav"]:disabled { color: #B5BDCA; background: #F3F4F6; border-color: #E5E7EB; }
QPushButton[role="popupClose"] { color: #7D8798; background: transparent; border: none; padding: 0; font-size: 22px; }
QFrame#monthNavGroup { background: #F4F6FA; border: 1px solid #E0E4EC; border-radius: 10px; }
QLabel#calendarMonthLabel { color: #2D3E58; background: transparent; font-size: 14px; font-weight: 750; }
QSpinBox, QComboBox, QDateEdit, QLineEdit, QTextEdit { color: #34435A; background: #FFFFFF; border: 1px solid #D5DBE4; border-radius: 7px; padding: 7px 10px; min-height: 22px; selection-background-color: #DDE3FF; selection-color: #243654; }
QSpinBox:hover, QComboBox:hover, QDateEdit:hover, QLineEdit:hover, QTextEdit:hover { border-color: #B8C1DE; background: #FDFDFF; }
QSpinBox:focus, QComboBox:focus, QDateEdit:focus, QLineEdit:focus, QTextEdit:focus { border: 1px solid #6373C8; background: #FFFFFF; }
QComboBox { padding-right: 36px; }
QComboBox#periodSelect { min-height: 28px; font-weight: 700; color: #34466A; background: #FAFBFF; border-color: #C9D0E8; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 32px; background: #F1F3FC; border: none; border-left: 1px solid #D9DEED; border-top-right-radius: 7px; border-bottom-right-radius: 7px; }
QComboBox::down-arrow { image: url(__CHEVRON_DOWN__); width: 14px; height: 14px; }
QComboBox QAbstractItemView { color: #34435A; background-color: #FFFFFF; border: 1px solid #CCD3E4; border-radius: 8px; padding: 6px; outline: 0; selection-color: #2D3E68; selection-background-color: #E9EDFF; }
QComboBox QAbstractItemView::item { min-height: 30px; padding: 6px 10px; border-radius: 5px; }
QComboBox QAbstractItemView::item:hover { color: #344AA0; background: #F1F3FF; }
QSpinBox::up-button, QSpinBox::down-button { subcontrol-origin: border; width: 24px; background: #F3F5FA; border-left: 1px solid #D9DEEA; }
QSpinBox::up-button { subcontrol-position: top right; border-top-right-radius: 7px; }
QSpinBox::down-button { subcontrol-position: bottom right; border-bottom-right-radius: 7px; }
QDateEdit::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 30px; background: #F1F3FC; border: none; border-left: 1px solid #D9DEED; }
QCheckBox { color: #40506A; spacing: 8px; font-weight: 650; }
QFrame#pdfOutputRow { background: #F3F5FF; border: 1px solid #DDE2FA; border-radius: 8px; }
QFrame#reportPreviewCard { background: #FFFFFF; }
QLabel#exportStateBadge { color: #4054B2; background: #E9EDFF; border: 1px solid #D9E0FB; border-radius: 6px; padding: 5px 8px; font-size: 8px; font-weight: 800; }
QFrame#previewMetric { background: #F7F8FA; border: 1px solid #E4E7ED; border-radius: 7px; }
QLabel[role="previewMetricValue"] { color: #26364F; font-size: 16px; font-weight: 750; }
QFrame#previewSheetRow { background: #F8F9FB; border: 1px solid #E5E8EE; border-radius: 7px; }
QLabel[role="previewFootnote"] { color: #8A94A5; font-size: 10px; padding: 4px 2px; }

QFrame#dropZone { background: #FAFBFC; border: 2px dashed #C8CFDA; border-radius: 12px; }
QFrame#dropZone:hover { background: #F5F7FF; border-color: #8693D4; }
QLabel#dropIcon { color: #4E60BC; background: #E9EDFF; border-radius: 26px; min-width: 52px; min-height: 52px; max-width: 52px; max-height: 52px; font-size: 28px; }
QLabel[role="dropTitle"] { color: #2A3A52; font-size: 17px; font-weight: 750; }
QLabel[role="dropHint"] { color: #7B879A; font-size: 12px; }
QLabel[role="fileName"] { color: #2C3C54; font-size: 15px; font-weight: 650; }
QLabel#softBadge { color: #5D6A7F; background: #EEF0F3; border-radius: 6px; padding: 5px 9px; font-size: 10px; font-weight: 650; }
QFrame#reviewBanner, QFrame#policyNotice { background: #ECF6F2; border: 1px solid #D4E9E1; border-radius: 9px; }
QLabel#reviewIcon { color: #FFFFFF; background: #4A9A87; border-radius: 21px; font-size: 20px; font-weight: 800; }
QLabel[role="fileIcon"] { color: #4E60BC; font-size: 22px; }
QLabel[role="check"] { color: #3E927E; font-size: 16px; font-weight: 800; }

QTableWidget { background: #FFFFFF; alternate-background-color: #FAFBFC; border: 1px solid #E1E5EB; border-radius: 8px; color: #3E4D64; selection-background-color: #EEF1FF; selection-color: #26364E; }
QHeaderView::section { color: #69758A; background: #F4F5F7; border: none; border-bottom: 1px solid #E1E5EB; padding: 10px; font-size: 9px; font-weight: 800; }
QTableWidget::item { border: none; padding: 8px; }
QTableWidget#calendarTable::item { padding: 0; border: 1px solid #ECEFF3; }
QFrame#calendarCell { background: #FFFFFF; border: 1px solid #ECEFF3; }
QFrame#calendarCell[weekend="true"] { background: #FAFBFC; }
QFrame#calendarCell[tone="work"] { background: #F0F3FF; border-color: #DCE2FA; }
QFrame#calendarCell[tone="wfh"] { background: #F3F0FA; border-color: #E2DBEF; }
QFrame#calendarCell[tone="leave"] { background: #EAF5F1; border-color: #D3E8E0; }
QFrame#calendarCell[tone="issue"] { background: #F9ECEF; border-color: #EED9DE; }
QFrame#calendarCell[tone="warning"] { background: #FBF1E6; border-color: #EEDFCF; }
QFrame#calendarCell[tone="holiday"] { background: #F7E5EA; border-color: #EACCD4; }
QFrame#calendarCell[selected="true"] { border: 2px solid #4E60BC; }
QLabel#calendarDay { color: #42516A; background: transparent; font-size: 12px; font-weight: 700; }
QLabel#calendarDay[tone="work"] { color: #4054B2; }
QLabel#calendarDay[tone="wfh"] { color: #765EAA; }
QLabel#calendarDay[tone="leave"] { color: #267A67; }
QLabel#calendarDay[tone="issue"], QLabel#calendarDay[tone="holiday"] { color: #A8495D; }
QLabel#calendarDay[tone="warning"] { color: #996331; }
QLabel#legendBadge { border-radius: 5px; padding: 5px 9px; font-size: 9px; font-weight: 800; }
QLabel#legendBadge[tone="work"] { color: #4054B2; background: #E9EDFF; }
QLabel#legendBadge[tone="wfh"] { color: #765EAA; background: #F0EBF8; }
QLabel#legendBadge[tone="leave"] { color: #267A67; background: #E4F2ED; }
QLabel#legendBadge[tone="issue"] { color: #A8495D; background: #F7E6EA; }
QLabel#legendBadge[tone="holiday"] { color: #A8495D; background: #F3DCE2; }
QLabel#dateBadge { color: #3F51B5; background: #EEF1FF; border-radius: 8px; padding: 12px; font-size: 11px; font-weight: 800; }

QTabWidget#settingsTabs::pane { background: #FFFFFF; border: 1px solid #E1E5EB; border-radius: 10px; top: -1px; }
QTabWidget#settingsTabs QTabBar::tab { color: #6F7A8C; background: #F0F2F5; border: none; padding: 11px 18px; margin-right: 2px; }
QTabWidget#settingsTabs QTabBar::tab:selected { color: #4054B2; background: #FFFFFF; font-weight: 750; }
QLabel[role="settingValue"] { color: #273750; font-size: 19px; font-weight: 750; }
QFrame#infoNotice { background: #F0F3FF; border: 1px solid #DCE2FA; border-radius: 8px; }
QLabel[role="infoIcon"] { color: #4E60BC; font-size: 18px; }
QDialog { background: #F7F8FB; color: #24324A; }
QDialog#popupOverlay { background: transparent; }
QDialog#formDialog QLabel { background: transparent; }
QMessageBox, QFileDialog { background: #F7F8FB; color: #24324A; }
QFileDialog QListView, QFileDialog QTreeView,
QListView, QTreeView { color: #34435A; background: #FFFFFF; border: 1px solid #DDE2E9; selection-color: #26364E; selection-background-color: #E9EDFF; }
QMenu { color: #34435A; background: #FFFFFF; border: 1px solid #D5DBE4; border-radius: 7px; padding: 6px; }
QMenu::item { min-height: 28px; padding: 5px 22px 5px 10px; border-radius: 5px; }
QMenu::item:selected { color: #3449A4; background: #EEF1FF; }
QMenu::separator { height: 1px; background: #E6E9EF; margin: 5px 8px; }
QCalendarWidget { color: #34435A; background: #FFFFFF; }
QCalendarWidget QWidget#qt_calendar_navigationbar { background: #F1F3FC; border-bottom: 1px solid #DDE2EA; }
QCalendarWidget QToolButton { color: #40506A; background: transparent; border: none; border-radius: 6px; min-height: 30px; padding: 4px 8px; font-weight: 700; }
QCalendarWidget QToolButton:hover { color: #4054B2; background: #E9EDFF; }
QCalendarWidget QToolButton#qt_calendar_prevmonth { qproperty-icon: url(__CHEVRON_LEFT__); qproperty-iconSize: 14px 14px; }
QCalendarWidget QToolButton#qt_calendar_nextmonth { qproperty-icon: url(__CHEVRON_RIGHT__); qproperty-iconSize: 14px 14px; }
QCalendarWidget QAbstractItemView { color: #34435A; background: #FFFFFF; selection-color: #26364E; selection-background-color: #DDE3FF; alternate-background-color: #FAFBFC; }
QCalendarWidget QSpinBox { color: #34435A; background: #FFFFFF; selection-background-color: #DDE3FF; }
QToolTip { color: #FFFFFF; background: #34435A; border: 1px solid #34435A; padding: 5px 8px; }
QFrame#popupCard { background: #FFFFFF; border: 1px solid #DDE2E9; border-radius: 13px; }
QLabel[role="popupTitle"] { color: #25354D; font-size: 19px; font-weight: 750; }
QLabel[role="popupMessage"] { color: #68758A; font-size: 13px; }
QLabel[role="popupDetails"] { color: #59677C; background: #F5F6F8; border: 1px solid #E2E5EA; border-radius: 7px; padding: 10px; font-size: 11px; }
QScrollBar:vertical { background: transparent; width: 9px; margin: 2px; }
QScrollBar::handle:vertical { background: #C5CBD5; min-height: 30px; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""
