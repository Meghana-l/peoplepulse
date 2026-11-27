"""The pipeline: raw CSV extracts -> clean staging -> warehouse tables (SQLite).

    raw_*  (text, exactly as exported)
      -> sql/01_clean.sql      typed, de-duplicated, bad rows quarantined with a reason
      -> sql/02_warehouse.sql  dim_employee, fact_headcount_monthly, fact_movement_monthly,
                               fact_comp_monthly, fact_requisition

It runs in memory in about a second, so the dashboard builds a fresh warehouse on start-up.
"""
from __future__ import annotations

import csv
import os
import sqlite3
import threading
from typing import Dict, List, Optional

from . import refdata as R

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
SQL = os.path.join(HERE, "sql")

RAW_TABLES = {
    "raw_hris": ("hris_employees.csv", ["employee_id", "department", "level", "location", "manager_id",
                                        "hire_date", "term_date", "term_type", "base_salary"]),
    "raw_payroll": ("payroll_monthly.csv", ["employee_id", "pay_month", "base_pay", "bonus_paid"]),
    "raw_requisition": ("requisitions.csv", ["req_id", "department", "level", "open_date", "filled_date",
                                             "status", "hired_employee_id"]),
}


class Warehouse:
    """A SQLite connection plus a lock, so several web requests can share one warehouse safely."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.lock = threading.Lock()

    def query(self, sql: str, params: tuple = ()) -> List[dict]:
        with self.lock:
            cur = self.conn.execute(sql, params)
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]

    def scalar(self, sql: str, params: tuple = ()):
        rows = self.query(sql, params)
        return next(iter(rows[0].values())) if rows else None


def _load_raw(conn, data_dir: str):
    for table, (fname, cols) in RAW_TABLES.items():
        conn.execute(f"DROP TABLE IF EXISTS {table}")
        conn.execute(f"CREATE TABLE {table} ({', '.join(c + ' TEXT' for c in cols)})")
        with open(os.path.join(data_dir, fname), newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            conn.executemany(
                f"INSERT INTO {table} VALUES ({', '.join('?' for _ in cols)})",
                ([row.get(c, "") for c in cols] for row in reader),
            )


def _load_reference(conn, as_of: str):
    conn.execute("DROP TABLE IF EXISTS ref_level")
    conn.execute("CREATE TABLE ref_level (level TEXT, title TEXT, band_min REAL, band_mid REAL, band_max REAL)")
    conn.executemany("INSERT INTO ref_level VALUES (?,?,?,?,?)", R.LEVELS)
    conn.execute("DROP TABLE IF EXISTS ref_department_alias")
    conn.execute("CREATE TABLE ref_department_alias (alias TEXT PRIMARY KEY, canonical TEXT)")
    conn.executemany("INSERT INTO ref_department_alias VALUES (?,?)", R.DEPT_ALIASES.items())
    conn.execute("DROP TABLE IF EXISTS etl_meta")
    conn.execute("CREATE TABLE etl_meta (as_of TEXT, window_months INTEGER, outlier_low REAL, outlier_high REAL, "
                 "mismatch_tolerance REAL)")
    conn.execute("INSERT INTO etl_meta VALUES (?,?,?,?,?)",
                 (as_of, R.WINDOW_MONTHS, R.OUTLIER_LOW, R.OUTLIER_HIGH, R.MISMATCH_TOLERANCE))


def run_pipeline(data_dir: Optional[str] = None, as_of: str = R.AS_OF, path: str = ":memory:") -> Warehouse:
    conn = sqlite3.connect(path, check_same_thread=False)
    _load_raw(conn, data_dir or DATA)
    _load_reference(conn, as_of)
    for name in sorted(os.listdir(SQL)):
        if name.endswith(".sql"):
            conn.executescript(open(os.path.join(SQL, name), encoding="utf-8").read())
    conn.commit()
    return Warehouse(conn)


_CACHE: Dict[str, Warehouse] = {}
_CACHE_LOCK = threading.Lock()


def get_warehouse() -> Warehouse:
    """The shared warehouse, built once per server process."""
    with _CACHE_LOCK:
        if "wh" not in _CACHE:
            _CACHE["wh"] = run_pipeline()
        return _CACHE["wh"]
