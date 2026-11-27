"""Create the SAMPLE raw extracts the pipeline reads.

    python scripts/make_sample_data.py

Writes lib/data/hris_employees.csv, payroll_monthly.csv, requisitions.csv and
planted_defects.json. The output is deterministic (fixed seed and fixed as-of date).

Real exports are messy, so a known number of defects is planted on purpose (duplicates,
bad dates, orphaned managers, mistyped salaries, pay after leaving, ...). The pipeline's audit
has to find exactly these, which is how its checks are tested against ground truth.
"""
from __future__ import annotations

import csv
import json
import math
import os
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from lib import refdata as R  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "lib", "data")

AS_OF = date.fromisoformat(R.AS_OF)

DEPT_WEIGHT = {"Technology": 0.26, "Research": 0.18, "Trading": 0.14, "Operations": 0.17,
               "Finance": 0.09, "Human Capital": 0.07, "Legal & Compliance": 0.09}
DEPT_ANNUAL_QUIT = {"Technology": 0.12, "Research": 0.08, "Trading": 0.10, "Operations": 0.15,
                    "Finance": 0.09, "Human Capital": 0.10, "Legal & Compliance": 0.08}
LEVEL_MIX = {"L1": 0.33, "L2": 0.35, "L3": 0.20, "L4": 0.09, "L5": 0.03}
LEVEL_QUIT_MULT = {"L1": 1.3, "L2": 1.1, "L3": 0.9, "L4": 0.6, "L5": 0.4}
HIRE_LEVEL_MIX = {"L1": 0.42, "L2": 0.38, "L3": 0.15, "L4": 0.05, "L5": 0.0}
BONUS_TARGET = {"L1": 0.20, "L2": 0.30, "L3": 0.45, "L4": 0.70, "L5": 1.00}
DEPT_BONUS_MULT = {"Technology": 1.0, "Research": 1.2, "Trading": 1.3, "Operations": 0.7,
                   "Finance": 0.8, "Human Capital": 0.7, "Legal & Compliance": 0.7}
DEPT_FILL_DAYS = {"Technology": 70, "Research": 85, "Trading": 80, "Operations": 45,
                  "Finance": 55, "Human Capital": 50, "Legal & Compliance": 60}
LOC_WEIGHT = [("New York", 0.62), ("London", 0.25), ("Hong Kong", 0.13)]

BAND = {lvl: (lo, mid, hi) for lvl, _t, lo, mid, hi in R.LEVELS}


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + (d.month - 1) + n, 12)
    return date(y, m + 1, 1)


def month_end(d: date) -> date:
    return add_months(d, 1) - timedelta(days=1)


def pick(rng, weights):
    items, ws = zip(*weights.items()) if isinstance(weights, dict) else zip(*weights)
    return rng.choices(items, weights=ws, k=1)[0]


def main():
    rng = random.Random(2026)
    window_start = add_months(date(AS_OF.year, AS_OF.month, 1), -(R.WINDOW_MONTHS - 1))
    emps, counter = [], [0]

    def new_emp(hire, level_mix):
        counter[0] += 1
        dept = pick(rng, DEPT_WEIGHT)
        return {"id": f"E{counter[0]:05d}", "dept": dept, "level": pick(rng, level_mix),
                "loc": pick(rng, LOC_WEIGHT), "hire": hire, "term": None, "term_type": None, "manager": None}

    # people already employed when the window opens
    n0 = 520
    for _ in range(n0):
        tenure_days = int(rng.triangular(30, 365 * 8, 365 * 2))
        emps.append(new_emp(window_start - timedelta(days=tenure_days), LEVEL_MIX))

    growth_total = 120
    for i in range(R.WINDOW_MONTHS):
        ms = add_months(window_start, i)
        me = month_end(ms)
        for e in emps:
            if e["term"] is not None:
                continue
            annual = DEPT_ANNUAL_QUIT[e["dept"]] * LEVEL_QUIT_MULT[e["level"]]
            p_vol = 1 - (1 - annual) ** (1 / 12)
            p_inv = 1 - (1 - 0.02) ** (1 / 12)
            r = rng.random()
            if r < p_vol or r < p_vol + p_inv:
                earliest = max(ms, e["hire"] + timedelta(days=1))
                if earliest > me:
                    continue
                e["term"] = earliest + timedelta(days=rng.randint(0, (me - earliest).days))
                e["term_type"] = "Voluntary" if r < p_vol else "Involuntary"
        active_now = sum(1 for e in emps if e["term"] is None)
        target = n0 + round(growth_total * (i + 1) / R.WINDOW_MONTHS)
        for _ in range(max(0, target - active_now)):
            emps.append(new_emp(ms + timedelta(days=rng.randint(0, (me - ms).days)), HIRE_LEVEL_MIX))

    # managers: people still employed at the as-of date, one level or more above the report
    active_end = [e for e in emps if e["term"] is None]
    for e in emps:
        lvl = int(e["level"][1])
        if lvl == 5:
            continue
        pool = [m for m in active_end if m["dept"] == e["dept"] and int(m["level"][1]) > lvl and m["id"] != e["id"]]
        near = [m for m in pool if int(m["level"][1]) <= lvl + 2] or pool
        if near:
            e["manager"] = rng.choice(near)["id"]

    # pay
    for e in emps:
        lo, mid, hi = BAND[e["level"]]
        e["salary"] = int(round(min(hi, max(lo, mid * rng.uniform(0.88, 1.12))) / 500.0)) * 500
        e["perf"] = rng.uniform(0.7, 1.3)

    def salary_at(e, month_start):
        end_year = e["term"].year if e["term"] else AS_OF.year
        raises_after = max(0, end_year - month_start.year)
        return e["salary"] / (1.03 ** raises_after)

    pay_rows = []
    for i in range(R.WINDOW_MONTHS):
        ms = add_months(window_start, i)
        me = month_end(ms)
        for e in emps:
            if e["hire"] <= me and (e["term"] is None or e["term"] >= ms):
                base = round(salary_at(e, ms) / 12.0, 2)
                bonus = ""
                if ms.month == 3 and e["hire"] <= date(ms.year - 1, 12, 31) and (e["term"] is None or e["term"] >= date(ms.year, 3, 15)):
                    pct = BONUS_TARGET[e["level"]] * DEPT_BONUS_MULT[e["dept"]] * e["perf"]
                    bonus = round(salary_at(e, ms) * pct, 2)
                pay_rows.append([e["id"], ms.strftime("%Y-%m"), base, bonus])

    # requisitions: every hire inside the window has a filled requisition
    reqs, n = [], 0
    for e in emps:
        if e["hire"] < window_start:
            continue
        n += 1
        days = max(14, int(rng.gauss(DEPT_FILL_DAYS[e["dept"]], DEPT_FILL_DAYS[e["dept"]] * 0.25)))
        reqs.append([f"R{n:04d}", e["dept"], e["level"], (e["hire"] - timedelta(days=days)).isoformat(),
                     e["hire"].isoformat(), "Filled", e["id"]])
    for _ in range(14):   # still open
        n += 1
        d = rng.choice(list(DEPT_WEIGHT))
        reqs.append([f"R{n:04d}", d, pick(rng, HIRE_LEVEL_MIX), (AS_OF - timedelta(days=rng.randint(5, 130))).isoformat(),
                     "", "Open", ""])
    for _ in range(12):   # cancelled
        n += 1
        d = rng.choice(list(DEPT_WEIGHT))
        reqs.append([f"R{n:04d}", d, pick(rng, HIRE_LEVEL_MIX), (AS_OF - timedelta(days=rng.randint(60, 600))).isoformat(),
                     "", "Cancelled", ""])

    # ---------------------------------------------------------------- HRIS rows + planted defects
    rows = {e["id"]: [e["id"], e["dept"], e["level"], e["loc"], e["manager"] or "", e["hire"].isoformat(),
                      e["term"].isoformat() if e["term"] else "", e["term_type"] or "", e["salary"]] for e in emps}
    active_ids = [e["id"] for e in emps if e["term"] is None]
    term_ids = [e["id"] for e in emps if e["term"] is not None and e["term"] <= AS_OF - timedelta(days=120)]
    rng.shuffle(active_ids)
    rng.shuffle(term_ids)
    manifest = {}

    def take(pool, k):
        out = [pool.pop() for _ in range(k)]
        return out

    ids = take(active_ids, 8)               # exact duplicate rows
    manifest["duplicate_rows"] = {"ids": ids, "count": len(ids)}
    dup_rows = [list(rows[i]) for i in ids]

    ids = take(active_ids, 3)               # department missing
    for i in ids:
        rows[i][1] = ""
    manifest["missing_department"] = {"ids": ids, "count": len(ids)}

    ids = take(active_ids, 2)               # hire date missing
    for i in ids:
        rows[i][5] = ""
    manifest["missing_hire_date"] = {"ids": ids, "count": len(ids)}

    ids = take(term_ids, 4)                 # termination before hire
    for i in ids:
        rows[i][6] = (date.fromisoformat(rows[i][5]) - timedelta(days=30)).isoformat()
    manifest["term_before_hire"] = {"ids": ids, "count": len(ids)}

    ids = take(active_ids, 6)               # manager that does not exist
    for k, i in enumerate(ids):
        rows[i][4] = f"E9{k:04d}"
    manifest["orphan_manager"] = {"ids": ids, "count": len(ids)}

    ids = take(active_ids, 5)               # salary typo (x10)
    for i in ids:
        rows[i][8] = int(rows[i][8]) * 10
    manifest["salary_outlier"] = {"ids": ids, "count": len(ids)}

    ids = take(active_ids, 10)              # HRIS salary no longer matches what payroll pays
    for i in ids:
        rows[i][8] = int(round(int(rows[i][8]) * 1.12 / 500.0)) * 500
    manifest["salary_mismatch"] = {"ids": ids, "count": len(ids)}

    ids = take(active_ids, 40)              # messy department labels (fixable)
    fixed = []
    for i in ids:
        canonical = rows[i][1]
        label = rng.choice(R.MESSY_LABELS[canonical])
        rows[i][1] = label
        fixed.append(i)
    manifest["department_label_variants"] = {"ids": fixed, "count": len(fixed)}

    ghost_ids = take(term_ids, 4)           # payroll continues after the person left
    ghost = 0
    for i in ghost_ids:
        e = next(x for x in emps if x["id"] == i)
        ms = add_months(date(e["term"].year, e["term"].month, 1), 1)
        for k in range(3):
            m = add_months(ms, k)
            if m <= date(AS_OF.year, AS_OF.month, 1):
                pay_rows.append([i, m.strftime("%Y-%m"), round(e["salary"] / 12.0, 2), ""])
                ghost += 1
    manifest["payroll_after_exit"] = {"ids": ghost_ids, "count": ghost}

    filled = [r for r in reqs if r[5] == "Filled"]
    rng.shuffle(filled)
    bad_req = []
    for r in filled[:3]:                    # requisition "filled" before it was opened
        r[4] = (date.fromisoformat(r[3]) - timedelta(days=10)).isoformat()
        bad_req.append(r[0])
    manifest["requisition_filled_before_open"] = {"ids": bad_req, "count": len(bad_req)}

    out_rows = list(rows.values()) + dup_rows
    rng.shuffle(out_rows)

    os.makedirs(DATA, exist_ok=True)

    def write(name, header, data):
        with open(os.path.join(DATA, name), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(data)

    write("hris_employees.csv", ["employee_id", "department", "level", "location", "manager_id", "hire_date",
                                 "term_date", "term_type", "base_salary"], out_rows)
    write("payroll_monthly.csv", ["employee_id", "pay_month", "base_pay", "bonus_paid"], pay_rows)
    write("requisitions.csv", ["req_id", "department", "level", "open_date", "filled_date", "status",
                               "hired_employee_id"], reqs)
    with open(os.path.join(DATA, "planted_defects.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"employees {len(emps)} (rows {len(out_rows)}), payroll rows {len(pay_rows)}, requisitions {len(reqs)}")
    print({k: v["count"] for k, v in manifest.items()})


if __name__ == "__main__":
    main()
