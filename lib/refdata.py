"""Reference data shared by the sample-data generator and the pipeline.

Everything about the sample firm (departments, pay bands, bonus targets) is SAMPLE data.
"""
from __future__ import annotations

# The extract is "as of" a fixed date so every run and every test gives the same answers.
AS_OF = "2026-10-31"
WINDOW_MONTHS = 36

DEPARTMENTS = ["Technology", "Research", "Trading", "Operations", "Finance", "Human Capital", "Legal & Compliance"]

# level, title, band minimum, band midpoint, band maximum (annual base salary, USD)
LEVELS = [
    ("L1", "Analyst", 100_000, 130_000, 160_000),
    ("L2", "Associate", 135_000, 170_000, 210_000),
    ("L3", "Senior Associate", 175_000, 220_000, 270_000),
    ("L4", "Vice President", 240_000, 300_000, 370_000),
    ("L5", "Director", 330_000, 420_000, 520_000),
]

# Different spellings found in raw exports, mapped to the canonical department.
# Keys are lower-case and trimmed, which is how the pipeline looks them up.
DEPT_ALIASES = {
    "technology": "Technology", "tech": "Technology",
    "research": "Research",
    "trading": "Trading", "trading desk": "Trading",
    "operations": "Operations", "ops": "Operations",
    "finance": "Finance", "fin": "Finance",
    "human capital": "Human Capital", "hc": "Human Capital",
    "legal & compliance": "Legal & Compliance", "legal and compliance": "Legal & Compliance",
}

# Any spelling that is not the exact canonical text (used by the generator to create messy labels).
MESSY_LABELS = {
    "Technology": ["technology", "TECHNOLOGY", "Tech"],
    "Research": ["research", "RESEARCH"],
    "Trading": ["trading", "Trading Desk", "TRADING"],
    "Operations": ["operations", "OPS", "Ops"],
    "Finance": ["finance", "FINANCE", "Fin"],
    "Human Capital": ["human capital", "HC", "Human Capital "],
    "Legal & Compliance": ["legal & compliance", "Legal and Compliance"],
}

LOCATIONS = ["New York", "London", "Hong Kong"]

# Pay-quality thresholds used by the pipeline and the audit.
OUTLIER_LOW = 0.40     # salary below 40% of the level midpoint is treated as an error
OUTLIER_HIGH = 2.50    # salary above 250% of the level midpoint is treated as an error
MISMATCH_TOLERANCE = 0.05   # HRIS salary vs payroll run-rate may differ by up to 5%
