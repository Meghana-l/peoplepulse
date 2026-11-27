"""The GraphQL API. One endpoint, one schema; every resolver goes through the access policy."""
from __future__ import annotations

import os
import re
from typing import Any, Dict, Optional

from graphql import build_schema, graphql_sync

from . import access, audit, benchmark, metrics
from . import refdata as R
from .etl import Warehouse, get_warehouse

MAX_QUERY_CHARS = 6000

SDL = """
enum CompGroup { LEVEL DEPARTMENT LOCATION DEPARTMENT_LEVEL }

type Viewer {
  role: String!
  label: String!
  description: String!
  minGroup: Int!
  salaryStats: Boolean!
  employeeRows: Boolean!
  auditExamples: Boolean!
  compGroupings: [String!]!
}

type Overview {
  asOf: String!
  headcount: Int!
  headcountChange12m: Int!
  hires12m: Int!
  exits12m: Int!
  attrition12m: Float
  voluntaryAttrition12m: Float
  compCost12m: Float!
  windowStartHeadcount: Int!
}

type MonthlyWorkforce {
  month: String!
  headcount: Int!
  hires: Int!
  exitsVoluntary: Int!
  exitsInvoluntary: Int!
  quitsRate: Float
}

type AttritionPoint {
  month: String!
  headcount: Int!
  voluntary: Float
  involuntary: Float
  total: Float
}

type DepartmentAttrition {
  department: String!
  headcount: Int!
  exitsVoluntary: Int
  exitsInvoluntary: Int
  voluntaryRate: Float
  involuntaryRate: Float
  suppressed: Boolean!
}

type DepartmentHiring {
  department: String!
  filled: Int!
  medianDaysToFill: Float
  averageDaysToFill: Float
  openRequisitions: Int!
  averageOpenAgeDays: Float
}

type CompRow {
  group: String!
  n: Int!
  averageSalary: Int
  medianSalary: Int
  averageCompRatio: Float
  averageBonusPercent: Float
  suppressed: Boolean!
}

type CompCostMonth {
  month: String!
  peoplePaid: Int!
  basePay: Float!
  bonus: Float!
  total: Float!
}

type QualityCheck {
  id: String!
  title: String!
  severity: String!
  entity: String!
  rowsAffected: Int!
  recordsChecked: Int!
  percent: Float!
  treatment: String!
  status: String!
  examples: [String!]!
}

type QualitySummary {
  checksRun: Int!
  checksWithIssues: Int!
  highSeverityIssues: Int!
  recordsAffected: Int!
}

type DataQuality {
  summary: QualitySummary!
  checks: [QualityCheck!]!
}

type BenchmarkPoint {
  month: String!
  firmQuitsRate: Float
  industryQuitsRate: Float
}

type Benchmark {
  source: String!
  note: String!
  series: String!
  firmAverage12m: Float
  industryAverage12m: Float
  monthsCompared: Int!
  rows: [BenchmarkPoint!]!
}

type EmployeeRow {
  employeeId: String!
  department: String!
  level: String!
  location: String!
  managerId: String
  hireDate: String!
  tenureYears: Float
  salary: Int
  compRatio: Float
}

type Query {
  me: Viewer!
  overview: Overview!
  workforce(department: String): [MonthlyWorkforce!]!
  attritionTrend(department: String): [AttritionPoint!]!
  attritionByDepartment: [DepartmentAttrition!]!
  hiring: [DepartmentHiring!]!
  compensation(groupBy: CompGroup = LEVEL): [CompRow!]
  compCost(department: String): [CompCostMonth!]!
  dataQuality: DataQuality!
  benchmark: Benchmark!
  employees(limit: Int = 20, department: String): [EmployeeRow!]
}
"""

SCHEMA = build_schema(SDL)


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(p.capitalize() for p in rest)


def camelize(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {_camel(k): camelize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [camelize(v) for v in obj]
    return obj


def _dept(name: Optional[str]) -> Optional[str]:
    if name is None:
        return None
    if name not in R.DEPARTMENTS:
        raise ValueError(f"Unknown department. Choose one of: {', '.join(R.DEPARTMENTS)}.")
    return name


class Resolvers:
    """Root resolvers. Each receives (info, **args) and reads the role from the request context."""

    @staticmethod
    def _ctx(info):
        return info.context["policy"], info.context["wh"], info.context["env"]

    def me(self, info):
        policy, _, _ = self._ctx(info)
        return camelize(access.describe(policy))

    def overview(self, info):
        _, wh, _ = self._ctx(info)
        return camelize(metrics.overview(wh))

    def workforce(self, info, department=None):
        _, wh, _ = self._ctx(info)
        return camelize(metrics.monthly_workforce(wh, _dept(department)))

    def attritionTrend(self, info, department=None):
        _, wh, _ = self._ctx(info)
        return camelize(metrics.attrition_trend(wh, _dept(department)))

    def attritionByDepartment(self, info):
        policy, wh, _ = self._ctx(info)
        rows = metrics.attrition_by_department(wh)
        rows = access.suppress(rows, "headcount", ["voluntary_rate", "involuntary_rate",
                                                    "exits_voluntary", "exits_involuntary"], policy)
        return camelize(rows)

    def hiring(self, info):
        _, wh, _ = self._ctx(info)
        return camelize(metrics.hiring_by_department(wh))

    def compensation(self, info, groupBy="LEVEL"):
        policy, wh, _ = self._ctx(info)
        access.require(groupBy in policy.comp_groupings, f"pay grouped by {groupBy.lower().replace('_', ' ')}", policy)
        rows = metrics.compensation(wh, groupBy)
        rows = access.suppress(rows, "n", ["average_salary", "median_salary", "average_comp_ratio",
                                           "average_bonus_percent"], policy)
        if not policy.salary_stats:
            for r in rows:
                r["average_salary"] = None
                r["median_salary"] = None
        return camelize(rows)

    def compCost(self, info, department=None):
        _, wh, _ = self._ctx(info)
        return camelize(metrics.comp_cost_monthly(wh, _dept(department)))

    def dataQuality(self, info):
        policy, wh, _ = self._ctx(info)
        checks = audit.run_audit(wh)
        if not policy.audit_examples:
            for c in checks:
                c["examples"] = []
        return camelize({"summary": audit.summary(checks), "checks": checks})

    def benchmark(self, info):
        _, wh, env = self._ctx(info)
        return camelize(benchmark.compare(metrics.monthly_workforce(wh), benchmark.get_benchmark(env)))

    def employees(self, info, limit=20, department=None):
        policy, wh, _ = self._ctx(info)
        access.require(policy.employee_rows, "individual employee records", policy)
        return camelize(metrics.employees(wh, limit, _dept(department)))


_ROOT = Resolvers()


def _clean_error(err) -> dict:
    orig = getattr(err, "original_error", None)
    if orig is None or isinstance(orig, (access.AccessDenied, ValueError)):
        return {"message": err.message}          # syntax, validation, permission or bad-argument messages
    return {"message": "Internal error."}       # never leak details of unexpected failures


def execute(query: str, variables: Optional[dict] = None, role: Optional[str] = None,
            env=None, wh: Optional[Warehouse] = None) -> dict:
    if not isinstance(query, str) or not query.strip():
        return {"errors": [{"message": "Send a GraphQL query in the 'query' field."}]}
    if len(query) > MAX_QUERY_CHARS:
        return {"errors": [{"message": f"Query too long (limit {MAX_QUERY_CHARS} characters)."}]}
    ctx = {"policy": access.policy_for(role), "wh": wh or get_warehouse(), "env": os.environ if env is None else env}
    result = graphql_sync(SCHEMA, query, root_value=_ROOT, context_value=ctx,
                          variable_values=variables if isinstance(variables, dict) else None)
    out: Dict[str, Any] = {"data": result.data}
    if result.errors:
        out["errors"] = [_clean_error(e) for e in result.errors]
    return out
