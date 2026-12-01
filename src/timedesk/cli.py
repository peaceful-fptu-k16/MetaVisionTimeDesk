from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from timedesk.services import TimesheetService


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MetaVision TimeDesk CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    calculate = subparsers.add_parser("calculate", help="Kiểm tra và tính công từ Excel")
    calculate.add_argument("source", type=Path)
    calculate.add_argument("--standard-days", type=Decimal, required=True)
    calculate.add_argument("--template", type=Path, help="Tùy chọn cũ; Excel 2 sheet không còn cần template")
    calculate.add_argument("--output-dir", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    service = TimesheetService()
    result = service.calculate_file(args.source, args.standard_days)
    payload = {
        "sheet": result.preview.sheet_name,
        "records": len(result.preview.records),
        "employees": result.preview.employee_count,
        "import_issues": [asdict(issue) for issue in result.preview.issues],
        "summaries": [
            {
                "employee_id": summary.employee_id,
                "employee_name": summary.employee_name,
                "period": f"{summary.year}-{summary.month:02d}",
                "actual_days": str(summary.actual_days),
                "finalized_days": str(summary.finalized_days),
                "late_count": summary.late_count,
                "late_minutes": summary.late_minutes,
                "early_minutes": summary.early_minutes,
                "leave_used": str(summary.leave_used),
                "leave_remaining": None if summary.leave_remaining is None else str(summary.leave_remaining),
                "wfh_used": str(summary.wfh_used),
                "wfh_remaining": None if summary.wfh_remaining is None else str(summary.wfh_remaining),
                "attendance_bonus": summary.attendance_bonus,
            }
            for summary in result.summaries
        ],
    }
    if args.output_dir:
        payload["exports"] = [str(path) for path in service.export_all(result, args.output_dir)]
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not any(issue.severity == "error" for issue in result.preview.issues) else 2


if __name__ == "__main__":
    raise SystemExit(main())

