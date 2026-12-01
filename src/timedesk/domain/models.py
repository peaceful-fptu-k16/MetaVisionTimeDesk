from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal
from enum import StrEnum


class WorkStatus(StrEnum):
    WORK = "work"
    WFH = "wfh"
    LEAVE = "leave"
    UNPAID = "unpaid"
    OTHER = "other"
    HOLIDAY = "holiday"
    PAID_LEAVE = "paid_leave"
    SOCIAL_INSURANCE = "social_insurance"


class RequestStatus(StrEnum):
    DRAFT = "draft"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class RequestType(StrEnum):
    ANNUAL_LEAVE = "annual_leave"
    WFH = "wfh"
    PAID_PERSONAL = "paid_personal"
    SOCIAL_INSURANCE = "social_insurance"
    UNPAID = "unpaid"
    MATERNITY = "maternity"
    PRENATAL = "prenatal"
    SICK = "sick"
    CHILD_SICK = "child_sick"
    MARRIAGE = "marriage"
    CHILD_MARRIAGE = "child_marriage"
    BEREAVEMENT = "bereavement"
    FEMALE_EARLY_LEAVE = "female_early_leave"
    CHILDCARE = "childcare"
    COMPANY_WELFARE = "company_welfare"


@dataclass(frozen=True, slots=True)
class Issue:
    code: str
    message: str
    severity: str = "error"


@dataclass(frozen=True, slots=True)
class AttendanceRecord:
    employee_id: str
    employee_name: str
    work_date: date
    check_in: time | None
    check_out: time | None
    weekday_label: str = ""
    source_file: str = ""
    source_row: int | None = None


@dataclass(frozen=True, slots=True)
class Adjustment:
    employee_id: str
    work_date: date
    status: WorkStatus
    fraction: Decimal = Decimal("1")
    period: str = "full"
    reason: str = ""
    confirmed: bool = True

    def __post_init__(self) -> None:
        if self.fraction not in {Decimal("0.5"), Decimal("1")}:
            raise ValueError("Adjustment fraction must be 0.5 or 1")
        if self.period not in {"full", "morning", "afternoon"}:
            raise ValueError("Adjustment period is invalid")


@dataclass(slots=True)
class CompanyCalendar:
    moved_workdays: dict[date, date] = field(default_factory=dict)
    extra_workdays: set[date] = field(default_factory=set)
    holidays: set[date] = field(default_factory=set)

    def validate(self) -> list[Issue]:
        issues: list[Issue] = []
        targets = list(self.moved_workdays.values())
        if len(targets) != len(set(targets)):
            issues.append(Issue("calendar_duplicate_target", "Nhiều ngày được chuyển tới cùng một ngày."))
        for source, target in self.moved_workdays.items():
            seen = {source}
            current = target
            while current in self.moved_workdays:
                if current in seen:
                    issues.append(Issue("calendar_cycle", f"Phát hiện vòng lặp đổi ngày tại {current}."))
                    break
                seen.add(current)
                current = self.moved_workdays[current]
            if source == target:
                issues.append(Issue("calendar_same_day", f"Ngày nguồn và đích trùng nhau: {source}."))
        return issues

    def is_workday(self, value: date) -> bool:
        if value in self.moved_workdays:
            return False
        if value in self.moved_workdays.values() or value in self.extra_workdays:
            return True
        if value in self.holidays:
            return False
        return value.weekday() < 5


@dataclass(frozen=True, slots=True)
class RuleConfig:
    work_start: time = time(9, 0)
    lunch_start: time = time(12, 0)
    lunch_end: time = time(13, 15)
    standard_end: time = time(18, 15)
    early_leave_threshold: time = time(16, 0)
    late_secondary_threshold: time = time(9, 30)
    rounding_minutes: int = 5
    standard_day_minutes: int = 480
    attendance_bonus: int = 300_000
    bonus_max_late_count: int = 3
    annual_leave_entitlement: Decimal = Decimal("12")
    monthly_leave_accrual: Decimal = Decimal("1")
    annual_wfh_entitlement: Decimal = Decimal("12")
    monthly_wfh_limit: Decimal = Decimal("3")
    monthly_leave_limit: Decimal = Decimal("3")


@dataclass(frozen=True, slots=True)
class EmployeePolicy:
    """Effective employee facts used by the engine; no annual account is created."""

    company_start_date: date | None = None
    contract_start_date: date | None = None
    gender: str = ""
    childcare_from: date | None = None
    childcare_to: date | None = None
    protected_early_leave_dates: frozenset[date] = frozenset()

    def standard_minutes_on(self, work_date: date, default: int = 480) -> int:
        if (
            self.childcare_from is not None
            and self.childcare_to is not None
            and self.childcare_from <= work_date <= self.childcare_to
        ):
            return 420
        return default

    def leave_accrued_through(self, work_date: date) -> Decimal:
        contract = self.contract_start_date
        if contract is None or contract > work_date:
            return Decimal("0")
        if contract.year == work_date.year:
            first_month = contract.month if contract.day < 15 else contract.month + 1
            base_months = max(0, work_date.month - first_month + 1)
        else:
            base_months = work_date.month
        seniority_days = int(self.annual_leave_entitlement_on(work_date) - Decimal("12"))
        return Decimal(min(12 + seniority_days, base_months + seniority_days))

    def annual_leave_entitlement_on(self, work_date: date) -> Decimal:
        service_start = self.company_start_date or self.contract_start_date
        if service_start is None:
            return Decimal("12")
        completed_years = work_date.year - service_start.year - (
            (work_date.month, work_date.day) < (service_start.month, service_start.day)
        )
        return Decimal(12 + max(0, completed_years // 5))


@dataclass(frozen=True, slots=True)
class DayResult:
    record: AttendanceRecord
    rounded_in: time | None
    rounded_out: time | None
    worked_minutes: int
    late_minutes: int
    late_930_minutes: int
    early_minutes: int
    credited_days: Decimal
    status: WorkStatus = WorkStatus.WORK
    issues: tuple[Issue, ...] = ()
    leave_used: Decimal = Decimal("0")
    wfh_used: Decimal = Decimal("0")
    note: str = ""


@dataclass(frozen=True, slots=True)
class MonthlySummary:
    employee_id: str
    employee_name: str
    year: int
    month: int
    day_results: tuple[DayResult, ...]
    actual_days: Decimal
    standard_days: Decimal
    finalized_days: Decimal
    late_count: int
    late_minutes: int
    early_minutes: int
    attendance_bonus: int
    issues: tuple[Issue, ...] = ()
    leave_used: Decimal = Decimal("0")
    leave_remaining: Decimal | None = None
    wfh_used: Decimal = Decimal("0")
    wfh_remaining: Decimal | None = None
    leave_accrued: Decimal = Decimal("0")
    wfh_accrued: Decimal = Decimal("0")
    attendance_deduction: Decimal = Decimal("0")
    leave_entitlement: Decimal = Decimal("12")

