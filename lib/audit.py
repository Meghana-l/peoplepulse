"""Data-quality audit: checks the raw extracts and says what the pipeline did about each problem.

Each check returns how many records it found, how many it looked at, a severity, and what
the pipeline does with them. Example IDs are included so an admin can fix the source system.
"""
from __future__ import annotations

from typing import List

from .etl import Warehouse

# (id, title, severity, entity, treatment, SQL returning one id per affected record, SQL for records checked)
CHECKS = [
    ("duplicate_rows", "Employee exported more than once", "medium", "employee",
     "Kept the first copy, dropped the repeats.",
     "SELECT TRIM(employee_id) AS id FROM raw_hris GROUP BY TRIM(employee_id) HAVING COUNT(*) > 1",
     "SELECT COUNT(*) FROM raw_hris",
     "SELECT COALESCE(SUM(c - 1), 0) FROM (SELECT COUNT(*) AS c FROM raw_hris GROUP BY TRIM(employee_id) HAVING COUNT(*) > 1)"),
    ("department_label_variants", "Department spelled differently from the standard", "low", "employee",
     "Mapped to the standard department name.",
     "SELECT employee_id AS id FROM stg_employee WHERE department IS NOT NULL AND department_raw <> department",
     "SELECT COUNT(*) FROM stg_employee", None),
    ("missing_department", "Department missing or not recognised", "high", "employee",
     "Quarantined: left out of headcount until fixed at the source.",
     "SELECT employee_id AS id FROM stg_employee WHERE department IS NULL",
     "SELECT COUNT(*) FROM stg_employee", None),
    ("missing_hire_date", "Hire date missing", "high", "employee",
     "Quarantined: tenure and headcount cannot be calculated.",
     "SELECT employee_id AS id FROM stg_employee WHERE hire_date IS NULL",
     "SELECT COUNT(*) FROM stg_employee", None),
    ("term_before_hire", "Exit date earlier than hire date", "high", "employee",
     "Quarantined: the dates contradict each other.",
     "SELECT employee_id AS id FROM stg_employee WHERE hire_date IS NOT NULL AND term_date IS NOT NULL AND term_date < hire_date",
     "SELECT COUNT(*) FROM stg_employee", None),
    ("orphan_manager", "Manager ID does not exist", "medium", "employee",
     "Kept in headcount, flagged for the reporting-line owner.",
     "SELECT employee_id AS id FROM dim_employee WHERE manager_id IS NOT NULL "
     "AND manager_id NOT IN (SELECT employee_id FROM stg_employee)",
     "SELECT COUNT(*) FROM dim_employee", None),
    ("salary_outlier", "Salary far outside the pay band", "high", "employee",
     "Kept in headcount, salary excluded from pay statistics.",
     "SELECT employee_id AS id FROM dim_employee WHERE salary IS NOT NULL AND salary_clean IS NULL",
     "SELECT COUNT(*) FROM dim_employee", None),
    ("salary_mismatch", "HRIS salary differs from payroll run-rate", "medium", "employee",
     "Flagged for review. Cost reports use payroll, pay bands use HRIS.",
     "SELECT e.employee_id AS id FROM dim_employee e "
     "JOIN stg_payroll p ON p.employee_id = e.employee_id "
     "AND p.pay_month = strftime('%Y-%m', (SELECT as_of FROM etl_meta)) "
     "WHERE e.term_date IS NULL AND e.salary_clean IS NOT NULL "
     "AND ABS(e.salary / (p.base_pay * 12.0) - 1.0) > (SELECT mismatch_tolerance FROM etl_meta)",
     "SELECT COUNT(*) FROM dim_employee WHERE term_date IS NULL", None),
    ("payroll_after_exit", "Payroll paid after the person left", "high", "payroll",
     "Excluded from cost reports and flagged for payroll to recover.",
     "SELECT DISTINCT p.employee_id AS id FROM stg_payroll p JOIN dim_employee e ON e.employee_id = p.employee_id "
     "WHERE e.term_date IS NOT NULL AND p.pay_month > strftime('%Y-%m', e.term_date)",
     "SELECT COUNT(*) FROM stg_payroll",
     "SELECT COUNT(*) FROM stg_payroll p JOIN dim_employee e ON e.employee_id = p.employee_id "
     "WHERE e.term_date IS NOT NULL AND p.pay_month > strftime('%Y-%m', e.term_date)"),
    ("requisition_filled_before_open", "Requisition filled before it was opened", "medium", "requisition",
     "Quarantined: time-to-fill cannot be trusted.",
     "SELECT req_id AS id FROM stg_requisition WHERE status = 'Filled' AND filled_date < open_date",
     "SELECT COUNT(*) FROM stg_requisition", None),
]

_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def run_audit(wh: Warehouse, max_examples: int = 5) -> List[dict]:
    out = []
    for cid, title, severity, entity, treatment, ids_sql, checked_sql, rows_sql in CHECKS:
        ids = [r["id"] for r in wh.query(ids_sql)]
        affected = int(wh.scalar(rows_sql)) if rows_sql else len(ids)
        checked = int(wh.scalar(checked_sql))
        out.append({
            "id": cid, "title": title, "severity": severity, "entity": entity,
            "rows_affected": affected, "records_checked": checked,
            "percent": round(100.0 * affected / checked, 2) if checked else 0.0,
            "treatment": treatment,
            "status": "clean" if affected == 0 else "issues found",
            "examples": sorted(ids)[:max_examples],
        })
    out.sort(key=lambda c: (_SEVERITY_ORDER[c["severity"]], -c["rows_affected"]))
    return out


def summary(checks: List[dict]) -> dict:
    return {
        "checks_run": len(checks),
        "checks_with_issues": sum(1 for c in checks if c["rows_affected"]),
        "high_severity_issues": sum(1 for c in checks if c["severity"] == "high" and c["rows_affected"]),
        "records_affected": sum(c["rows_affected"] for c in checks),
    }
