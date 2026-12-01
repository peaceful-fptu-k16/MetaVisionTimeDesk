from openpyxl import load_workbook

from timedesk.reports import CompanyReportExporter


def test_company_report_contains_month_year_balances_and_workflow(tmp_path):
    output = tmp_path / "company.xlsx"
    data = {
        "summaries": [{
            "employee_id": "00012", "full_name": "A", "actual_days": "20", "finalized_days": "19.5",
            "attendance_deduction": "0.5", "late_count": 4, "late_minutes": 35,
            "late_930_minutes": 5, "early_minutes": 15, "attendance_bonus": 0,
            "leave_used": "1", "leave_remaining": "9", "wfh_used": "1", "wfh_remaining": "11",
        }],
        "annual_summaries": [{
            "employee_id": "00012", "full_name": "A", "month": 10, "late_count": 4,
            "late_minutes": 35, "late_930_minutes": 5, "early_minutes": 15,
            "attendance_deduction": "0.5", "attendance_bonus": 0,
        }],
        "requests": [], "issues": [],
    }
    CompanyReportExporter().export(data, output)
    workbook = load_workbook(output, data_only=True)
    assert workbook.sheetnames == [
        "Tổng hợp công", "Tồn phép WFH", "Chuyên cần", "Chuyên cần năm",
        "Đơn và quyền lợi", "Ngoại lệ",
    ]
    assert workbook["Chuyên cần"]["E2"].value == 5
    assert workbook["Tổng hợp công"]["C2"].value == 20
    assert workbook["Tổng hợp công"]["C2"].number_format == "0.00"
    assert workbook["Tồn phép WFH"]["C2"].number_format == "0.00"
