"""Access rules and the GraphQL layer."""
from lib import access, graph


def run(query, role, wh, **kw):
    return graph.execute(query, role=role, wh=wh, env={}, **kw)


def test_unknown_or_missing_role_gets_least_access(wh):
    assert access.policy_for(None).key == "executive"
    assert access.policy_for("root").key == "executive"
    r = run("{ me { role } }", "admin; drop table", wh)
    assert r["data"]["me"]["role"] == "executive"


def test_executive_cannot_see_individuals_or_salaries(wh):
    r = run("{ employees { employeeId } }", "executive", wh)
    assert r["data"]["employees"] is None and "not permitted" in r["errors"][0]["message"]
    pay = run("{ compensation { group averageSalary medianSalary averageCompRatio } }", "executive", wh)
    rows = pay["data"]["compensation"]
    assert all(x["averageSalary"] is None and x["medianSalary"] is None for x in rows)
    assert all(x["averageCompRatio"] is not None for x in rows)       # comp ratio is allowed


def test_executive_cannot_slice_pay_by_department(wh):
    r = run("{ compensation(groupBy: DEPARTMENT) { group } }", "executive", wh)
    assert r["data"]["compensation"] is None and r.get("errors")


def test_one_denied_field_does_not_blank_the_rest(wh):
    r = run("{ overview { headcount } employees { employeeId } }", "executive", wh)
    assert r["data"]["overview"]["headcount"] > 0 and r["data"]["employees"] is None


def test_small_groups_are_hidden_for_hrbp_but_not_for_admin(wh):
    q = "{ compensation(groupBy: DEPARTMENT_LEVEL) { group n averageSalary suppressed } }"
    hrbp = run(q, "hrbp", wh)["data"]["compensation"]
    small = [x for x in hrbp if x["n"] < 5]
    assert small and all(x["suppressed"] and x["averageSalary"] is None for x in small)
    big = [x for x in hrbp if x["n"] >= 5]
    assert big and all(not x["suppressed"] and x["averageSalary"] for x in big)
    admin = run(q, "hr_admin", wh)["data"]["compensation"]
    assert all(not x["suppressed"] and x["averageSalary"] for x in admin)


def test_a_group_of_one_never_reveals_a_salary_to_hrbp(wh):
    hrbp = run("{ compensation(groupBy: DEPARTMENT_LEVEL) { n averageSalary medianSalary averageCompRatio averageBonusPercent } }",
               "hrbp", wh)["data"]["compensation"]
    for x in (r for r in hrbp if r["n"] < 5):
        assert x["averageSalary"] is None and x["medianSalary"] is None
        assert x["averageCompRatio"] is None and x["averageBonusPercent"] is None


def test_only_admin_gets_employee_rows_and_example_ids(wh):
    assert run("{ employees { employeeId } }", "hrbp", wh)["data"]["employees"] is None
    rows = run("{ employees(limit: 3) { employeeId salary department } }", "hr_admin", wh)["data"]["employees"]
    assert len(rows) == 3 and rows[0]["salary"] > 0
    ex = lambda role: run("{ dataQuality { checks { examples } } }", role, wh)["data"]["dataQuality"]["checks"]
    assert all(c["examples"] == [] for c in ex("hrbp"))
    assert any(c["examples"] for c in ex("hr_admin"))


def test_employee_limit_is_clamped(wh):
    rows = run("{ employees(limit: 100000) { employeeId } }", "hr_admin", wh)["data"]["employees"]
    assert len(rows) == 100


def test_employee_records_carry_no_names(wh):
    fields = set(graph.SCHEMA.type_map["EmployeeRow"].fields)
    assert not ({"name", "firstName", "lastName", "email"} & fields)


def test_bad_inputs_give_clean_errors(wh):
    assert "Unknown department" in run('{ workforce(department: "Hacking") { month } }', "hrbp", wh)["errors"][0]["message"]
    assert run("{ nope }", "hrbp", wh)["errors"]
    assert run("", "hrbp", wh)["errors"]
    assert "too long" in run("{ " + "overview { headcount } " * 400 + "}", "hrbp", wh)["errors"][0]["message"]


def test_unexpected_failures_do_not_leak_details(wh, monkeypatch):
    def boom(self, info):
        raise RuntimeError("secret /etc/passwd detail")
    monkeypatch.setattr(graph.Resolvers, "hiring", boom)
    r = run("{ hiring { department } }", "hrbp", wh)
    assert r["errors"][0]["message"] == "Internal error."
    assert "secret" not in str(r)


def test_sql_injection_in_department_argument_is_rejected(wh):
    r = run('{ workforce(department: "x\' OR 1=1 --") { month } }', "hr_admin", wh)
    assert r["data"] is None and "Unknown department" in r["errors"][0]["message"]


def test_every_role_gets_the_same_company_headcount(wh):
    q = "{ overview { headcount } }"
    vals = {run(q, r, wh)["data"]["overview"]["headcount"] for r in access.POLICIES}
    assert len(vals) == 1


def test_dashboard_queries_stay_fast(wh):
    import time
    t = time.time()
    for g in ("LEVEL", "DEPARTMENT", "LOCATION", "DEPARTMENT_LEVEL"):
        run("{ compensation(groupBy: %s) { group n } }" % g, "hr_admin", wh)
    assert time.time() - t < 1.0      # was 0.6 s per call before the pay query was rewritten
