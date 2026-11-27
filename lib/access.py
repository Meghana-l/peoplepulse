"""Who can see what.

Pay data is the most sensitive data a people team holds, so every answer goes through a policy:

  * a role decides which fields and levels of detail are allowed at all, and
  * small-group suppression hides any number built from fewer than `min_group` people, because
    a "group average" of one person is that person's salary.

In this demo the role is picked in the dashboard and sent as a header. In a real deployment the
role would come from the company's single sign-on groups, never from the browser.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional


class AccessDenied(Exception):
    pass


@dataclass(frozen=True)
class Policy:
    key: str
    label: str
    description: str
    min_group: int               # groups smaller than this are suppressed (1 = no suppression)
    salary_stats: bool           # average / median salary
    comp_groupings: tuple        # which comp groupings are allowed
    employee_rows: bool          # row-level employee list
    audit_examples: bool         # example record IDs in the data-quality report


POLICIES: Dict[str, Policy] = {
    "executive": Policy(
        "executive", "Executive",
        "Company and department trends. Pay is shown only as comp ratio by level. No salaries, no individuals.",
        5, False, ("LEVEL",), False, False),
    "hrbp": Policy(
        "hrbp", "HR business partner",
        "All aggregated workforce and pay statistics. Groups under 5 people are hidden. No individuals.",
        5, True, ("LEVEL", "DEPARTMENT", "LOCATION", "DEPARTMENT_LEVEL"), False, False),
    "hr_admin": Policy(
        "hr_admin", "HR admin",
        "Everything, including the employee list and example record IDs, for fixing source data.",
        1, True, ("LEVEL", "DEPARTMENT", "LOCATION", "DEPARTMENT_LEVEL"), True, True),
}

DEFAULT_ROLE = "executive"     # least access when nothing valid is sent


def policy_for(role: Optional[str]) -> Policy:
    return POLICIES.get((role or "").strip().lower(), POLICIES[DEFAULT_ROLE])


def require(allowed: bool, what: str, policy: Policy):
    if not allowed:
        raise AccessDenied(f"The {policy.label} role is not permitted to view {what}.")


def suppress(rows: List[dict], count_key: str, hide_keys: List[str], policy: Policy) -> List[dict]:
    """Blank the hidden fields of any row whose group has fewer than min_group people."""
    out = []
    for r in rows:
        r = dict(r)
        r["suppressed"] = False
        if policy.min_group > 1 and r.get(count_key, 0) < policy.min_group:
            for k in hide_keys:
                r[k] = None
            r["suppressed"] = True
        out.append(r)
    return out


def describe(policy: Policy) -> dict:
    return {"role": policy.key, "label": policy.label, "description": policy.description,
            "min_group": policy.min_group, "salary_stats": policy.salary_stats,
            "employee_rows": policy.employee_rows, "audit_examples": policy.audit_examples,
            "comp_groupings": list(policy.comp_groupings)}
