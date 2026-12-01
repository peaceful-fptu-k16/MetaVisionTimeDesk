from __future__ import annotations

from collections import defaultdict
from datetime import date, time
from decimal import Decimal

from timedesk.domain import (
    Adjustment,
    AttendanceRecord,
    CompanyCalendar,
    DayResult,
    EmployeePolicy,
    Issue,
    MonthlySummary,
    RuleConfig,
    WorkStatus,
)
from timedesk.rules.time_math import interval_overlap, round_check_in, round_check_out, time_to_minutes


class AttendanceEngine:
    def __init__(self, config: RuleConfig | None = None) -> None:
        self.config = config or RuleConfig()

    def calculate_day(
        self,
        record: AttendanceRecord,
        adjustment: Adjustment | None = None,
        scheduled: bool = True,
        available_leave: Decimal | None = None,
        available_wfh: Decimal | None = None,
        employee_policy: EmployeePolicy | None = None,
        is_holiday: bool = False,
    ) -> DayResult:
        issues: list[Issue] = []
        status = adjustment.status if adjustment else WorkStatus.WORK
        benefit_used = Decimal("0")
        leave_used = Decimal("0")
        wfh_used = Decimal("0")
        mixed_note = ""
        standard_minutes = (
            employee_policy.standard_minutes_on(record.work_date, self.config.standard_day_minutes)
            if employee_policy else self.config.standard_day_minutes
        )
        if is_holiday and adjustment is None and record.check_in is None and record.check_out is None:
            return DayResult(
                record, None, None, standard_minutes, 0, 0, 0, Decimal("1"),
                WorkStatus.HOLIDAY, tuple(),
            )
        if adjustment and adjustment.status == WorkStatus.PAID_LEAVE:
            return DayResult(
                record, None, None, int(Decimal(standard_minutes) * adjustment.fraction),
                0, 0, 0, adjustment.fraction, WorkStatus.PAID_LEAVE, tuple(),
            )
        if adjustment and adjustment.status in {
            WorkStatus.UNPAID, WorkStatus.SOCIAL_INSURANCE, WorkStatus.OTHER,
        }:
            return DayResult(record, None, None, 0, 0, 0, 0, Decimal("0"), status, tuple())
        if adjustment and adjustment.status in {WorkStatus.WFH, WorkStatus.LEAVE}:
            is_leave = adjustment.status == WorkStatus.LEAVE
            available = available_leave if is_leave else available_wfh
            benefit_label = "nghỉ phép" if is_leave else "WFH"
            code_prefix = "leave" if is_leave else "wfh"
            if available is None:
                issues.append(Issue(
                    f"{code_prefix}_balance_missing",
                    f"Chưa có số dư {benefit_label} để xác định phần được tính công.",
                ))
            else:
                benefit_used = min(max(available, Decimal("0")), adjustment.fraction)
                if benefit_used == 0:
                    issues.append(Issue(
                        f"{code_prefix}_exhausted",
                        f"Đã hết {benefit_label}; phần điều chỉnh không được tính công.",
                        "warning",
                    ))
                elif benefit_used < adjustment.fraction:
                    issues.append(Issue(
                        f"{code_prefix}_partially_available",
                        f"Số dư {benefit_label} không đủ; chỉ phần còn lại được tính công.",
                        "warning",
                    ))
            leave_used = benefit_used if is_leave else Decimal("0")
            wfh_used = benefit_used if not is_leave else Decimal("0")

            is_half_day = adjustment.fraction == Decimal("0.5") and adjustment.period in {"morning", "afternoon"}
            has_punch = record.check_in is not None or record.check_out is not None
            if not is_half_day:
                if has_punch:
                    issues.append(Issue("adjustment_punch_conflict", "Điều chỉnh WFH/phép cả ngày trùng dữ liệu chấm công."))
                    return DayResult(record, None, None, 0, 0, 0, 0, Decimal("0"), status, tuple(issues))
                return DayResult(
                    record, None, None, 0,
                    0, 0, 0, benefit_used, status, tuple(issues),
                    leave_used, wfh_used,
                )
            if record.check_in is None or record.check_out is None:
                issues.append(Issue(
                    "partial_day_punch_missing",
                    f"{benefit_label.capitalize()} nửa ngày cần đủ giờ vào/ra cho nửa ngày đi làm còn lại.",
                ))
                return DayResult(
                    record, None, None, 0,
                    0, 0, 0, benefit_used, status, tuple(issues), leave_used, wfh_used,
                )
            benefit_period = "buổi sáng" if adjustment.period == "morning" else "buổi chiều"
            work_period = "buổi chiều" if adjustment.period == "morning" else "buổi sáng"
            mixed_note = f"Đi làm {work_period} · {benefit_label} {benefit_period}"
        if record.check_in is None or record.check_out is None:
            if scheduled:
                issues.append(Issue("missing_punch", "Thiếu giờ vào hoặc giờ ra."))
            return DayResult(record, None, None, 0, 0, 0, 0, Decimal("0"), status, tuple(issues))

        raw_in = time_to_minutes(record.check_in)
        raw_out = time_to_minutes(record.check_out)
        if raw_out <= raw_in:
            issues.append(Issue("invalid_interval", "Giờ ra phải sau giờ vào; ca qua ngày chưa được cấu hình."))
            return DayResult(record, None, None, 0, 0, 0, 0, Decimal("0"), status, tuple(issues))

        rounded_in = round_check_in(record.check_in, self.config.rounding_minutes)
        rounded_out = round_check_out(record.check_out, self.config.rounding_minutes)
        start = time_to_minutes(rounded_in)
        end = time_to_minutes(rounded_out)
        lunch_start = time_to_minutes(self.config.lunch_start)
        lunch_end = time_to_minutes(self.config.lunch_end)
        work_start = start
        work_end = end
        late_threshold = self.config.work_start
        early_threshold = self.config.early_leave_threshold
        mixed_half_day = bool(
            adjustment and adjustment.status in {WorkStatus.WFH, WorkStatus.LEAVE}
            and adjustment.fraction == Decimal("0.5") and adjustment.period in {"morning", "afternoon"}
        )
        wrong_partial_period = bool(
            mixed_half_day and adjustment and (
                (adjustment.period == "morning" and end <= lunch_start)
                or (adjustment.period == "afternoon" and start >= lunch_end)
            )
        )
        if wrong_partial_period:
            benefit_period = "buổi sáng" if adjustment.period == "morning" else "buổi chiều"
            work_period = "buổi chiều" if adjustment.period == "morning" else "buổi sáng"
            issues.append(Issue(
                "partial_day_punch_wrong_period",
                f"Giờ vào/ra nằm trong phần WFH/nghỉ {benefit_period}; cần chấm công ở {work_period} còn lại.",
            ))
            return DayResult(
                record, rounded_in, rounded_out, 0, 0, 0, 0,
                benefit_used, status, tuple(issues), leave_used, wfh_used,
                f"{mixed_note} · giờ vào/ra sai buổi",
            )
        if mixed_half_day and adjustment and adjustment.period == "afternoon":
            # Work at the office in the morning; WFH/leave starts at noon.
            if end > lunch_start:
                issues.append(Issue(
                    "partial_day_punch_overlap",
                    "Giờ ra vượt 12:00 và chồng lên phần WFH/nghỉ buổi chiều.",
                    "warning",
                ))
            work_end = min(end, lunch_start)
            early_threshold = self.config.lunch_start
        elif mixed_half_day and adjustment and adjustment.period == "morning":
            # WFH/leave in the morning; office attendance starts at 13:15.
            if start < lunch_start:
                issues.append(Issue(
                    "partial_day_punch_overlap",
                    "Giờ vào nằm trong phần WFH/nghỉ buổi sáng.",
                    "warning",
                ))
            work_start = max(start, lunch_end)
            late_threshold = self.config.lunch_end
            early_threshold = self.config.standard_end

        worked = max(0, work_end - work_start - interval_overlap(work_start, work_end, lunch_start, lunch_end))
        late = max(0, raw_in - time_to_minutes(late_threshold)) if scheduled else 0
        late_930 = (
            max(0, raw_in - time_to_minutes(self.config.late_secondary_threshold))
            if scheduled and not (mixed_half_day and adjustment and adjustment.period == "morning") else 0
        )
        if (
            not mixed_half_day
            and
            employee_policy
            and record.work_date in employee_policy.protected_early_leave_dates
            and employee_policy.gender.casefold() in {"nữ", "nu", "female"}
        ):
            early_threshold = time(15, 30)
        early = max(0, time_to_minutes(early_threshold) - raw_out) if scheduled else 0
        credited = Decimal(worked) / Decimal(standard_minutes) + benefit_used
        note = mixed_note
        if mixed_half_day and early:
            note += f" · về sớm {early} phút"
        if mixed_half_day and late:
            note += f" · đi muộn {late} phút"
        return DayResult(
            record, rounded_in, rounded_out,
            worked, late, late_930, early,
            credited, status, tuple(issues), leave_used, wfh_used, note,
        )

    def calculate_month(
        self,
        records: list[AttendanceRecord],
        standard_days: Decimal,
        calendar: CompanyCalendar | None = None,
        adjustments: list[Adjustment] | None = None,
        leave_balance: Decimal | None = None,
        wfh_balance: Decimal | None = None,
        leave_used_before: Decimal | None = None,
        wfh_used_before: Decimal | None = None,
        employee_policy: EmployeePolicy | None = None,
    ) -> MonthlySummary:
        if not records:
            raise ValueError("At least one attendance record is required")
        calendar = calendar or CompanyCalendar()
        calendar_issues = calendar.validate()
        period_adjustments = [a for a in (adjustments or []) if a.employee_id == records[0].employee_id]
        adjustment_map = {(a.employee_id, a.work_date): a for a in period_adjustments}
        groups: dict[tuple[str, date], list[AttendanceRecord]] = defaultdict(list)
        for record in records:
            groups[(record.employee_id, record.work_date)].append(record)
        first = records[0]
        for adjustment in period_adjustments:
            key = (adjustment.employee_id, adjustment.work_date)
            if key not in groups:
                groups[key].append(AttendanceRecord(
                    first.employee_id, first.employee_name, adjustment.work_date,
                    None, None,
                ))

        day_results: list[DayResult] = []
        monthly_issues = list(calendar_issues)
        leave_accrued = (
            employee_policy.leave_accrued_through(first.work_date)
            if employee_policy else min(
                self.config.annual_leave_entitlement,
                self.config.monthly_leave_accrual * Decimal(first.work_date.month),
            )
        )
        leave_entitlement = (
            employee_policy.annual_leave_entitlement_on(first.work_date)
            if employee_policy else self.config.annual_leave_entitlement
        )
        # Workbook policy: WFH is an annual ceiling (12), additionally capped at
        # three days in a month; it is not accrued at two days per month.
        wfh_accrued = self.config.annual_wfh_entitlement
        if leave_balance is not None:
            remaining_leave = max(Decimal("0"), leave_balance)
        elif leave_used_before is not None:
            remaining_leave = max(Decimal("0"), leave_accrued - leave_used_before)
        else:
            remaining_leave = None
        if wfh_balance is not None:
            remaining_wfh = max(Decimal("0"), wfh_balance)
        elif wfh_used_before is not None:
            remaining_wfh = max(Decimal("0"), wfh_accrued - wfh_used_before)
        else:
            remaining_wfh = None
        remaining_monthly_leave = self.config.monthly_leave_limit
        remaining_monthly_wfh = self.config.monthly_wfh_limit
        for (_, work_date), day_records in sorted(groups.items(), key=lambda item: item[0][1]):
            if len(day_records) > 1:
                issue = Issue("duplicate_record", f"Có {len(day_records)} bản ghi cho ngày {work_date}.")
                monthly_issues.append(issue)
                base = day_records[0]
                day_results.append(DayResult(base, None, None, 0, 0, 0, 0, Decimal("0"), issues=(issue,)))
                continue
            record = day_records[0]
            adjustment = adjustment_map.get((record.employee_id, work_date))
            available_leave = remaining_leave
            available_wfh = remaining_wfh
            if adjustment and adjustment.status == WorkStatus.LEAVE and remaining_leave is not None:
                available_leave = min(remaining_leave, remaining_monthly_leave)
            if adjustment and adjustment.status == WorkStatus.WFH and remaining_wfh is not None:
                available_wfh = min(remaining_wfh, remaining_monthly_wfh)
            result = self.calculate_day(
                record, adjustment, calendar.is_workday(work_date), available_leave, available_wfh,
                employee_policy, work_date in calendar.holidays,
            )
            day_results.append(result)
            if remaining_leave is not None:
                remaining_leave -= result.leave_used
            if remaining_wfh is not None:
                remaining_wfh -= result.wfh_used
            remaining_monthly_leave -= result.leave_used
            remaining_monthly_wfh -= result.wfh_used

        actual = sum((result.credited_days for result in day_results), Decimal("0"))
        standard_minutes = (
            employee_policy.standard_minutes_on(first.work_date, self.config.standard_day_minutes)
            if employee_policy else self.config.standard_day_minutes
        )
        attendance_deduction = Decimal(sum(
            result.late_930_minutes + result.early_minutes for result in day_results
        )) / Decimal(standard_minutes)
        finalized = max(Decimal("0"), min(actual, standard_days) - attendance_deduction)
        late_count = sum(1 for result in day_results if result.late_minutes > 0)
        bonus = (
            self.config.attendance_bonus
            if actual > 0 and late_count <= self.config.bonus_max_late_count else 0
        )
        return MonthlySummary(
            first.employee_id, first.employee_name, first.work_date.year, first.work_date.month,
            tuple(day_results), actual, standard_days, finalized, late_count,
            sum(result.late_minutes for result in day_results),
            sum(result.early_minutes for result in day_results), bonus,
            tuple(monthly_issues),
            sum((result.leave_used for result in day_results), Decimal("0")),
            remaining_leave,
            sum((result.wfh_used for result in day_results), Decimal("0")),
            remaining_wfh,
            leave_accrued,
            wfh_accrued,
            attendance_deduction,
            leave_entitlement,
        )
