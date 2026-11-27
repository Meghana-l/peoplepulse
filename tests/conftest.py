import csv
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import etl  # noqa: E402


@pytest.fixture(scope="session")
def wh():
    """The warehouse built from the real sample extracts (built once for the whole test run)."""
    return etl.run_pipeline()


def _write(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


@pytest.fixture()
def tiny(tmp_path):
    """A tiny hand-made dataset whose answers are worked out by hand in the tests."""
    hris = [
        ["E1", "Technology", "L2", "New York", "E3", "2026-01-10", "", "", "170000"],
        ["E2", "Technology", "L2", "New York", "E3", "2025-06-01", "2026-03-15", "Voluntary", "170000"],
        ["E3", "Technology", "L4", "New York", "", "2020-01-01", "", "", "300000"],
        ["E4", "Operations", "L1", "London", "E999", "2026-02-01", "", "", "130000"],
        ["E5", "tech ", "L1", "New York", "E3", "2026-05-05", "", "", "130000"],
        ["E5", "tech ", "L1", "New York", "E3", "2026-05-05", "", "", "130000"],      # exact duplicate
        ["E6", "Finance", "L1", "New York", "", "2026-06-01", "2026-05-01", "Voluntary", "130000"],  # exit before hire
        ["E7", "", "L1", "New York", "", "2026-03-01", "", "", "130000"],              # no department
        ["E8", "Finance", "L2", "New York", "", "2026-07-01", "", "", "1700000"],      # salary typo
    ]
    pay = [
        ["E1", "2026-09", "14166.67", ""], ["E1", "2026-10", "14166.67", ""],
        ["E2", "2026-03", "14166.67", ""], ["E2", "2026-04", "14166.67", ""],           # paid after leaving
        ["E3", "2026-10", "30000", ""],                                                # HRIS says 300000/yr, payroll 360000/yr
        ["E7", "2026-10", "5000", ""],
    ]
    reqs = [
        ["R1", "Technology", "L2", "2025-12-01", "2026-01-10", "Filled", "E1"],
        ["R2", "Finance", "L1", "2026-10-01", "", "Open", ""],
        ["R3", "Operations", "L1", "2026-02-10", "2026-02-01", "Filled", "E4"],         # filled before opened
        ["R4", "Technology", "L1", "2026-04-01", "2026-05-05", "Filled", "E5"],
    ]
    _write(tmp_path / "hris_employees.csv", ["employee_id", "department", "level", "location", "manager_id",
                                              "hire_date", "term_date", "term_type", "base_salary"], hris)
    _write(tmp_path / "payroll_monthly.csv", ["employee_id", "pay_month", "base_pay", "bonus_paid"], pay)
    _write(tmp_path / "requisitions.csv", ["req_id", "department", "level", "open_date", "filled_date", "status",
                                           "hired_employee_id"], reqs)
    return etl.run_pipeline(data_dir=str(tmp_path))
