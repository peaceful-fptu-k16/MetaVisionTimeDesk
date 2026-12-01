from datetime import date, time
from decimal import Decimal
from pathlib import Path

from timedesk.domain import AttendanceRecord
from timedesk.excel import ImportPreview
from timedesk.rules import AttendanceEngine
from timedesk.services import CalculationResult
from timedesk.storage import Database


def test_close_period_versions_and_backup(tmp_path):
    path = tmp_path / "timedesk.db"
    database = Database(path)
    assert database.close_period(2026, 10, {"days": "22"}, "Chốt tháng", "tester") == 1
    assert database.close_period(2026, 10, {"days": "21.75"}, "Mở và chốt lại", "tester") == 2
    count = database.connection.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
    assert count == 2
    backup = database.backup(tmp_path / "backup" / "timedesk.db")
    assert backup.exists()
    database.close()
    restored = Database.restore(backup, tmp_path / "restored" / "timedesk.db")
    restored_db = Database(restored)
    assert restored_db.connection.execute("SELECT COUNT(*) FROM periods").fetchone()[0] == 2
    restored_db.close()


def test_database_persists_import_calculation_and_calendar_without_demo_rows(tmp_path):
    source = tmp_path / "source.xlsx"
    source.write_bytes(b"immutable-source-fixture")
    record = AttendanceRecord(
        "00012", "Nguyễn Thanh Bình", date(2026, 10, 1), time(9), time(18, 15),
        "Năm", str(source), 5,
    )
    preview = ImportPreview(records=[record], sheet_name="Cong")
    summary = AttendanceEngine().calculate_month([record], Decimal("22"))
    result = CalculationResult(preview, (summary,))
    database = Database(tmp_path / "timedesk.db")

    batch_id = database.save_import_preview(source, preview, Decimal("22"))
    assert batch_id is not None
    database.save_calculation(batch_id, result, Decimal("22"))
    # Reimport/recalculate replaces derived rows instead of double-counting.
    assert database.save_import_preview(source, preview, Decimal("22")) == batch_id
    database.save_calculation(batch_id, result, Decimal("22"))

    assert database.connection.execute("SELECT COUNT(*) FROM source_files").fetchone()[0] == 1
    assert database.connection.execute("SELECT COUNT(*) FROM attendance_raw").fetchone()[0] == 1
    assert database.connection.execute("SELECT COUNT(*) FROM day_results").fetchone()[0] == 1
    rows = database.calendar_rows("00012", 2026, 10)
    assert [(row["work_date"], row["status"]) for row in rows] == [("2026-10-01", "work")]
    assert database.calendar_rows("00012", 2026, 9) == []
    database.close()


def test_calendar_keeps_each_employees_latest_run_after_multiple_file_imports(tmp_path):
    database = Database(tmp_path / "timedesk.db")
    for employee_id, name, day in (("00012", "Nguyễn Thanh Bình", 1), ("00018", "Bùi Văn Đức", 2)):
        source = tmp_path / f"{employee_id}.xlsx"
        source.write_bytes(employee_id.encode())
        record = AttendanceRecord(
            employee_id, name, date(2026, 10, day), time(9), time(18, 15), source_row=2,
        )
        preview = ImportPreview(records=[record], sheet_name="Công")
        summary = AttendanceEngine().calculate_month([record], Decimal("22"))
        result = CalculationResult(preview, (summary,))
        batch_id = database.save_import_preview(source, preview, Decimal("22"))
        database.save_calculation(batch_id, result, Decimal("22"))
    assert len(database.calendar_rows("00012", 2026, 10)) == 1
    assert len(database.calendar_rows("00018", 2026, 10)) == 1
    database.close()


def test_adjustment_is_versioned_and_audited(tmp_path):
    database = Database(tmp_path / "timedesk.db")
    database.upsert_employee("00012", "Nguyễn Thanh Bình")
    database.connection.commit()
    first = database.save_adjustment(
        "00012", date(2026, 10, 5), "leave", Decimal("1"), "full", "Nghỉ phép",
    )
    second = database.save_adjustment(
        "00012", date(2026, 10, 5), "wfh", Decimal("0.5"), "morning", "Đổi sang WFH",
    )
    assert second != first
    current = database.current_adjustments("00012", 2026, 10)
    assert len(current) == 1
    assert current[0]["status"] == "wfh"
    assert current[0]["revision"] == 2
    assert database.connection.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0] == 2
    database.close()


def test_adjustment_can_be_soft_deleted_and_balance_can_be_overridden(tmp_path):
    database = Database(tmp_path / "timedesk.db")
    database.upsert_employee("00012", "Nguyễn Thanh Bình")
    database.connection.commit()
    database.save_adjustment(
        "00012", date(2026, 10, 5), "wfh", Decimal("0.5"), "morning", "WFH sáng",
    )
    assert database.delete_adjustment("00012", date(2026, 10, 5))
    assert database.current_adjustments("00012", 2026, 10) == []
    database.set_benefit_remaining("00012", 2026, "leave", Decimal("4.5"), "HR chỉnh")
    database.set_benefit_remaining("00012", 2026, "wfh", Decimal("8"), "HR chỉnh")
    assert database.benefit_remaining("00012", 2026, "leave") == Decimal("4.5")
    assert database.benefit_remaining("00012", 2026, "wfh") == Decimal("8")
    database.close()


def test_master_employee_wins_when_attendance_introduces_duplicate_name(tmp_path):
    database = Database(tmp_path / "timedesk.db")
    master = tmp_path / "master.json"
    master.write_text("master")
    database.save_master_profiles([
        {"employee_id": "00012", "full_name": "Nguyễn Thanh Bình"},
    ], master)
    database.upsert_employee("00046", "Nguyễn Thanh Bình")
    database.connection.commit()
    assert database.canonical_employee_id("00046", "Nguyễn Thanh Bình") == "00012"
    assert [row["employee_id"] for row in database.list_employees()] == ["00012"]
    database.close()


def test_hr_request_workflow_and_closed_period_guard(tmp_path):
    database = Database(tmp_path / "timedesk.db")
    database.upsert_employee("00012", "Nguyễn Thanh Bình")
    database.connection.commit()
    request_id = database.create_request(
        "00012", "annual_leave", date(2026, 10, 5), date(2026, 10, 5),
        Decimal("1"), "full", "company", "Nghỉ phép",
    )
    database.decide_request(request_id, "approved", "Đủ điều kiện", "hr")
    values = database.approved_request_adjustments(2026, 10)
    assert len(values) == 1
    assert values[0].status.value == "leave"
    database.close_period(2026, 10, {}, "Chốt kỳ", "hr")
    try:
        database.create_request(
            "00012", "wfh", date(2026, 10, 6), date(2026, 10, 6),
            Decimal("1"), "full", "company", "WFH",
        )
        assert False, "closed period must reject new requests"
    except ValueError:
        pass
    assert database.reopen_period(2026, 10, "Sửa dữ liệu", "hr") == 1
    assert not database.is_period_closed(2026, 10)
    database.close()


def test_wfh_approval_requires_reports_and_evidence(tmp_path):
    database = Database(tmp_path / "timedesk.db")
    database.upsert_employee("00012", "Nguyễn Thanh Bình")
    database.connection.commit()
    request_id = database.create_request(
        "00012", "wfh", date(2026, 11, 2), date(2026, 11, 2), Decimal("1"),
        "full", "company", "WFH", planned_work="Kế hoạch", completed_work="Kết quả",
    )
    try:
        database.decide_request(request_id, "approved", "Duyệt", "hr")
        assert False, "WFH without evidence must not be approved"
    except ValueError:
        pass
    evidence = tmp_path / "checkin.jpg"
    evidence.write_bytes(b"evidence")
    database.add_request_attachment(request_id, "checkin", evidence)
    database.decide_request(request_id, "approved", "Đủ minh chứng", "hr")
    assert database.list_requests("00012", 2026)[0]["status"] == "approved"
    database.close()


def test_leave_approval_is_capped_at_three_days_per_month(tmp_path):
    database = Database(tmp_path / "timedesk.db")
    database.upsert_employee("00012", "Nguyễn Thanh Bình")
    database.connection.commit()
    for day in (2, 3, 4):
        request_id = database.create_request(
            "00012", "annual_leave", date(2026, 11, day), date(2026, 11, day),
            Decimal("1"), "full", "company", "Nghỉ phép",
        )
        database.decide_request(request_id, "approved", "Duyệt", "hr")
    fourth = database.create_request(
        "00012", "annual_leave", date(2026, 11, 5), date(2026, 11, 5),
        Decimal("1"), "full", "company", "Nghỉ phép",
    )
    try:
        database.decide_request(fourth, "approved", "Duyệt", "hr")
        assert False, "fourth leave day must be rejected"
    except ValueError:
        pass
    database.close()
