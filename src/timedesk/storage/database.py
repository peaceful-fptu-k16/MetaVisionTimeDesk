from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable

from timedesk.local_time import vietnam_now_iso


SCHEMA_VERSION = 4


def utc_now() -> str:
    """Legacy internal name; new timestamps are stored explicitly in UTC+7."""
    return vietnam_now_iso()


def default_database_path() -> Path:
    """Return a stable per-user location without requiring a server."""
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        root = Path(os.environ["LOCALAPPDATA"])
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return root / "MetaVision" / "TimeDesk" / "timedesk.db"


class Database:
    """Persist immutable source, adjustments, calculations and export history."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys=ON")
        self.connection.execute("PRAGMA busy_timeout=5000")
        self.migrate()

    def migrate(self) -> None:
        self.connection.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS schema_meta (
            key TEXT PRIMARY KEY, value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS employees (
            employee_id TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            job_title TEXT,
            department TEXT,
            hire_date TEXT,
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS periods (
            id INTEGER PRIMARY KEY,
            year INTEGER NOT NULL CHECK(year BETWEEN 2000 AND 2200),
            month INTEGER NOT NULL CHECK(month BETWEEN 1 AND 12),
            status TEXT NOT NULL DEFAULT 'open',
            version INTEGER NOT NULL DEFAULT 0,
            standard_days TEXT,
            rules_json TEXT,
            snapshot_json TEXT,
            opened_at TEXT,
            closed_at TEXT,
            UNIQUE(year, month, version)
        );
        CREATE TABLE IF NOT EXISTS source_files (
            id INTEGER PRIMARY KEY,
            sha256 TEXT NOT NULL UNIQUE,
            original_path TEXT NOT NULL,
            file_name TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            modified_ns INTEGER,
            imported_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS import_batches (
            id INTEGER PRIMARY KEY,
            source_file_id INTEGER NOT NULL REFERENCES source_files(id) ON DELETE RESTRICT,
            period_id INTEGER REFERENCES periods(id) ON DELETE SET NULL,
            sheet_name TEXT NOT NULL,
            mapping_json TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('preview','accepted','rejected')),
            employee_count INTEGER NOT NULL DEFAULT 0,
            record_count INTEGER NOT NULL DEFAULT 0,
            skipped_count INTEGER NOT NULL DEFAULT 0,
            date_from TEXT,
            date_to TEXT,
            imported_at TEXT NOT NULL,
            UNIQUE(source_file_id, sheet_name, period_id)
        );
        CREATE TABLE IF NOT EXISTS attendance_raw (
            id INTEGER PRIMARY KEY,
            batch_id INTEGER NOT NULL REFERENCES import_batches(id) ON DELETE CASCADE,
            employee_id TEXT NOT NULL REFERENCES employees(employee_id) ON UPDATE CASCADE,
            work_date TEXT NOT NULL,
            weekday_label TEXT,
            check_in TEXT,
            check_out TEXT,
            source_row INTEGER NOT NULL,
            raw_json TEXT,
            UNIQUE(batch_id, source_row)
        );
        CREATE INDEX IF NOT EXISTS idx_attendance_employee_date
            ON attendance_raw(employee_id, work_date);
        CREATE TABLE IF NOT EXISTS company_calendar_events (
            id INTEGER PRIMARY KEY,
            event_code TEXT NOT NULL UNIQUE,
            event_type TEXT NOT NULL CHECK(event_type IN ('holiday','move_workday','extra_workday')),
            source_date TEXT NOT NULL,
            target_date TEXT,
            name TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            scope TEXT NOT NULL DEFAULT 'company' CHECK(scope='company'),
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
            revision INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            CHECK((event_type='move_workday' AND target_date IS NOT NULL) OR event_type!='move_workday')
        );
        CREATE INDEX IF NOT EXISTS idx_calendar_dates
            ON company_calendar_events(source_date, target_date);
        CREATE TABLE IF NOT EXISTS adjustments (
            id INTEGER PRIMARY KEY,
            employee_id TEXT NOT NULL,
            work_date TEXT NOT NULL,
            status TEXT NOT NULL,
            fraction TEXT NOT NULL,
            period TEXT NOT NULL,
            reason TEXT NOT NULL,
            confirmed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS benefit_opening_balances (
            employee_id TEXT NOT NULL REFERENCES employees(employee_id) ON UPDATE CASCADE,
            year INTEGER NOT NULL,
            benefit_type TEXT NOT NULL CHECK(benefit_type IN ('leave','wfh')),
            entitlement TEXT,
            used_to_date TEXT,
            as_of_date TEXT NOT NULL,
            source_note TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            PRIMARY KEY(employee_id, year, benefit_type)
        );
        CREATE TABLE IF NOT EXISTS benefit_ledger (
            id INTEGER PRIMARY KEY,
            employee_id TEXT NOT NULL REFERENCES employees(employee_id) ON UPDATE CASCADE,
            period_id INTEGER REFERENCES periods(id) ON DELETE RESTRICT,
            benefit_type TEXT NOT NULL CHECK(benefit_type IN ('leave','wfh')),
            transaction_type TEXT NOT NULL CHECK(transaction_type IN ('opening','accrual','usage','manual','reversal')),
            amount TEXT NOT NULL,
            work_date TEXT,
            adjustment_id INTEGER REFERENCES adjustments(id) ON DELETE SET NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE(employee_id,period_id,benefit_type,transaction_type,work_date,adjustment_id)
        );
        CREATE TABLE IF NOT EXISTS attendance_monthly_history (
            employee_id TEXT NOT NULL REFERENCES employees(employee_id) ON UPDATE CASCADE,
            year INTEGER NOT NULL,
            month INTEGER NOT NULL CHECK(month BETWEEN 1 AND 12),
            threshold TEXT NOT NULL CHECK(threshold IN ('9h','9h30')),
            minutes INTEGER NOT NULL,
            occurrence_count INTEGER NOT NULL,
            source_batch_id INTEGER REFERENCES import_batches(id) ON DELETE SET NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(employee_id,year,month,threshold)
        );
        CREATE TABLE IF NOT EXISTS calculation_runs (
            id INTEGER PRIMARY KEY,
            period_id INTEGER NOT NULL REFERENCES periods(id) ON DELETE RESTRICT,
            batch_id INTEGER REFERENCES import_batches(id) ON DELETE SET NULL,
            run_key TEXT NOT NULL UNIQUE,
            standard_days TEXT NOT NULL,
            rules_json TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('running','completed','failed')),
            started_at TEXT NOT NULL,
            completed_at TEXT,
            error_message TEXT
        );
        CREATE TABLE IF NOT EXISTS day_results (
            id INTEGER PRIMARY KEY,
            run_id INTEGER NOT NULL REFERENCES calculation_runs(id) ON DELETE CASCADE,
            employee_id TEXT NOT NULL REFERENCES employees(employee_id) ON UPDATE CASCADE,
            work_date TEXT NOT NULL,
            raw_attendance_id INTEGER REFERENCES attendance_raw(id) ON DELETE SET NULL,
            adjustment_id INTEGER REFERENCES adjustments(id) ON DELETE SET NULL,
            status TEXT NOT NULL,
            check_in TEXT,
            check_out TEXT,
            rounded_in TEXT,
            rounded_out TEXT,
            worked_minutes INTEGER NOT NULL DEFAULT 0,
            credited_days TEXT NOT NULL DEFAULT '0',
            late_minutes INTEGER NOT NULL DEFAULT 0,
            late_930_minutes INTEGER NOT NULL DEFAULT 0,
            early_minutes INTEGER NOT NULL DEFAULT 0,
            leave_used TEXT NOT NULL DEFAULT '0',
            wfh_used TEXT NOT NULL DEFAULT '0',
            UNIQUE(run_id, employee_id, work_date)
        );
        CREATE TABLE IF NOT EXISTS monthly_summaries (
            id INTEGER PRIMARY KEY,
            run_id INTEGER NOT NULL REFERENCES calculation_runs(id) ON DELETE CASCADE,
            employee_id TEXT NOT NULL REFERENCES employees(employee_id) ON UPDATE CASCADE,
            actual_days TEXT NOT NULL,
            standard_days TEXT NOT NULL,
            finalized_days TEXT NOT NULL,
            late_count INTEGER NOT NULL,
            late_minutes INTEGER NOT NULL,
            early_minutes INTEGER NOT NULL,
            attendance_bonus INTEGER NOT NULL,
            leave_accrued TEXT NOT NULL,
            leave_used TEXT NOT NULL,
            leave_remaining TEXT,
            wfh_accrued TEXT NOT NULL,
            wfh_used TEXT NOT NULL,
            wfh_remaining TEXT,
            UNIQUE(run_id, employee_id)
        );
        CREATE TABLE IF NOT EXISTS issues (
            id INTEGER PRIMARY KEY,
            period_id INTEGER REFERENCES periods(id) ON DELETE CASCADE,
            run_id INTEGER REFERENCES calculation_runs(id) ON DELETE CASCADE,
            employee_id TEXT,
            work_date TEXT,
            code TEXT NOT NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'open' CHECK(state IN ('open','confirmed','resolved','ignored')),
            resolution_note TEXT,
            created_at TEXT NOT NULL,
            resolved_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_issues_period_state ON issues(period_id, state);
        CREATE TABLE IF NOT EXISTS exports (
            id INTEGER PRIMARY KEY,
            period_id INTEGER NOT NULL REFERENCES periods(id) ON DELETE RESTRICT,
            run_id INTEGER NOT NULL REFERENCES calculation_runs(id) ON DELETE RESTRICT,
            employee_id TEXT REFERENCES employees(employee_id) ON UPDATE CASCADE,
            output_path TEXT NOT NULL,
            template_sha256 TEXT NOT NULL,
            output_sha256 TEXT,
            sheet_manifest_json TEXT NOT NULL,
            output_format TEXT NOT NULL DEFAULT 'xlsx',
            exported_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit_events (
            id INTEGER PRIMARY KEY,
            occurred_at TEXT NOT NULL,
            action TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            before_json TEXT,
            after_json TEXT,
            reason TEXT NOT NULL,
            actor TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS master_data_imports (
            id INTEGER PRIMARY KEY,
            sha256 TEXT NOT NULL UNIQUE,
            file_name TEXT NOT NULL,
            employee_count INTEGER NOT NULL,
            imported_at TEXT NOT NULL,
            actor TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS employee_entitlements (
            id INTEGER PRIMARY KEY,
            employee_id TEXT NOT NULL REFERENCES employees(employee_id) ON UPDATE CASCADE,
            entitlement_type TEXT NOT NULL CHECK(entitlement_type IN (
                'childcare_7h','female_early_leave','maternity','prenatal','special_policy'
            )),
            effective_from TEXT NOT NULL,
            effective_to TEXT,
            details_json TEXT NOT NULL DEFAULT '{}',
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(employee_id,entitlement_type,effective_from)
        );
        CREATE INDEX IF NOT EXISTS idx_entitlements_employee_dates
            ON employee_entitlements(employee_id,effective_from,effective_to,active);
        CREATE TABLE IF NOT EXISTS hr_requests (
            id INTEGER PRIMARY KEY,
            employee_id TEXT NOT NULL REFERENCES employees(employee_id) ON UPDATE CASCADE,
            request_type TEXT NOT NULL CHECK(request_type IN (
                'annual_leave','wfh','paid_personal','social_insurance','unpaid','maternity',
                'prenatal','sick','child_sick','marriage','child_marriage','bereavement',
                'female_early_leave','childcare','company_welfare'
            )),
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            fraction TEXT NOT NULL DEFAULT '1',
            period TEXT NOT NULL DEFAULT 'full' CHECK(period IN ('full','morning','afternoon','hours')),
            paid_source TEXT NOT NULL DEFAULT 'company' CHECK(paid_source IN ('company','social_insurance','unpaid')),
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('draft','pending','approved','rejected','cancelled')),
            reason TEXT NOT NULL DEFAULT '',
            planned_work TEXT NOT NULL DEFAULT '',
            completed_work TEXT NOT NULL DEFAULT '',
            sensitive INTEGER NOT NULL DEFAULT 0 CHECK(sensitive IN (0,1)),
            submitted_at TEXT,
            decided_at TEXT,
            decided_by TEXT,
            decision_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            revision INTEGER NOT NULL DEFAULT 1,
            CHECK(end_date >= start_date)
        );
        CREATE INDEX IF NOT EXISTS idx_requests_employee_dates
            ON hr_requests(employee_id,start_date,end_date,status);
        CREATE TABLE IF NOT EXISTS request_attachments (
            id INTEGER PRIMARY KEY,
            request_id INTEGER NOT NULL REFERENCES hr_requests(id) ON DELETE CASCADE,
            attachment_type TEXT NOT NULL,
            local_path TEXT NOT NULL,
            sha256 TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS policy_versions (
            id INTEGER PRIMARY KEY,
            policy_key TEXT NOT NULL,
            effective_from TEXT NOT NULL,
            effective_to TEXT,
            value_json TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
            created_at TEXT NOT NULL,
            created_by TEXT NOT NULL,
            UNIQUE(policy_key,effective_from)
        );
        CREATE TABLE IF NOT EXISTS opening_balances (
            employee_id TEXT NOT NULL, year INTEGER NOT NULL, kind TEXT NOT NULL,
            entitlement TEXT, used_to_date TEXT, as_of_date TEXT NOT NULL,
            PRIMARY KEY(employee_id, year, kind)
        );
        CREATE INDEX IF NOT EXISTS idx_periods_lookup ON periods(year,month,status,version);
        CREATE INDEX IF NOT EXISTS idx_monthly_employee ON monthly_summaries(employee_id,run_id);
        CREATE INDEX IF NOT EXISTS idx_benefit_employee_type ON benefit_ledger(employee_id,benefit_type,work_date);
        CREATE INDEX IF NOT EXISTS idx_audit_entity_time ON audit_events(entity_type,entity_id,occurred_at);
        CREATE INDEX IF NOT EXISTS idx_requests_status_dates ON hr_requests(status,start_date,end_date);
        CREATE INDEX IF NOT EXISTS idx_policy_effective ON policy_versions(policy_key,effective_from,effective_to,active);
        """)
        self._ensure_column("periods", "standard_days", "TEXT")
        self._ensure_column("periods", "rules_json", "TEXT")
        self._ensure_column("periods", "opened_at", "TEXT")
        self._ensure_column("adjustments", "updated_at", "TEXT")
        self._ensure_column("adjustments", "actor", "TEXT NOT NULL DEFAULT 'local-user'")
        self._ensure_column("adjustments", "revision", "INTEGER NOT NULL DEFAULT 1")
        self._ensure_column("adjustments", "voided_at", "TEXT")
        self._ensure_column("exports", "output_format", "TEXT NOT NULL DEFAULT 'xlsx'")
        self._ensure_column("employees", "gender", "TEXT")
        self._ensure_column("employees", "company_start_date", "TEXT")
        self._ensure_column("employees", "contract_start_date", "TEXT")
        self._ensure_column("employees", "contract_type", "TEXT")
        self._ensure_column("employees", "manager_name", "TEXT")
        self._ensure_column("employees", "employment_status", "TEXT NOT NULL DEFAULT 'active'")
        self._ensure_column("employees", "master_verified", "INTEGER NOT NULL DEFAULT 0")
        self._ensure_column("monthly_summaries", "attendance_deduction", "TEXT NOT NULL DEFAULT '0'")
        self._ensure_column("monthly_summaries", "leave_entitlement", "TEXT NOT NULL DEFAULT '12'")
        self.connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_employees_status ON employees(employment_status,active)"
        )
        self.connection.execute(
            "INSERT INTO schema_meta(key,value) VALUES('schema_version',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(SCHEMA_VERSION),),
        )
        self.connection.execute("""
            INSERT OR IGNORE INTO policy_versions(
                policy_key,effective_from,value_json,active,created_at,created_by
            ) VALUES('attendance_policy','2026-01-01',?,1,?,'system-migration')
        """, (json.dumps({
            "work_start": "09:00", "lunch": ["12:00", "13:15"], "standard_end": "18:15",
            "standard_minutes": 480, "childcare_minutes": 420, "rounding_minutes": 5,
            "leave_monthly": 1, "leave_monthly_limit": 3, "wfh_monthly_limit": 3,
            "wfh_annual_limit": 12, "attendance_bonus": 300000, "bonus_max_lates": 3,
        }, ensure_ascii=False), utc_now()))
        self.connection.commit()

    def _ensure_column(self, table: str, name: str, declaration: str) -> None:
        columns = {row["name"] for row in self.connection.execute(f"PRAGMA table_info({table})")}
        if name not in columns:
            self.connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")

    def ensure_period(self, year: int, month: int, standard_days: Decimal | None = None) -> int:
        row = self.connection.execute(
            "SELECT id FROM periods WHERE year=? AND month=? AND version=0", (year, month),
        ).fetchone()
        if row:
            if standard_days is not None:
                self.connection.execute(
                    "UPDATE periods SET standard_days=? WHERE id=?", (str(standard_days), row["id"]),
                )
                self.connection.commit()
            return int(row["id"])
        cursor = self.connection.execute(
            "INSERT INTO periods(year,month,status,version,standard_days,opened_at) VALUES(?,?,'open',0,?,?)",
            (year, month, str(standard_days) if standard_days is not None else None, utc_now()),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def upsert_employee(
        self, employee_id: str, full_name: str, *, job_title: str | None = None,
        department: str | None = None, hire_date: date | None = None,
        gender: str | None = None, company_start_date: date | None = None,
        contract_start_date: date | None = None, contract_type: str | None = None,
        manager_name: str | None = None, employment_status: str | None = None,
    ) -> None:
        now = utc_now()
        self.connection.execute("""
            INSERT INTO employees(
                employee_id,full_name,job_title,department,hire_date,created_at,updated_at,
                gender,company_start_date,contract_start_date,contract_type,manager_name,employment_status
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(employee_id) DO UPDATE SET
                full_name=excluded.full_name,
                job_title=COALESCE(excluded.job_title,employees.job_title),
                department=COALESCE(excluded.department,employees.department),
                hire_date=COALESCE(excluded.hire_date,employees.hire_date),
                gender=COALESCE(excluded.gender,employees.gender),
                company_start_date=COALESCE(excluded.company_start_date,employees.company_start_date),
                contract_start_date=COALESCE(excluded.contract_start_date,employees.contract_start_date),
                contract_type=COALESCE(excluded.contract_type,employees.contract_type),
                manager_name=COALESCE(excluded.manager_name,employees.manager_name),
                employment_status=COALESCE(excluded.employment_status,employees.employment_status),
                updated_at=excluded.updated_at
        """, (
            employee_id, full_name, job_title, department, hire_date.isoformat() if hire_date else None,
            now, now, gender,
            company_start_date.isoformat() if company_start_date else None,
            contract_start_date.isoformat() if contract_start_date else None,
            contract_type, manager_name, employment_status or "active",
        ))

    def save_master_profiles(
        self, profiles: list[dict[str, Any]], source: str | Path, actor: str = "local-user",
    ) -> int:
        """Import HR master data independently from attendance input."""
        source_path = Path(source)
        digest = self.file_sha256(source_path)
        with self.connection:
            for profile in profiles:
                employee_id = str(profile["employee_id"])
                before_row = self.connection.execute(
                    "SELECT * FROM employees WHERE employee_id=?", (employee_id,),
                ).fetchone()
                before = dict(before_row) if before_row else None
                self.upsert_employee(
                    employee_id, str(profile["full_name"]),
                    gender=profile.get("gender"),
                    company_start_date=profile.get("company_start_date"),
                    contract_start_date=profile.get("contract_start_date"),
                    contract_type=profile.get("contract_type"),
                    manager_name=profile.get("manager_name"),
                    employment_status=profile.get("employment_status") or "active",
                )
                self.connection.execute(
                    "UPDATE employees SET master_verified=1 WHERE employee_id=?", (employee_id,),
                )
                childcare_from = profile.get("childcare_from")
                childcare_to = profile.get("childcare_to")
                if childcare_from and childcare_to:
                    now = utc_now()
                    self.connection.execute("""
                        INSERT INTO employee_entitlements(
                            employee_id,entitlement_type,effective_from,effective_to,
                            details_json,active,created_at,updated_at
                        ) VALUES(?,? ,?,?,?,1,?,?)
                        ON CONFLICT(employee_id,entitlement_type,effective_from) DO UPDATE SET
                            effective_to=excluded.effective_to,details_json=excluded.details_json,
                            active=1,updated_at=excluded.updated_at
                    """, (
                        employee_id, "childcare_7h", childcare_from.isoformat(), childcare_to.isoformat(),
                        json.dumps({"source": "master_data"}, ensure_ascii=False), now, now,
                    ))
                after_row = self.connection.execute(
                    "SELECT * FROM employees WHERE employee_id=?", (employee_id,),
                ).fetchone()
                self._insert_audit(
                    "master_upsert", "employee", employee_id, before, dict(after_row),
                    "Nhập master data nhân sự", actor,
                )
            self.connection.execute("""
                INSERT INTO master_data_imports(sha256,file_name,employee_count,imported_at,actor)
                VALUES(?,?,?,?,?) ON CONFLICT(sha256) DO UPDATE SET
                    employee_count=excluded.employee_count,imported_at=excluded.imported_at,actor=excluded.actor
            """, (digest, source_path.name, len(profiles), utc_now(), actor))
        return len(profiles)

    def list_employees(self, active_only: bool = False) -> list[sqlite3.Row]:
        where = "WHERE employment_status='active' AND active=1" if active_only else ""
        rows = list(self.connection.execute(
            f"SELECT * FROM employees {where} ORDER BY full_name COLLATE NOCASE,employee_id"
        ))
        # HR master data is authoritative when an attendance file accidentally
        # introduces another ID with the exact same normalized name.
        chosen: dict[str, sqlite3.Row] = {}
        for row in rows:
            key = " ".join(unicodedata.normalize("NFC", row["full_name"]).casefold().split())
            current = chosen.get(key)
            if current is None or (row["master_verified"] and not current["master_verified"]):
                chosen[key] = row
        return sorted(chosen.values(), key=lambda row: (row["full_name"].casefold(), row["employee_id"]))

    def canonical_employee_id(self, employee_id: str, full_name: str) -> str:
        key = " ".join(unicodedata.normalize("NFC", full_name).casefold().split())
        matches = [
            row for row in self.connection.execute(
                "SELECT employee_id,full_name FROM employees WHERE master_verified=1"
            )
            if " ".join(unicodedata.normalize("NFC", row["full_name"]).casefold().split()) == key
        ]
        return matches[0]["employee_id"] if len(matches) == 1 else employee_id

    def employee_profile(self, employee_id: str) -> sqlite3.Row | None:
        return self.connection.execute(
            "SELECT * FROM employees WHERE employee_id=?", (employee_id,),
        ).fetchone()

    def benefit_remaining(self, employee_id: str, year: int, benefit_type: str) -> Decimal | None:
        row = self.connection.execute("""
            SELECT entitlement,used_to_date FROM benefit_opening_balances
            WHERE employee_id=? AND year=? AND benefit_type=?
        """, (employee_id, year, benefit_type)).fetchone()
        if not row or row["entitlement"] is None:
            return None
        return max(Decimal("0"), Decimal(row["entitlement"]) - Decimal(row["used_to_date"] or "0"))

    def set_benefit_remaining(
        self, employee_id: str, year: int, benefit_type: str, remaining: Decimal,
        note: str = "", actor: str = "local-user",
    ) -> None:
        if benefit_type not in {"leave", "wfh"} or remaining < 0:
            raise ValueError("Số dư phép/WFH không hợp lệ")
        before_row = self.connection.execute("""
            SELECT * FROM benefit_opening_balances
            WHERE employee_id=? AND year=? AND benefit_type=?
        """, (employee_id, year, benefit_type)).fetchone()
        before = dict(before_row) if before_row else None
        now = utc_now()
        with self.connection:
            self.connection.execute("""
                INSERT INTO benefit_opening_balances(
                    employee_id,year,benefit_type,entitlement,used_to_date,as_of_date,source_note,updated_at
                ) VALUES(?,?,?,?,0,?,?,?)
                ON CONFLICT(employee_id,year,benefit_type) DO UPDATE SET
                    entitlement=excluded.entitlement,used_to_date='0',as_of_date=excluded.as_of_date,
                    source_note=excluded.source_note,updated_at=excluded.updated_at
            """, (employee_id, year, benefit_type, str(remaining), f"{year:04d}-01-01", note, now))
            after = dict(self.connection.execute("""
                SELECT * FROM benefit_opening_balances
                WHERE employee_id=? AND year=? AND benefit_type=?
            """, (employee_id, year, benefit_type)).fetchone())
            self._insert_audit(
                "balance_override", "benefit_balance", f"{employee_id}:{year}:{benefit_type}",
                before, after, note or "Điều chỉnh số dư quyền lợi", actor,
            )

    def save_company_holiday(
        self, holiday_date: date, name: str, note: str = "", actor: str = "local-user",
    ) -> int:
        code = f"holiday-{holiday_date.isoformat()}"
        now = utc_now()
        before_row = self.connection.execute(
            "SELECT * FROM company_calendar_events WHERE event_code=?", (code,),
        ).fetchone()
        before = dict(before_row) if before_row else None
        with self.connection:
            self.connection.execute("""
                INSERT INTO company_calendar_events(
                    event_code,event_type,source_date,name,note,active,revision,created_at,updated_at
                ) VALUES(?,'holiday',?,?,?,1,1,?,?)
                ON CONFLICT(event_code) DO UPDATE SET
                    name=excluded.name,note=excluded.note,active=1,
                    revision=company_calendar_events.revision+1,updated_at=excluded.updated_at
            """, (code, holiday_date.isoformat(), name, note, now, now))
            row = self.connection.execute(
                "SELECT * FROM company_calendar_events WHERE event_code=?", (code,),
            ).fetchone()
            self._insert_audit(
                "calendar_upsert", "company_calendar_event", code, before, dict(row),
                note or name, actor,
            )
        return int(row["id"])

    def company_holidays(self, year: int) -> dict[date, str]:
        return {
            date.fromisoformat(row["source_date"]): row["name"]
            for row in self.connection.execute("""
                SELECT source_date,name FROM company_calendar_events
                WHERE event_type='holiday' AND active=1 AND source_date LIKE ?
                ORDER BY source_date
            """, (f"{year:04d}-%",))
        }

    def employee_entitlements(self, employee_id: str) -> list[sqlite3.Row]:
        return list(self.connection.execute("""
            SELECT * FROM employee_entitlements WHERE employee_id=? AND active=1
            ORDER BY effective_from DESC
        """, (employee_id,)))

    def employee_policy(self, employee_id: str, year: int, month: int):
        from timedesk.domain import EmployeePolicy

        employee = self.employee_profile(employee_id)
        if not employee:
            return EmployeePolicy()
        prefix = f"{year:04d}-{month:02d}-%"
        protected = {
            date.fromisoformat(row["start_date"])
            for row in self.connection.execute("""
                SELECT start_date FROM hr_requests
                WHERE employee_id=? AND request_type='female_early_leave'
                  AND status='approved' AND start_date LIKE ?
                ORDER BY start_date LIMIT 3
            """, (employee_id, prefix))
        }
        childcare = self.connection.execute("""
            SELECT effective_from,effective_to FROM employee_entitlements
            WHERE employee_id=? AND entitlement_type='childcare_7h' AND active=1
              AND effective_from<=? AND (effective_to IS NULL OR effective_to>=?)
            ORDER BY effective_from DESC LIMIT 1
        """, (employee_id, f"{year:04d}-{month:02d}-31", f"{year:04d}-{month:02d}-01")).fetchone()
        return EmployeePolicy(
            company_start_date=self._parse_date(employee["company_start_date"] or employee["hire_date"]),
            contract_start_date=self._parse_date(employee["contract_start_date"]),
            gender=employee["gender"] or "",
            childcare_from=self._parse_date(childcare["effective_from"]) if childcare else None,
            childcare_to=self._parse_date(childcare["effective_to"]) if childcare and childcare["effective_to"] else None,
            protected_early_leave_dates=frozenset(protected),
        )

    def create_request(
        self, employee_id: str, request_type: str, start_date: date, end_date: date,
        fraction: Decimal, period: str, paid_source: str, reason: str,
        *, planned_work: str = "", completed_work: str = "", sensitive: bool = False,
        actor: str = "local-user",
    ) -> int:
        if end_date < start_date:
            raise ValueError("Ngày kết thúc phải từ ngày bắt đầu trở đi")
        if self.is_period_closed(start_date.year, start_date.month):
            raise ValueError("Kỳ công đã chốt; không thể tạo đơn mới")
        now = utc_now()
        with self.connection:
            cursor = self.connection.execute("""
                INSERT INTO hr_requests(
                    employee_id,request_type,start_date,end_date,fraction,period,paid_source,
                    status,reason,planned_work,completed_work,sensitive,submitted_at,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,'pending',?,?,?,?,?,?,?)
            """, (
                employee_id, request_type, start_date.isoformat(), end_date.isoformat(), str(fraction),
                period, paid_source, reason, planned_work, completed_work, int(sensitive), now, now, now,
            ))
            request_id = int(cursor.lastrowid)
            self._insert_audit(
                "submit", "hr_request", str(request_id), None,
                {"employee_id": employee_id, "request_type": request_type, "start_date": start_date},
                reason or "Tạo đơn", actor,
            )
        return request_id

    def decide_request(
        self, request_id: int, decision: str, note: str, actor: str = "local-user",
    ) -> None:
        if decision not in {"approved", "rejected", "cancelled"}:
            raise ValueError("Trạng thái phê duyệt không hợp lệ")
        row = self.connection.execute("SELECT * FROM hr_requests WHERE id=?", (request_id,)).fetchone()
        if not row:
            raise ValueError("Không tìm thấy đơn")
        if decision == "approved" and row["request_type"] == "wfh":
            attachment = self.connection.execute(
                "SELECT 1 FROM request_attachments WHERE request_id=? LIMIT 1", (request_id,),
            ).fetchone()
            if not row["planned_work"] or not row["completed_work"] or not attachment:
                raise ValueError("Đơn WFH thiếu kế hoạch, kết quả cuối ngày hoặc minh chứng")
        if decision == "approved" and row["request_type"] in {"annual_leave", "wfh"}:
            self._validate_request_limits(row, request_id)
        if decision == "approved":
            self._validate_special_request(row, request_id)
        start = date.fromisoformat(row["start_date"])
        if self.is_period_closed(start.year, start.month):
            raise ValueError("Kỳ công đã chốt; không thể thay đổi đơn")
        before = dict(row)
        now = utc_now()
        with self.connection:
            self.connection.execute("""
                UPDATE hr_requests SET status=?,decision_note=?,decided_at=?,decided_by=?,
                    updated_at=?,revision=revision+1 WHERE id=?
            """, (decision, note, now, actor, now, request_id))
            after = dict(self.connection.execute(
                "SELECT * FROM hr_requests WHERE id=?", (request_id,),
            ).fetchone())
            self._insert_audit(
                "decision", "hr_request", str(request_id), before, after,
                note or decision, actor,
            )

    def _validate_request_limits(self, request: sqlite3.Row, request_id: int) -> None:
        request_type = request["request_type"]
        monthly: dict[tuple[int, int], Decimal] = {}
        annual: dict[int, Decimal] = {}
        rows = list(self.connection.execute("""
            SELECT * FROM hr_requests
            WHERE employee_id=? AND request_type=? AND status='approved' AND id<>?
        """, (request["employee_id"], request_type, request_id)))
        rows.append(request)
        for row in rows:
            current = date.fromisoformat(row["start_date"])
            end = date.fromisoformat(row["end_date"])
            fraction = Decimal(row["fraction"])
            while current <= end:
                if current.weekday() < 5:
                    key = (current.year, current.month)
                    monthly[key] = monthly.get(key, Decimal("0")) + fraction
                    annual[current.year] = annual.get(current.year, Decimal("0")) + fraction
                current = date.fromordinal(current.toordinal() + 1)
        if any(value > Decimal("3") for value in monthly.values()):
            label = "WFH" if request_type == "wfh" else "nghỉ phép"
            raise ValueError(f"Vượt giới hạn 3 ngày {label} trong một tháng")
        if request_type == "wfh" and any(value > Decimal("12") for value in annual.values()):
            raise ValueError("Vượt giới hạn 12 ngày WFH trong một năm")

    def _validate_special_request(self, request: sqlite3.Row, request_id: int) -> None:
        request_type = request["request_type"]
        start = date.fromisoformat(request["start_date"])
        end = date.fromisoformat(request["end_date"])
        calendar_days = (end - start).days + 1
        maximums = {"marriage": 3, "child_marriage": 1, "bereavement": 3}
        if request_type in maximums and calendar_days > maximums[request_type]:
            raise ValueError(f"Loại đơn này tối đa {maximums[request_type]} ngày")
        if request_type == "female_early_leave":
            employee = self.employee_profile(request["employee_id"])
            if not employee or str(employee["gender"] or "").casefold() not in {"nữ", "nu", "female"}:
                raise ValueError("Chế độ về sớm này chỉ áp dụng cho lao động nữ đủ điều kiện")
            count = self.connection.execute("""
                SELECT COUNT(*) FROM hr_requests
                WHERE employee_id=? AND request_type='female_early_leave' AND status='approved'
                  AND start_date LIKE ? AND id<>?
            """, (request["employee_id"], f"{start.year:04d}-{start.month:02d}-%", request_id)).fetchone()[0]
            if int(count) + calendar_days > 3:
                raise ValueError("Chế độ về từ 15:30 tối đa 3 ngày trong tháng")

    def add_request_attachment(
        self, request_id: int, attachment_type: str, local_path: str | Path,
        actor: str = "local-user",
    ) -> int:
        path = Path(local_path)
        if not path.is_file():
            raise FileNotFoundError(path)
        with self.connection:
            cursor = self.connection.execute("""
                INSERT INTO request_attachments(request_id,attachment_type,local_path,sha256,created_at)
                VALUES(?,?,?,?,?)
            """, (request_id, attachment_type, str(path), self.file_sha256(path), utc_now()))
            attachment_id = int(cursor.lastrowid)
            self._insert_audit(
                "attach", "hr_request", str(request_id), None,
                {"attachment_id": attachment_id, "attachment_type": attachment_type},
                "Bổ sung minh chứng", actor,
            )
        return attachment_id

    def list_requests(
        self, employee_id: str | None = None, year: int | None = None,
    ) -> list[sqlite3.Row]:
        clauses: list[str] = []
        values: list[Any] = []
        if employee_id:
            clauses.append("employee_id=?")
            values.append(employee_id)
        if year:
            clauses.append("start_date LIKE ?")
            values.append(f"{year:04d}-%")
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        return list(self.connection.execute(
            "SELECT * FROM hr_requests" + where + " ORDER BY start_date DESC,id DESC", values,
        ))

    def approved_request_adjustments(self, year: int, month: int) -> list[Any]:
        from timedesk.domain import Adjustment, WorkStatus

        prefix = f"{year:04d}-{month:02d}-%"
        mapping = {
            "annual_leave": WorkStatus.LEAVE,
            "wfh": WorkStatus.WFH,
            "paid_personal": WorkStatus.PAID_LEAVE,
            "marriage": WorkStatus.PAID_LEAVE,
            "child_marriage": WorkStatus.PAID_LEAVE,
            "bereavement": WorkStatus.PAID_LEAVE,
            "social_insurance": WorkStatus.SOCIAL_INSURANCE,
            "sick": WorkStatus.SOCIAL_INSURANCE,
            "child_sick": WorkStatus.SOCIAL_INSURANCE,
            "maternity": WorkStatus.SOCIAL_INSURANCE,
            "prenatal": WorkStatus.SOCIAL_INSURANCE,
            "unpaid": WorkStatus.UNPAID,
        }
        values: list[Adjustment] = []
        rows = self.connection.execute("""
            SELECT * FROM hr_requests WHERE status='approved'
              AND (start_date LIKE ? OR end_date LIKE ? OR (start_date<? AND end_date>?))
        """, (prefix, prefix, f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-31"))
        for row in rows:
            status = mapping.get(row["request_type"])
            if status is None:
                continue
            current = date.fromisoformat(row["start_date"])
            end = date.fromisoformat(row["end_date"])
            while current <= end:
                if current.year == year and current.month == month and current.weekday() < 5:
                    values.append(Adjustment(
                        row["employee_id"], current, status, Decimal(row["fraction"]),
                        row["period"], row["reason"], True,
                    ))
                current = date.fromordinal(current.toordinal() + 1)
        return values

    def is_period_closed(self, year: int, month: int) -> bool:
        row = self.connection.execute(
            "SELECT status FROM periods WHERE year=? AND month=? ORDER BY version DESC LIMIT 1",
            (year, month),
        ).fetchone()
        return bool(row and row["status"] == "closed")

    def reopen_period(self, year: int, month: int, reason: str, actor: str) -> int:
        row = self.connection.execute("""
            SELECT id,version,status FROM periods WHERE year=? AND month=?
            ORDER BY version DESC LIMIT 1
        """, (year, month)).fetchone()
        if not row or row["status"] != "closed":
            raise ValueError("Kỳ công chưa ở trạng thái đã chốt")
        if not reason.strip():
            raise ValueError("Mở lại kỳ phải có lý do")
        with self.connection:
            self.connection.execute(
                "UPDATE periods SET status='reopened' WHERE id=?", (row["id"],),
            )
            self._insert_audit(
                "reopen", "period", f"{year}-{month:02d}-v{row['version']}",
                {"status": "closed"}, {"status": "reopened"}, reason, actor,
            )
        return int(row["version"])

    def save_import_preview(self, source: str | Path, preview: Any, standard_days: Decimal) -> int | None:
        """Persist an accepted preview once; importing the same file is idempotent."""
        if not preview.records:
            return None
        source_path = Path(source)
        digest = self.file_sha256(source_path)
        stat = source_path.stat()
        first = min(record.work_date for record in preview.records)
        last = max(record.work_date for record in preview.records)
        period_id = self.ensure_period(first.year, first.month, standard_days)
        history_periods = {
            (year, month): self.ensure_period(year, month)
            for _, year, _, month in preview.benefit_history
        }
        with self.connection:
            self.connection.execute("""
                INSERT INTO source_files(sha256,original_path,file_name,size_bytes,modified_ns,imported_at)
                VALUES(?,?,?,?,?,?) ON CONFLICT(sha256) DO NOTHING
            """, (digest, str(source_path), source_path.name, stat.st_size, stat.st_mtime_ns, utc_now()))
            source_id = self.connection.execute(
                "SELECT id FROM source_files WHERE sha256=?", (digest,),
            ).fetchone()["id"]
            self.connection.execute("""
                INSERT INTO import_batches(
                    source_file_id,period_id,sheet_name,mapping_json,status,employee_count,
                    record_count,skipped_count,date_from,date_to,imported_at
                ) VALUES(?,?,?,?,'accepted',?,?,?,?,?,?)
                ON CONFLICT(source_file_id,sheet_name,period_id) DO UPDATE SET
                    employee_count=excluded.employee_count,record_count=excluded.record_count,
                    skipped_count=excluded.skipped_count,date_from=excluded.date_from,date_to=excluded.date_to
            """, (
                source_id, period_id, preview.sheet_name, json.dumps({
                    "employee_id": 1, "employee_name": 2, "work_date": 3,
                    "weekday": 4, "check_in": 5, "check_out": 6,
                }), preview.employee_count, len(preview.records), len(preview.skipped_rows),
                first.isoformat(), last.isoformat(), utc_now(),
            ))
            batch_id = self.connection.execute(
                "SELECT id FROM import_batches WHERE source_file_id=? AND sheet_name=? AND period_id=?",
                (source_id, preview.sheet_name, period_id),
            ).fetchone()["id"]
            for record in preview.records:
                profile = preview.employee_profiles.get(record.employee_id, {})
                hire_date = self._parse_date(profile.get("hire_date"))
                self.upsert_employee(
                    record.employee_id, record.employee_name,
                    job_title=profile.get("job_title"), department=profile.get("department"),
                    hire_date=hire_date,
                )
                self.connection.execute("""
                    INSERT INTO attendance_raw(
                        batch_id,employee_id,work_date,weekday_label,check_in,check_out,source_row,raw_json
                    ) VALUES(?,?,?,?,?,?,?,?)
                    ON CONFLICT(batch_id,source_row) DO UPDATE SET
                        employee_id=excluded.employee_id,work_date=excluded.work_date,
                        weekday_label=excluded.weekday_label,check_in=excluded.check_in,check_out=excluded.check_out
                """, (
                    batch_id, record.employee_id, record.work_date.isoformat(), record.weekday_label,
                    record.check_in.isoformat() if record.check_in else None,
                    record.check_out.isoformat() if record.check_out else None,
                    record.source_row or 0, json.dumps({"source_file": record.source_file}, ensure_ascii=False),
                ))
            for (employee_id, year, kind, month), amount in preview.benefit_history.items():
                benefit_period_id = history_periods[(year, month)]
                work_date = f"{year:04d}-{month:02d}-01"
                existing = self.connection.execute("""
                    SELECT id FROM benefit_ledger
                    WHERE employee_id=? AND period_id=? AND benefit_type=?
                      AND transaction_type='usage' AND work_date=? AND adjustment_id IS NULL
                """, (employee_id, benefit_period_id, kind, work_date)).fetchone()
                if existing:
                    self.connection.execute(
                        "UPDATE benefit_ledger SET amount=?,note=? WHERE id=?",
                        (str(amount), "Nhập từ lịch sử workbook", existing["id"]),
                    )
                else:
                    self.connection.execute("""
                        INSERT INTO benefit_ledger(
                            employee_id,period_id,benefit_type,transaction_type,amount,work_date,note,created_at
                        ) VALUES(?,?,?,'usage',?,?,?,?)
                    """, (
                        employee_id, benefit_period_id, kind, str(amount), work_date,
                        "Nhập từ lịch sử workbook", utc_now(),
                    ))
            for (employee_id, year, threshold, month), values in preview.attendance_history.items():
                minutes, count = values
                self.connection.execute("""
                    INSERT INTO attendance_monthly_history(
                        employee_id,year,month,threshold,minutes,occurrence_count,source_batch_id,updated_at
                    ) VALUES(?,?,?,?,?,?,?,?)
                    ON CONFLICT(employee_id,year,month,threshold) DO UPDATE SET
                        minutes=excluded.minutes,occurrence_count=excluded.occurrence_count,
                        source_batch_id=excluded.source_batch_id,updated_at=excluded.updated_at
                """, (employee_id, year, month, threshold, minutes, count, batch_id, utc_now()))
        return int(batch_id)

    def save_calculation(self, batch_id: int, result: Any, standard_days: Decimal) -> int:
        """Replace a derived run atomically; source and adjustments remain untouched."""
        if not result.summaries:
            raise ValueError("Không có kết quả để lưu")
        summary0 = result.summaries[0]
        if self.is_period_closed(summary0.year, summary0.month):
            raise ValueError("Kỳ công đã chốt; cần mở lại kỳ trước khi tính lại")
        period_id = self.ensure_period(summary0.year, summary0.month, standard_days)
        run_key = hashlib.sha256(
            f"{batch_id}|{summary0.year}-{summary0.month}|{standard_days}".encode()
        ).hexdigest()
        rules_snapshot = json.dumps({
            "work_start": "09:00", "lunch_start": "12:00", "lunch_end": "13:15",
            "standard_end": "18:15", "early_threshold": "16:00", "late_secondary": "09:30",
            "rounding_minutes": 5, "standard_day_minutes": 480, "childcare_day_minutes": 420,
            "leave_monthly_limit": 3, "wfh_monthly_limit": 3, "wfh_annual_entitlement": 12,
        }, ensure_ascii=False, sort_keys=True)
        with self.connection:
            existing = self.connection.execute(
                "SELECT id FROM calculation_runs WHERE run_key=?", (run_key,),
            ).fetchone()
            if existing:
                run_id = int(existing["id"])
                self.connection.execute("DELETE FROM day_results WHERE run_id=?", (run_id,))
                self.connection.execute("DELETE FROM monthly_summaries WHERE run_id=?", (run_id,))
                self.connection.execute("DELETE FROM issues WHERE run_id=?", (run_id,))
                self.connection.execute(
                    "UPDATE calculation_runs SET status='running',rules_json=?,started_at=?,completed_at=NULL,error_message=NULL WHERE id=?",
                    (rules_snapshot, utc_now(), run_id),
                )
            else:
                cursor = self.connection.execute("""
                    INSERT INTO calculation_runs(period_id,batch_id,run_key,standard_days,rules_json,status,started_at)
                    VALUES(?,?,?,?,?,'running',?)
                """, (period_id, batch_id, run_key, str(standard_days), rules_snapshot, utc_now()))
                run_id = int(cursor.lastrowid)
            for summary in result.summaries:
                self.upsert_employee(summary.employee_id, summary.employee_name)
                self.connection.execute("""
                    INSERT INTO monthly_summaries(
                        run_id,employee_id,actual_days,standard_days,finalized_days,late_count,
                        late_minutes,early_minutes,attendance_bonus,leave_accrued,leave_used,
                        leave_remaining,wfh_accrued,wfh_used,wfh_remaining,attendance_deduction,leave_entitlement
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    run_id, summary.employee_id, str(summary.actual_days), str(summary.standard_days),
                    str(summary.finalized_days), summary.late_count, summary.late_minutes,
                    summary.early_minutes, summary.attendance_bonus, str(summary.leave_accrued),
                    str(summary.leave_used), self._decimal_or_none(summary.leave_remaining),
                    str(summary.wfh_accrued), str(summary.wfh_used), self._decimal_or_none(summary.wfh_remaining),
                    str(summary.attendance_deduction),
                    str(summary.leave_entitlement),
                ))
                for day in summary.day_results:
                    record = day.record
                    self.connection.execute("""
                        INSERT INTO day_results(
                            run_id,employee_id,work_date,status,check_in,check_out,rounded_in,rounded_out,
                            worked_minutes,credited_days,late_minutes,late_930_minutes,early_minutes,leave_used,wfh_used
                        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        run_id, summary.employee_id, record.work_date.isoformat(), day.status.value,
                        record.check_in.isoformat() if record.check_in else None,
                        record.check_out.isoformat() if record.check_out else None,
                        day.rounded_in.isoformat() if day.rounded_in else None,
                        day.rounded_out.isoformat() if day.rounded_out else None,
                        day.worked_minutes, str(day.credited_days), day.late_minutes,
                        day.late_930_minutes, day.early_minutes, str(day.leave_used), str(day.wfh_used),
                    ))
                    self._save_issues(period_id, run_id, summary.employee_id, record.work_date, day.issues)
                self._save_issues(period_id, run_id, summary.employee_id, None, summary.issues)
            self._save_issues(period_id, run_id, None, None, result.preview.issues)
            self.connection.execute(
                "UPDATE calculation_runs SET status='completed',completed_at=? WHERE id=?", (utc_now(), run_id),
            )
            self.connection.execute("UPDATE periods SET status='calculated' WHERE id=?", (period_id,))
        return run_id

    def _save_issues(
        self, period_id: int, run_id: int, employee_id: str | None,
        work_date: date | None, issues: Iterable[Any],
    ) -> None:
        for issue in issues:
            self.connection.execute("""
                INSERT INTO issues(period_id,run_id,employee_id,work_date,code,severity,message,created_at)
                VALUES(?,?,?,?,?,?,?,?)
            """, (
                period_id, run_id, employee_id, work_date.isoformat() if work_date else None,
                issue.code, issue.severity, issue.message, utc_now(),
            ))

    def save_adjustment(
        self, employee_id: str, work_date: date, status: str, fraction: Decimal,
        period: str, reason: str, actor: str = "local-user",
    ) -> int:
        if self.is_period_closed(work_date.year, work_date.month):
            raise ValueError("Kỳ công đã chốt; không thể lưu điều chỉnh")
        before_row = self.connection.execute("""
            SELECT * FROM adjustments
            WHERE employee_id=? AND work_date=? AND voided_at IS NULL ORDER BY revision DESC LIMIT 1
        """, (employee_id, work_date.isoformat())).fetchone()
        before = dict(before_row) if before_row else None
        revision = int(before_row["revision"]) + 1 if before_row else 1
        now = utc_now()
        with self.connection:
            if before_row:
                self.connection.execute(
                    "UPDATE adjustments SET voided_at=?,updated_at=? WHERE id=?", (now, now, before_row["id"]),
                )
            cursor = self.connection.execute("""
                INSERT INTO adjustments(
                    employee_id,work_date,status,fraction,period,reason,confirmed,created_at,updated_at,actor,revision
                ) VALUES(?,?,?,?,?,?,1,?,?,?,?)
            """, (
                employee_id, work_date.isoformat(), status, str(fraction), period, reason,
                now, now, actor, revision,
            ))
            adjustment_id = int(cursor.lastrowid)
            self._insert_audit(
                "save", "adjustment", str(adjustment_id), before, {
                    "employee_id": employee_id, "work_date": work_date.isoformat(),
                    "status": status, "fraction": str(fraction), "period": period,
                }, reason or "Điều chỉnh lịch công", actor,
            )
        return adjustment_id

    def current_adjustments(self, employee_id: str, year: int, month: int) -> list[sqlite3.Row]:
        prefix = f"{year:04d}-{month:02d}-%"
        return list(self.connection.execute("""
            SELECT * FROM adjustments WHERE employee_id=? AND work_date LIKE ? AND voided_at IS NULL
            ORDER BY work_date
        """, (employee_id, prefix)))

    def delete_adjustment(
        self, employee_id: str, work_date: date, reason: str = "Xóa điều chỉnh", actor: str = "local-user",
    ) -> bool:
        if self.is_period_closed(work_date.year, work_date.month):
            raise ValueError("Kỳ công đã chốt; không thể xóa điều chỉnh")
        row = self.connection.execute("""
            SELECT * FROM adjustments WHERE employee_id=? AND work_date=? AND voided_at IS NULL
            ORDER BY revision DESC LIMIT 1
        """, (employee_id, work_date.isoformat())).fetchone()
        if not row:
            return False
        now = utc_now()
        with self.connection:
            self.connection.execute(
                "UPDATE adjustments SET voided_at=?,updated_at=? WHERE id=?", (now, now, row["id"]),
            )
            self._insert_audit(
                "delete", "adjustment", str(row["id"]), dict(row), None, reason, actor,
            )
        return True

    def calendar_rows(self, employee_id: str, year: int, month: int) -> list[sqlite3.Row]:
        """Return only real calculated states; no demo rows are synthesized."""
        prefix = f"{year:04d}-{month:02d}-%"
        return list(self.connection.execute("""
            WITH latest_run AS (
                SELECT cr.id FROM calculation_runs cr
                JOIN periods p ON p.id=cr.period_id
                JOIN day_results owned ON owned.run_id=cr.id AND owned.employee_id=?
                WHERE p.year=? AND p.month=? AND cr.status='completed'
                ORDER BY cr.completed_at DESC LIMIT 1
            )
            SELECT dr.work_date,dr.status,dr.credited_days,dr.check_in,dr.check_out,
                   dr.late_minutes,dr.early_minutes,
                   EXISTS(
                       SELECT 1 FROM issues i
                       WHERE i.run_id=dr.run_id AND i.employee_id=dr.employee_id
                         AND i.work_date=dr.work_date AND i.state='open'
                   ) AS has_issue
            FROM day_results dr WHERE dr.run_id=(SELECT id FROM latest_run)
              AND dr.employee_id=? AND dr.work_date LIKE ? ORDER BY dr.work_date
        """, (employee_id, year, month, employee_id, prefix)))

    def export_context(self, employee_id: str, year: int) -> dict[str, Any]:
        """Build the annual values required by the seven-sheet workbook."""
        employee_row = self.connection.execute(
            "SELECT * FROM employees WHERE employee_id=?", (employee_id,),
        ).fetchone()
        context: dict[str, Any] = {
            "employee": dict(employee_row) if employee_row else {},
            "leave_by_month": {}, "wfh_by_month": {},
            "attendance_9h": {}, "attendance_930": {},
        }
        for row in self.connection.execute("""
            SELECT p.month,bl.benefit_type,SUM(CAST(bl.amount AS REAL)) AS amount
            FROM benefit_ledger bl JOIN periods p ON p.id=bl.period_id
            WHERE bl.employee_id=? AND p.year=? AND bl.transaction_type='usage'
            GROUP BY p.month,bl.benefit_type
        """, (employee_id, year)):
            target = "leave_by_month" if row["benefit_type"] == "leave" else "wfh_by_month"
            context[target][row["month"]] = Decimal(str(row["amount"] or 0))
        for row in self.connection.execute("""
            SELECT * FROM attendance_monthly_history WHERE employee_id=? AND year=?
        """, (employee_id, year)):
            target = "attendance_930" if row["threshold"] == "9h30" else "attendance_9h"
            context[target][row["month"]] = {
                "minutes": row["minutes"], "count": row["occurrence_count"],
            }
        for month in range(1, 13):
            run = self.connection.execute("""
                SELECT cr.id FROM calculation_runs cr
                JOIN periods p ON p.id=cr.period_id
                JOIN monthly_summaries ms ON ms.run_id=cr.id AND ms.employee_id=?
                WHERE p.year=? AND p.month=? AND cr.status='completed'
                ORDER BY cr.completed_at DESC LIMIT 1
            """, (employee_id, year, month)).fetchone()
            if not run:
                continue
            run_id = int(run["id"])
            summary = self.connection.execute(
                "SELECT * FROM monthly_summaries WHERE run_id=? AND employee_id=?",
                (run_id, employee_id),
            ).fetchone()
            context["leave_by_month"][month] = Decimal(summary["leave_used"])
            context["wfh_by_month"][month] = Decimal(summary["wfh_used"])
            rows = list(self.connection.execute("""
                SELECT late_minutes,late_930_minutes,early_minutes
                FROM day_results WHERE run_id=? AND employee_id=?
            """, (run_id, employee_id)))
            context["attendance_9h"][month] = {
                "minutes": sum(row["late_minutes"] + row["early_minutes"] for row in rows),
                "count": sum(1 for row in rows if row["late_minutes"] or row["early_minutes"]),
            }
            context["attendance_930"][month] = {
                "minutes": sum(row["late_930_minutes"] + row["early_minutes"] for row in rows),
                "count": sum(1 for row in rows if row["late_930_minutes"] or row["early_minutes"]),
            }
        return context

    def employee_monthly_summaries(self, employee_id: str, year: int) -> list[sqlite3.Row]:
        return list(self.connection.execute("""
            WITH ranked AS (
                SELECT ms.*,p.year,p.month,cr.completed_at,
                       ROW_NUMBER() OVER(PARTITION BY p.year,p.month,ms.employee_id ORDER BY cr.completed_at DESC) AS rn
                FROM monthly_summaries ms
                JOIN calculation_runs cr ON cr.id=ms.run_id
                JOIN periods p ON p.id=cr.period_id
                WHERE ms.employee_id=? AND p.year=? AND cr.status='completed'
            )
            SELECT * FROM ranked WHERE rn=1 ORDER BY month
        """, (employee_id, year)))

    def employee_audit_history(self, employee_id: str, limit: int = 100) -> list[sqlite3.Row]:
        return list(self.connection.execute("""
            SELECT * FROM audit_events
            WHERE (entity_type='employee' AND entity_id=?)
               OR (entity_type='hr_request' AND after_json LIKE ?)
               OR (entity_type='adjustment' AND after_json LIKE ?)
            ORDER BY occurred_at DESC LIMIT ?
        """, (employee_id, f'%"employee_id": "{employee_id}"%', f'%"employee_id": "{employee_id}"%', limit)))

    def company_report_data(self, year: int, month: int) -> dict[str, list[dict[str, Any]]]:
        latest: list[dict[str, Any]] = []
        annual: list[dict[str, Any]] = []
        for employee in self.list_employees():
            row = self.connection.execute("""
                SELECT ms.*,p.year,p.month FROM monthly_summaries ms
                JOIN calculation_runs cr ON cr.id=ms.run_id
                JOIN periods p ON p.id=cr.period_id
                WHERE ms.employee_id=? AND p.year=? AND p.month=? AND cr.status='completed'
                ORDER BY cr.completed_at DESC LIMIT 1
            """, (employee["employee_id"], year, month)).fetchone()
            if row:
                item = dict(row)
                item["late_930_minutes"] = self.connection.execute(
                    "SELECT COALESCE(SUM(late_930_minutes),0) FROM day_results WHERE run_id=? AND employee_id=?",
                    (row["run_id"], employee["employee_id"]),
                ).fetchone()[0]
                item.update({"full_name": employee["full_name"], "employee_id": employee["employee_id"]})
                latest.append(item)
            for annual_row in self.employee_monthly_summaries(employee["employee_id"], year):
                annual_item = dict(annual_row)
                annual_item["late_930_minutes"] = self.connection.execute(
                    "SELECT COALESCE(SUM(late_930_minutes),0) FROM day_results WHERE run_id=? AND employee_id=?",
                    (annual_row["run_id"], employee["employee_id"]),
                ).fetchone()[0]
                annual_item.update({"full_name": employee["full_name"], "employee_id": employee["employee_id"]})
                annual.append(annual_item)
        requests = [dict(row) for row in self.list_requests(year=year)]
        issues = [dict(row) for row in self.connection.execute("""
            SELECT i.* FROM issues i JOIN periods p ON p.id=i.period_id
            WHERE p.year=? AND p.month=? ORDER BY i.state,i.employee_id,i.work_date
        """, (year, month))]
        return {"summaries": latest, "annual_summaries": annual, "requests": requests, "issues": issues}

    def record_export(
        self, employee_id: str, year: int, month: int, output_path: str | Path,
        template_path: str | Path | None, manifest: list[str], output_format: str = "xlsx",
    ) -> None:
        run = self.connection.execute("""
            SELECT cr.id AS run_id,p.id AS period_id FROM calculation_runs cr
            JOIN periods p ON p.id=cr.period_id
            JOIN monthly_summaries ms ON ms.run_id=cr.id AND ms.employee_id=?
            WHERE p.year=? AND p.month=? AND cr.status='completed'
            ORDER BY cr.completed_at DESC LIMIT 1
        """, (employee_id, year, month)).fetchone()
        if not run:
            return
        output = Path(output_path)
        self.connection.execute("""
            INSERT INTO exports(
                period_id,run_id,employee_id,output_path,template_sha256,
                output_sha256,sheet_manifest_json,output_format,exported_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
        """, (
            run["period_id"], run["run_id"], employee_id, str(output),
            self.file_sha256(template_path) if template_path else "", self.file_sha256(output),
            json.dumps(manifest, ensure_ascii=False), output_format, utc_now(),
        ))
        self.connection.commit()

    def audit(
        self, action: str, entity_type: str, entity_id: str, *, before: Any = None,
        after: Any = None, reason: str, actor: str,
    ) -> None:
        with self.connection:
            self._insert_audit(action, entity_type, entity_id, before, after, reason, actor)

    def _insert_audit(
        self, action: str, entity_type: str, entity_id: str, before: Any,
        after: Any, reason: str, actor: str,
    ) -> None:
        self.connection.execute(
            "INSERT INTO audit_events VALUES(NULL,?,?,?,?,?,?,?,?)",
            (
                utc_now(), action, entity_type, entity_id,
                json.dumps(before, ensure_ascii=False, default=str) if before is not None else None,
                json.dumps(after, ensure_ascii=False, default=str) if after is not None else None,
                reason, actor,
            ),
        )

    def close_period(self, year: int, month: int, snapshot: Any, reason: str, actor: str) -> int:
        row = self.connection.execute(
            "SELECT COALESCE(MAX(version), 0) AS version FROM periods WHERE year=? AND month=?", (year, month),
        ).fetchone()
        version = int(row["version"]) + 1
        now = utc_now()
        with self.connection:
            self.connection.execute("""
                INSERT INTO periods(year,month,status,version,snapshot_json,opened_at,closed_at)
                VALUES(?,?,'closed',?,?,?,?)
            """, (year, month, version, json.dumps(snapshot, ensure_ascii=False, default=str), now, now))
            self._insert_audit(
                "close", "period", f"{year}-{month:02d}-v{version}", None, snapshot, reason, actor,
            )
        return version

    def backup(self, destination: str | Path) -> Path:
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.connection.commit()
        backup_connection = sqlite3.connect(target)
        try:
            self.connection.backup(backup_connection)
        finally:
            backup_connection.close()
        return target

    @staticmethod
    def restore(backup_path: str | Path, destination: str | Path) -> Path:
        source = Path(backup_path)
        if not source.is_file():
            raise FileNotFoundError(source)
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        return target

    @staticmethod
    def file_sha256(path: str | Path) -> str:
        digest = hashlib.sha256()
        with Path(path).open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _decimal_or_none(value: Decimal | None) -> str | None:
        return None if value is None else str(value)

    @staticmethod
    def _parse_date(value: str | None) -> date | None:
        if not value:
            return None
        for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                pass
        return None

    def close(self) -> None:
        self.connection.close()
