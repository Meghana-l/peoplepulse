"""Monthly workforce and compensation report, generated without anyone touching a spreadsheet.

    python scripts/monthly_report.py            # uses FRED_API_KEY if set, else a SAMPLE benchmark
    python scripts/monthly_report.py --sample   # force the SAMPLE benchmark

Writes reports/people_report_<month>.md and reports/comp_cost_monthly.csv (monthly pay cost,
which a finance model can read). The report is aggregate-only: no individual records.
"""
import csv
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from lib import access, audit, benchmark, metrics   # noqa: E402
from lib.etl import run_pipeline                    # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def build(env, wh=None):
    wh = wh or run_pipeline()
    policy = access.POLICIES["hrbp"]
    ov = metrics.overview(wh)
    attr = access.suppress(metrics.attrition_by_department(wh), "headcount",
                           ["voluntary_rate", "involuntary_rate", "exits_voluntary", "exits_involuntary"], policy)
    hiring = metrics.hiring_by_department(wh)
    checks = audit.run_audit(wh)
    bench = benchmark.compare(metrics.monthly_workforce(wh), benchmark.get_benchmark(env))
    month = ov["as_of"][:7]
    sign = lambda n: f"{n:+d}"
    L = [f"# Workforce and compensation report, {month} (sample firm)", "",
         f"Source: sample HR, payroll and requisition extracts as of {ov['as_of']}.", "",
         "## Headline", "",
         f"- Headcount: **{ov['headcount']}** ({sign(ov['headcount_change_12m'])} in 12 months)",
         f"- Hires / exits, last 12 months: **{ov['hires_12m']} / {ov['exits_12m']}**",
         f"- Attrition, last 12 months: **{ov['attrition_12m']}%** (voluntary {ov['voluntary_attrition_12m']}%)",
         f"- Pay cost, last 12 months: **${ov['comp_cost_12m']:,.0f}** (base and bonus)",
         f"- Quits rate, last {bench['months_compared']} months: firm **{bench['firm_average_12m']}%** a month vs "
         f"industry **{bench['industry_average_12m']}%** ({bench['source'].upper()}: {bench['note']})", "",
         "## Attrition by department (last 12 months)", "",
         "| Department | People | Voluntary | Involuntary |", "|---|---:|---:|---:|"]
    for r in attr:
        L.append(f"| {r['department']} | {r['headcount']} | " +
                 ("hidden | hidden |" if r["suppressed"] else f"{r['voluntary_rate']}% | {r['involuntary_rate']}% |"))
    L += ["", "## Hiring", "", "| Department | Filled | Median days to fill | Open roles |", "|---|---:|---:|---:|"]
    for r in hiring:
        L.append(f"| {r['department']} | {r['filled']} | {r['median_days_to_fill']} | {r['open_requisitions']} |")
    L += ["", "## Data-quality exceptions", "", "| Check | Severity | Found | What was done |", "|---|---|---:|---|"]
    for c in checks:
        L.append(f"| {c['title']} | {c['severity']} | {c['rows_affected']} | {c['treatment']} |")
    return month, "\n".join(L) + "\n", metrics.comp_cost_monthly(wh)


def main():
    env = {} if "--sample" in sys.argv else os.environ
    month, text, cost = build(env)
    out = os.path.join(ROOT, "reports")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, f"people_report_{month}.md"), "w", encoding="utf-8") as f:
        f.write(text)
    with open(os.path.join(out, "comp_cost_monthly.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["month", "people_paid", "base_pay", "bonus", "total"])
        w.writeheader()
        w.writerows(cost)
    print(f"Wrote reports/people_report_{month}.md and reports/comp_cost_monthly.csv")


if __name__ == "__main__":
    main()
