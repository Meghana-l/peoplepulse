"""Workforce and compensation metrics, read from the warehouse tables.

Definitions (stated on the dashboard too):
  headcount            people employed on the last day of the month
  attrition (12m)      exits in the last 12 months / average month-end headcount over those months
  quits rate (month)   voluntary exits in the month / month-end headcount (same basis as the public JOLTS rate)
  time to fill         days from requisition opened to filled
  comp ratio           salary / pay-band midpoint for the level (1.00 = at midpoint)
"""
from __future__ import annotations

import statistics
from typing import Dict, List, Optional

from .etl import Warehouse
from . import refdata as R


def _latest_bonus_month(wh: Warehouse) -> str:
    """Bonuses are paid in March: use the most recent March on or before the as-of date."""
    as_of = wh.scalar("SELECT as_of FROM etl_meta")
    year = int(as_of[:4]) if int(as_of[5:7]) >= 3 else int(as_of[:4]) - 1
    return f"{year}-03"


def _dept_clause(department: Optional[str], col: str = "department"):
    return (f" AND {col} = ?", (department,)) if department else ("", ())


def monthly_workforce(wh: Warehouse, department: Optional[str] = None) -> List[dict]:
    clause, params = _dept_clause(department)
    hc = {r["month"]: r["hc"] for r in wh.query(
        f"SELECT month, SUM(headcount) AS hc FROM fact_headcount_monthly WHERE 1=1{clause} GROUP BY month", params)}
    mv = {r["month"]: r for r in wh.query(
        f"SELECT month, SUM(hires) AS h, SUM(exits_voluntary) AS v, SUM(exits_involuntary) AS i "
        f"FROM fact_movement_monthly WHERE 1=1{clause} GROUP BY month", params)}
    months = [r["month"] for r in wh.query("SELECT month FROM dim_month ORDER BY month")]
    out = []
    for m in months:
        h = hc.get(m, 0)
        mm = mv.get(m, {"h": 0, "v": 0, "i": 0})
        out.append({"month": m, "headcount": h, "hires": mm["h"] or 0,
                    "exits_voluntary": mm["v"] or 0, "exits_involuntary": mm["i"] or 0,
                    "quits_rate": round(100.0 * (mm["v"] or 0) / h, 2) if h else None})
    return out


def _ttm_rate(rows: List[dict], i: int, key: str) -> Optional[float]:
    if i < 11:
        return None
    window = rows[i - 11: i + 1]
    avg_hc = sum(r["headcount"] for r in window) / 12.0
    exits = sum(r[key] for r in window)
    return round(100.0 * exits / avg_hc, 2) if avg_hc else None


def attrition_trend(wh: Warehouse, department: Optional[str] = None) -> List[dict]:
    rows = monthly_workforce(wh, department)
    out = []
    for i, r in enumerate(rows):
        v = _ttm_rate(rows, i, "exits_voluntary")
        inv = _ttm_rate(rows, i, "exits_involuntary")
        out.append({"month": r["month"], "headcount": r["headcount"], "voluntary": v, "involuntary": inv,
                    "total": round(v + inv, 2) if v is not None and inv is not None else None})
    return out


def attrition_by_department(wh: Warehouse) -> List[dict]:
    out = []
    for d in R.DEPARTMENTS:
        rows = monthly_workforce(wh, d)
        last = rows[-1]
        window = rows[-12:]
        out.append({
            "department": d, "headcount": last["headcount"],
            "exits_voluntary": sum(r["exits_voluntary"] for r in window),
            "exits_involuntary": sum(r["exits_involuntary"] for r in window),
            "voluntary_rate": _ttm_rate(rows, len(rows) - 1, "exits_voluntary"),
            "involuntary_rate": _ttm_rate(rows, len(rows) - 1, "exits_involuntary"),
        })
    return out


def hiring_by_department(wh: Warehouse) -> List[dict]:
    out = []
    for d in R.DEPARTMENTS:
        days = [r["days_to_fill"] for r in wh.query(
            "SELECT days_to_fill FROM fact_requisition WHERE department = ? AND days_to_fill IS NOT NULL", (d,))]
        opens = [r["age_days"] for r in wh.query(
            "SELECT age_days FROM fact_requisition WHERE department = ? AND status = 'Open'", (d,))]
        out.append({
            "department": d, "filled": len(days),
            "median_days_to_fill": round(statistics.median(days), 1) if days else None,
            "average_days_to_fill": round(statistics.mean(days), 1) if days else None,
            "open_requisitions": len(opens),
            "average_open_age_days": round(statistics.mean(opens), 1) if opens else None,
        })
    return out


_GROUP_SQL = {
    "LEVEL": ("e.level", None),
    "DEPARTMENT": ("e.department", None),
    "LOCATION": ("e.location", None),
    "DEPARTMENT_LEVEL": ("e.department", "e.level"),
}


def compensation(wh: Warehouse, group_by: str = "LEVEL") -> List[dict]:
    """Pay statistics for people employed at the as-of date (outlier salaries excluded)."""
    a, b = _GROUP_SQL[group_by]
    cols = f"{a} AS g1" + (f", {b} AS g2" if b else ", NULL AS g2")
    rows = wh.query(
        f"SELECT {cols}, e.salary_clean AS salary, e.band_mid AS mid, b.bonus AS bonus "
        f"FROM dim_employee e "
        f"LEFT JOIN (SELECT employee_id, SUM(bonus_paid) AS bonus FROM fact_comp_monthly "
        f"          WHERE month = ? GROUP BY employee_id) b ON b.employee_id = e.employee_id "
        f"WHERE e.term_date IS NULL AND e.salary_clean IS NOT NULL", (_latest_bonus_month(wh),))
    groups: Dict[tuple, List[dict]] = {}
    for r in rows:
        groups.setdefault((r["g1"], r["g2"]), []).append(r)
    out = []
    for (g1, g2), members in sorted(groups.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
        sal = [m["salary"] for m in members]
        ratios = [m["salary"] / m["mid"] for m in members]
        bon = [m["bonus"] / m["salary"] for m in members if m["bonus"]]
        out.append({
            "group": g1 if g2 is None else f"{g1} / {g2}", "n": len(members),
            "average_salary": round(statistics.mean(sal)), "median_salary": round(statistics.median(sal)),
            "average_comp_ratio": round(statistics.mean(ratios), 3),
            "average_bonus_percent": round(100 * statistics.mean(bon), 1) if bon else None,
        })
    return out


def comp_cost_monthly(wh: Warehouse, department: Optional[str] = None) -> List[dict]:
    clause, params = _dept_clause(department)
    return [
        {"month": r["month"], "people_paid": r["n"], "base_pay": round(r["base"], 2),
         "bonus": round(r["bonus"], 2), "total": round(r["base"] + r["bonus"], 2)}
        for r in wh.query(
            f"SELECT month, COUNT(DISTINCT employee_id) AS n, SUM(base_pay) AS base, SUM(bonus_paid) AS bonus "
            f"FROM fact_comp_monthly WHERE 1=1{clause} GROUP BY month ORDER BY month", params)
    ]


def employees(wh: Warehouse, limit: int = 20, department: Optional[str] = None) -> List[dict]:
    limit = max(1, min(int(limit), 100))
    clause, params = _dept_clause(department, "e.department")
    return wh.query(
        f"SELECT e.employee_id AS employee_id, e.department AS department, e.level AS level, e.location AS location, "
        f"       e.manager_id AS manager_id, e.hire_date AS hire_date, "
        f"       ROUND((julianday((SELECT as_of FROM etl_meta)) - julianday(e.hire_date)) / 365.25, 1) AS tenure_years, "
        f"       e.salary_clean AS salary, ROUND(e.salary_clean / e.band_mid, 3) AS comp_ratio "
        f"FROM dim_employee e WHERE e.term_date IS NULL{clause} ORDER BY e.employee_id LIMIT ?",
        params + (limit,))


def overview(wh: Warehouse) -> dict:
    wf = monthly_workforce(wh)
    tr = attrition_trend(wh)
    cost = comp_cost_monthly(wh)
    last, first = wf[-1], wf[0]
    ttm_cost = sum(c["total"] for c in cost[-12:])
    return {
        "as_of": wh.scalar("SELECT as_of FROM etl_meta"),
        "headcount": last["headcount"],
        "headcount_change_12m": last["headcount"] - wf[-13]["headcount"],
        "hires_12m": sum(r["hires"] for r in wf[-12:]),
        "exits_12m": sum(r["exits_voluntary"] + r["exits_involuntary"] for r in wf[-12:]),
        "attrition_12m": tr[-1]["total"], "voluntary_attrition_12m": tr[-1]["voluntary"],
        "comp_cost_12m": round(ttm_cost, 2),
        "window_start_headcount": first["headcount"],
    }
