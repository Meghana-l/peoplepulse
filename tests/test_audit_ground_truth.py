"""The sample extracts have a known number of planted defects. The audit must find exactly those."""
import json
import os

import pytest

from lib import audit

MANIFEST = json.load(open(os.path.join(os.path.dirname(__file__), "..", "lib", "data", "planted_defects.json")))


@pytest.mark.parametrize("check_id", sorted(MANIFEST))
def test_audit_count_equals_planted_count(wh, check_id):
    found = {c["id"]: c for c in audit.run_audit(wh)}
    assert found[check_id]["rows_affected"] == MANIFEST[check_id]["count"]


@pytest.mark.parametrize("check_id", ["duplicate_rows", "orphan_manager", "salary_outlier", "salary_mismatch",
                                      "missing_hire_date", "missing_department", "term_before_hire"])
def test_audit_finds_the_exact_planted_ids(wh, check_id):
    c = next(c for c in audit.run_audit(wh, max_examples=100) if c["id"] == check_id)
    assert set(c["examples"]) == set(MANIFEST[check_id]["ids"])


def test_pipeline_removes_what_it_says_it_removes(wh):
    assert wh.scalar("SELECT COUNT(*) FROM raw_hris") - wh.scalar("SELECT COUNT(*) FROM stg_employee") == 8
    assert wh.scalar("SELECT COUNT(*) FROM raw_payroll") - wh.scalar("SELECT COUNT(*) FROM fact_comp_monthly") == 12
    assert wh.scalar("SELECT COUNT(*) FROM stg_employee") - wh.scalar("SELECT COUNT(*) FROM dim_employee") == 9


def test_headcount_never_counts_quarantined_people(wh):
    last = wh.scalar("SELECT SUM(headcount) FROM fact_headcount_monthly WHERE month = '2026-10'")
    active = wh.scalar("SELECT COUNT(*) FROM dim_employee WHERE term_date IS NULL")
    assert last == active


def test_attrition_rates_are_plausible_for_the_sample(wh):
    from lib import metrics
    ov = metrics.overview(wh)
    assert 5 < ov["attrition_12m"] < 25
    assert ov["voluntary_attrition_12m"] <= ov["attrition_12m"]
