"""The SQL pipeline and the metrics, checked against answers worked out by hand on a tiny dataset."""
from lib import audit, metrics


def test_duplicates_removed_and_bad_rows_quarantined(tiny):
    assert tiny.scalar("SELECT COUNT(*) FROM stg_employee") == 8          # 9 raw rows, one exact duplicate
    q = {(r["record_id"], r["reason"]) for r in tiny.query("SELECT record_id, reason FROM etl_quarantine")}
    assert ("E6", "term_before_hire") in q
    assert ("E7", "missing_or_unmapped_department") in q
    assert ("R3", "requisition_filled_before_open") in q
    assert tiny.scalar("SELECT COUNT(*) FROM dim_employee") == 6           # E1 E2 E3 E4 E5 E8


def test_messy_department_label_is_standardised(tiny):
    assert tiny.scalar("SELECT department FROM dim_employee WHERE employee_id = 'E5'") == "Technology"


def test_headcount_matches_hand_count(tiny):
    wf = {r["month"]: r for r in metrics.monthly_workforce(tiny)}
    assert wf["2026-02"]["headcount"] == 4      # E1 E2 E3 E4
    assert wf["2026-03"]["headcount"] == 3      # E2 left on 15 March
    assert wf["2026-10"]["headcount"] == 5      # E1 E3 E4 E5 E8


def test_hires_exits_and_quits_rate(tiny):
    wf = {r["month"]: r for r in metrics.monthly_workforce(tiny)}
    assert wf["2026-01"]["hires"] == 1
    assert wf["2026-03"]["exits_voluntary"] == 1
    assert wf["2026-03"]["quits_rate"] == 33.33                  # 1 exit / 3 people
    tech = {r["month"]: r for r in metrics.monthly_workforce(tiny, "Technology")}
    assert tech["2026-03"]["quits_rate"] == 50.0                 # 1 exit / 2 people
    assert sum(r["hires"] for r in metrics.monthly_workforce(tiny)) == 5


def test_salary_outlier_counts_in_headcount_but_not_in_pay_stats(tiny):
    assert tiny.scalar("SELECT salary_clean FROM dim_employee WHERE employee_id = 'E8'") is None
    assert tiny.scalar("SELECT COUNT(*) FROM dim_employee WHERE employee_id = 'E8'") == 1
    groups = {r["group"]: r for r in metrics.compensation(tiny, "LEVEL")}
    assert groups["L2"]["n"] == 1                                # only E1 is active with a usable L2 salary


def test_pay_after_exit_is_excluded_from_cost_but_quarantined_pay_is_kept(tiny):
    rows = tiny.query("SELECT employee_id, month, department FROM fact_comp_monthly ORDER BY employee_id, month")
    assert ("E2", "2026-04") not in {(r["employee_id"], r["month"]) for r in rows}
    assert ("E2", "2026-03") in {(r["employee_id"], r["month"]) for r in rows}
    assert [r["department"] for r in rows if r["employee_id"] == "E7"] == ["Unassigned"]
    assert tiny.scalar("SELECT COUNT(*) FROM fact_comp_monthly") == 5


def test_time_to_fill(tiny):
    tech = next(r for r in metrics.hiring_by_department(tiny) if r["department"] == "Technology")
    assert tech["filled"] == 2 and tech["median_days_to_fill"] == 37.0      # 40 and 34 days
    fin = next(r for r in metrics.hiring_by_department(tiny) if r["department"] == "Finance")
    assert fin["open_requisitions"] == 1 and fin["average_open_age_days"] == 30
    ops = next(r for r in metrics.hiring_by_department(tiny) if r["department"] == "Operations")
    assert ops["filled"] == 0                                    # the impossible requisition is excluded


def test_audit_finds_each_planted_problem_in_the_tiny_set(tiny):
    found = {c["id"]: c["rows_affected"] for c in audit.run_audit(tiny)}
    assert found["duplicate_rows"] == 1
    assert found["missing_department"] == 1
    assert found["term_before_hire"] == 1
    assert found["orphan_manager"] == 1
    assert found["salary_outlier"] == 1
    assert found["salary_mismatch"] == 1          # E3: HRIS 300k vs payroll run-rate 360k
    assert found["payroll_after_exit"] == 1
    assert found["requisition_filled_before_open"] == 1
    assert found["department_label_variants"] == 1


def test_comp_ratio_is_salary_over_band_midpoint(tiny):
    l4 = next(r for r in metrics.compensation(tiny, "LEVEL") if r["group"] == "L4")
    assert l4["average_comp_ratio"] == 1.0                       # 300000 / 300000
