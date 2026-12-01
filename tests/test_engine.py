from datetime import date, time
from decimal import Decimal

from timedesk.domain import Adjustment, AttendanceRecord, CompanyCalendar, EmployeePolicy, WorkStatus
from timedesk.rules import AttendanceEngine


def record(day: int, check_in: time | None, check_out: time | None) -> AttendanceRecord:
    return AttendanceRecord("00012", "Nguyễn Thanh Bình", date(2026, 10, day), check_in, check_out)


def test_full_standard_day():
    result = AttendanceEngine().calculate_day(record(1, time(9), time(18, 15)))
    assert result.worked_minutes == 480
    assert result.credited_days == Decimal("1")


def test_late_uses_raw_time_not_rounded_time():
    result = AttendanceEngine().calculate_day(record(1, time(9, 11), time(18, 15)))
    assert result.rounded_in == time(9, 15)
    assert result.late_minutes == 11


def test_late_boundary():
    engine = AttendanceEngine()
    assert engine.calculate_day(record(1, time(9), time(18, 15))).late_minutes == 0
    assert engine.calculate_day(record(1, time(9, 1), time(18, 15))).late_minutes == 1


def test_early_boundary_and_minutes():
    engine = AttendanceEngine()
    assert engine.calculate_day(record(1, time(9), time(16))).early_minutes == 0
    assert engine.calculate_day(record(1, time(9), time(15, 30))).early_minutes == 30


def test_0900_to_1600_is_575_hours_and_not_early():
    result = AttendanceEngine().calculate_day(record(1, time(9), time(16)))
    assert result.worked_minutes == 345
    assert result.credited_days == Decimal("0.71875")
    assert result.early_minutes == 0


def test_long_day_and_short_day_compensate_to_two_days():
    engine = AttendanceEngine()
    short = engine.calculate_day(record(1, time(9), time(16)))
    long = engine.calculate_day(record(2, time(9), time(20, 30)))
    assert long.worked_minutes == 615
    assert long.credited_days == Decimal("1.28125")
    assert short.credited_days + long.credited_days == Decimal("2")


def test_morning_or_afternoon_does_not_subtract_full_lunch():
    engine = AttendanceEngine()
    morning = engine.calculate_day(record(1, time(9), time(12)))
    afternoon = engine.calculate_day(record(2, time(13, 15), time(18, 15)))
    assert morning.worked_minutes == 180
    assert afternoon.worked_minutes == 300


def test_bonus_three_lates_yes_four_lates_no():
    engine = AttendanceEngine()
    three = [record(day, time(9, 1), time(18, 15)) for day in (1, 2, 5)]
    four = three + [record(6, time(9, 1), time(18, 15))]
    assert engine.calculate_month(three, Decimal("22")).attendance_bonus == 300_000
    assert engine.calculate_month(four, Decimal("22")).attendance_bonus == 0


def test_monthly_cap():
    engine = AttendanceEngine()
    over = [record(day, time(9), time(18, 15)) for day in range(1, 23)]
    over.append(record(23, time(9), time(13, 20)))
    result = engine.calculate_month(over, Decimal("22"))
    assert result.actual_days > Decimal("22")
    assert result.attendance_deduction == Decimal("160") / Decimal("480")
    assert result.finalized_days == Decimal("22") - result.attendance_deduction


def test_below_cap_is_unchanged():
    engine = AttendanceEngine()
    values = [record(day, time(9), time(18, 15)) for day in range(1, 22)]
    values.append(record(22, time(9), time(16)))
    result = engine.calculate_month(values, Decimal("22"))
    assert result.actual_days == Decimal("21.71875")
    assert result.finalized_days == result.actual_days


def test_wfh_credit_and_punch_conflict():
    engine = AttendanceEngine()
    empty = record(1, None, None)
    adjustment = Adjustment("00012", empty.work_date, WorkStatus.WFH)
    result = engine.calculate_day(empty, adjustment, available_wfh=Decimal("1"))
    assert result.credited_days == Decimal("1")
    assert result.worked_minutes == 0
    conflict = engine.calculate_day(
        record(1, time(9), time(18, 15)), adjustment, available_wfh=Decimal("1"),
    )
    assert conflict.credited_days == 0
    assert conflict.issues[0].code == "adjustment_punch_conflict"


def test_paid_leave_counts_as_work_until_balance_is_exhausted():
    engine = AttendanceEngine()
    records = [record(1, time(9), time(18, 15))]
    adjustments = [
        Adjustment("00012", date(2026, 10, 5), WorkStatus.LEAVE),
        Adjustment("00012", date(2026, 10, 6), WorkStatus.LEAVE),
    ]
    summary = engine.calculate_month(
        records, Decimal("22"), adjustments=adjustments, leave_balance=Decimal("1"),
    )
    leave_days = [result for result in summary.day_results if result.status == WorkStatus.LEAVE]
    assert leave_days[0].credited_days == Decimal("1")
    assert leave_days[1].credited_days == Decimal("0")
    assert leave_days[1].issues[0].code == "leave_exhausted"
    assert summary.actual_days == Decimal("2")
    assert summary.leave_used == Decimal("1")
    assert summary.leave_remaining == Decimal("0")


def test_half_day_leave_combines_with_the_other_working_half():
    engine = AttendanceEngine()
    value = record(5, time(13, 15), time(18, 15))
    adjustment = Adjustment(
        "00012", date(2026, 10, 5), WorkStatus.LEAVE,
        Decimal("0.5"), "morning",
    )
    summary = engine.calculate_month(
        [value], Decimal("22"), adjustments=[adjustment], leave_balance=Decimal("0.5"),
    )
    assert summary.actual_days == Decimal("1.125")
    assert summary.leave_used == Decimal("0.5")
    assert summary.leave_remaining == Decimal("0.0")
    assert summary.day_results[0].note == "Đi làm buổi chiều · nghỉ phép buổi sáng"


def test_afternoon_wfh_uses_noon_as_the_morning_early_threshold():
    adjustment = Adjustment(
        "00012", date(2026, 10, 29), WorkStatus.WFH,
        Decimal("0.5"), "afternoon",
    )
    result = AttendanceEngine().calculate_day(
        record(29, time(8, 10), time(11)), adjustment, available_wfh=Decimal("0.5"),
    )
    assert result.worked_minutes == 170  # actual attendance only; WFH is tracked separately
    assert result.credited_days == Decimal(170) / Decimal(480) + Decimal("0.5")
    assert result.early_minutes == 60
    assert result.late_minutes == 0
    assert result.wfh_used == Decimal("0.5")
    assert result.note == "Đi làm buổi sáng · WFH buổi chiều · về sớm 60 phút"


def test_morning_leave_uses_afternoon_shift_boundaries():
    adjustment = Adjustment(
        "00012", date(2026, 10, 29), WorkStatus.LEAVE,
        Decimal("0.5"), "morning",
    )
    result = AttendanceEngine().calculate_day(
        record(29, time(13, 30), time(17, 15)), adjustment, available_leave=Decimal("0.5"),
    )
    assert result.worked_minutes == 225  # actual attendance only; leave is tracked separately
    assert result.credited_days == Decimal(225) / Decimal(480) + Decimal("0.5")
    assert result.late_minutes == 15
    assert result.late_930_minutes == 0
    assert result.early_minutes == 60
    assert result.leave_used == Decimal("0.5")
    assert result.note == "Đi làm buổi chiều · nghỉ phép buổi sáng · về sớm 60 phút · đi muộn 15 phút"


def test_leave_without_balance_is_not_guessed():
    engine = AttendanceEngine()
    value = record(1, time(9), time(18, 15))
    adjustment = Adjustment("00012", date(2026, 10, 5), WorkStatus.LEAVE)
    summary = engine.calculate_month([value], Decimal("22"), adjustments=[adjustment])
    leave_day = next(result for result in summary.day_results if result.status == WorkStatus.LEAVE)
    assert leave_day.credited_days == Decimal("0")
    assert leave_day.issues[0].code == "leave_balance_missing"
    assert summary.leave_remaining is None


def test_half_day_punch_in_the_adjusted_period_is_flagged_without_fake_early_minutes():
    adjustment = Adjustment(
        "00012", date(2026, 10, 29), WorkStatus.WFH,
        Decimal("0.5"), "morning",
    )
    result = AttendanceEngine().calculate_day(
        record(29, time(8, 10), time(11)), adjustment, available_wfh=Decimal("0.5"),
    )
    assert result.worked_minutes == 0
    assert result.credited_days == Decimal("0.5")
    assert result.late_minutes == 0
    assert result.early_minutes == 0
    assert any(issue.code == "partial_day_punch_wrong_period" for issue in result.issues)


def test_leave_accrues_monthly_and_wfh_uses_workbook_annual_limit():
    engine = AttendanceEngine()
    base = record(1, time(9), time(18, 15))
    summary = engine.calculate_month(
        [base], Decimal("22"), leave_used_before=Decimal("9"), wfh_used_before=Decimal("18"),
    )
    assert summary.leave_accrued == Decimal("10")
    assert summary.wfh_accrued == Decimal("12")
    assert summary.leave_remaining == Decimal("1")
    assert summary.wfh_remaining == Decimal("0")


def test_wfh_over_accrued_balance_is_not_counted():
    engine = AttendanceEngine()
    base = record(1, time(9), time(18, 15))
    adjustments = [
        Adjustment("00012", date(2026, 10, 5), WorkStatus.WFH),
        Adjustment("00012", date(2026, 10, 6), WorkStatus.WFH),
    ]
    summary = engine.calculate_month(
        [base], Decimal("22"), adjustments=adjustments,
        leave_used_before=Decimal("0"), wfh_used_before=Decimal("11"),
    )
    wfh_days = [result for result in summary.day_results if result.status == WorkStatus.WFH]
    assert wfh_days[0].credited_days == Decimal("1")
    assert wfh_days[1].credited_days == Decimal("0")
    assert wfh_days[1].issues[0].code == "wfh_exhausted"
    assert summary.actual_days == Decimal("2")
    assert summary.wfh_used == Decimal("1")
    assert summary.wfh_remaining == Decimal("0")


def test_annual_limits_are_twelve_leave_and_twelve_wfh():
    engine = AttendanceEngine()
    december = AttendanceRecord("00012", "A", date(2026, 12, 1), time(9), time(18, 15))
    summary = engine.calculate_month(
        [december], Decimal("22"), leave_used_before=Decimal("0"), wfh_used_before=Decimal("0"),
    )
    assert summary.leave_accrued == Decimal("12")
    assert summary.wfh_accrued == Decimal("12")


def test_contract_date_and_seniority_control_leave_accrual():
    engine = AttendanceEngine()
    october = record(1, time(9), time(18, 15))
    before_fifteenth = EmployeePolicy(
        company_start_date=date(2021, 6, 14), contract_start_date=date(2021, 7, 14),
    )
    after_fifteenth = EmployeePolicy(
        company_start_date=date(2026, 10, 1), contract_start_date=date(2026, 10, 15),
    )
    senior = engine.calculate_month(
        [october], Decimal("22"), leave_used_before=Decimal("0"), employee_policy=before_fifteenth,
    )
    new_joiner = engine.calculate_month(
        [october], Decimal("22"), leave_used_before=Decimal("0"), employee_policy=after_fifteenth,
    )
    assert senior.leave_accrued == Decimal("11")
    assert new_joiner.leave_accrued == Decimal("0")


def test_childcare_policy_uses_seven_hour_standard():
    policy = EmployeePolicy(
        contract_start_date=date(2025, 1, 1), childcare_from=date(2026, 1, 1),
        childcare_to=date(2026, 12, 31),
    )
    result = AttendanceEngine().calculate_day(
        record(1, time(9), time(17, 15)), employee_policy=policy,
    )
    assert result.worked_minutes == 420
    assert result.credited_days == Decimal("1")


def test_wfh_is_limited_to_three_days_per_month():
    adjustments = [
        Adjustment("00012", date(2026, 10, day), WorkStatus.WFH) for day in (5, 6, 7, 8)
    ]
    summary = AttendanceEngine().calculate_month(
        [record(1, time(9), time(18, 15))], Decimal("22"), adjustments=adjustments,
        wfh_used_before=Decimal("0"),
    )
    wfh = [item for item in summary.day_results if item.status == WorkStatus.WFH]
    assert [item.credited_days for item in wfh] == [Decimal("1"), Decimal("1"), Decimal("1"), Decimal("0")]


def test_configured_holiday_is_paid():
    holiday = date(2026, 10, 5)
    calendar = CompanyCalendar(holidays={holiday})
    empty = AttendanceRecord("00012", "A", holiday, None, None)
    summary = AttendanceEngine().calculate_month([empty], Decimal("22"), calendar=calendar)
    assert summary.day_results[0].status == WorkStatus.HOLIDAY
    assert summary.day_results[0].credited_days == Decimal("1")


def test_duplicate_record_is_not_double_counted():
    value = record(1, time(9, 1), time(18, 15))
    summary = AttendanceEngine().calculate_month([value, value], Decimal("22"))
    assert summary.actual_days == 0
    assert summary.late_count == 0
    assert summary.issues[0].code == "duplicate_record"


def test_invalid_interval_and_missing_punch_are_flagged():
    engine = AttendanceEngine()
    assert engine.calculate_day(record(1, time(18), time(9))).issues[0].code == "invalid_interval"
    assert engine.calculate_day(record(1, time(9), None)).issues[0].code == "missing_punch"


def test_company_calendar_move_applies_without_extra_credit():
    calendar = CompanyCalendar(moved_workdays={date(2026, 10, 9): date(2026, 10, 10)})
    assert not calendar.is_workday(date(2026, 10, 9))
    assert calendar.is_workday(date(2026, 10, 10))
    assert calendar.validate() == []


def test_company_calendar_detects_cycles_and_duplicate_targets():
    calendar = CompanyCalendar(moved_workdays={
        date(2026, 10, 9): date(2026, 10, 10),
        date(2026, 10, 10): date(2026, 10, 9),
        date(2026, 10, 8): date(2026, 10, 10),
    })
    codes = {issue.code for issue in calendar.validate()}
    assert "calendar_cycle" in codes
    assert "calendar_duplicate_target" in codes

