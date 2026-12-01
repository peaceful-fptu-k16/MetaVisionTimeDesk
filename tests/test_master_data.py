from datetime import date

from openpyxl import Workbook

from timedesk.excel import MasterDataImporter
from timedesk.storage import Database


def test_master_data_imports_profile_and_effective_childcare(tmp_path):
    source = tmp_path / "master.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Master data nhan su"
    sheet.append([
        "Mã ID chấm công", "Họ và tên", "Giới tính", "Thời gian bắt đầu vào công ty",
        "Thời gian bắt đầu ký hợp đồng lao động", "Tình trạng nuôi con nhỏ",
    ])
    sheet.append([
        "00030", "Lê Bích Hạnh", "Nữ", "20/03/2023", "20/04/2023",
        "Chế độ nuôi con nhỏ tính từ 29/12/2025 đến hết 29/12/2026",
    ])
    workbook.save(source)

    preview = MasterDataImporter().preview(source)
    assert preview.issues == []
    assert preview.profiles[0]["employee_id"] == "00030"
    database = Database(tmp_path / "timedesk.db")
    assert database.save_master_profiles(preview.profiles, source) == 1
    profile = database.employee_profile("00030")
    assert profile["gender"] == "Nữ"
    policy = database.employee_policy("00030", 2026, 10)
    assert policy.standard_minutes_on(date(2026, 10, 1)) == 420
    assert database.connection.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0] == 1
    database.close()
