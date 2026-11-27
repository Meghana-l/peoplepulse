-- Step 2: WAREHOUSE. Build the tables the reports read from.

DROP TABLE IF EXISTS dim_month;
CREATE TABLE dim_month AS
WITH RECURSIVE m(month_start) AS (
    SELECT date((SELECT as_of FROM etl_meta), 'start of month', '-' || ((SELECT window_months FROM etl_meta) - 1) || ' months')
    UNION ALL
    SELECT date(month_start, '+1 month') FROM m
     WHERE month_start < date((SELECT as_of FROM etl_meta), 'start of month')
)
SELECT strftime('%Y-%m', month_start)                      AS month,
       month_start,
       date(month_start, '+1 month', '-1 day')             AS month_end
FROM m;

-- Clean employees only. A salary far outside the pay band is treated as a typo:
-- the person still counts in headcount, but the salary is excluded from pay statistics.
DROP TABLE IF EXISTS dim_employee;
CREATE TABLE dim_employee AS
SELECT e.employee_id, e.department, e.level, e.location, e.manager_id,
       e.hire_date, e.term_date, e.term_type, e.salary,
       CASE WHEN e.salary BETWEEN l.band_mid * (SELECT outlier_low  FROM etl_meta)
                              AND l.band_mid * (SELECT outlier_high FROM etl_meta)
            THEN e.salary END                              AS salary_clean,
       l.band_mid
FROM stg_employee e
JOIN ref_level l ON l.level = e.level
WHERE e.employee_id NOT IN (SELECT record_id FROM etl_quarantine WHERE entity = 'employee');

-- Headcount at each month end.
DROP TABLE IF EXISTS fact_headcount_monthly;
CREATE TABLE fact_headcount_monthly AS
SELECT m.month, e.department, e.level, COUNT(*) AS headcount
FROM dim_month m
JOIN dim_employee e ON e.hire_date <= m.month_end
                   AND (e.term_date IS NULL OR e.term_date > m.month_end)
GROUP BY m.month, e.department, e.level;

-- Hires and exits per month.
DROP TABLE IF EXISTS fact_movement_monthly;
CREATE TABLE fact_movement_monthly AS
SELECT m.month, d.department,
       (SELECT COUNT(*) FROM dim_employee e
         WHERE e.department = d.department AND strftime('%Y-%m', e.hire_date) = m.month)            AS hires,
       (SELECT COUNT(*) FROM dim_employee e
         WHERE e.department = d.department AND e.term_type = 'Voluntary'
           AND strftime('%Y-%m', e.term_date) = m.month)                                            AS exits_voluntary,
       (SELECT COUNT(*) FROM dim_employee e
         WHERE e.department = d.department AND e.term_type = 'Involuntary'
           AND strftime('%Y-%m', e.term_date) = m.month)                                            AS exits_involuntary
FROM dim_month m CROSS JOIN (SELECT DISTINCT canonical AS department FROM ref_department_alias) d;

-- Pay actually paid. Rows paid AFTER a clean employee's exit month are excluded ("pay after exit").
-- Rows for quarantined employees are kept: the money was really paid, department is "Unassigned".
DROP TABLE IF EXISTS fact_comp_monthly;
CREATE TABLE fact_comp_monthly AS
SELECT p.pay_month AS month,
       COALESCE(e.department, 'Unassigned') AS department,
       COALESCE(e.level, 'n/a')             AS level,
       p.employee_id, p.base_pay, p.bonus_paid
FROM stg_payroll p
LEFT JOIN stg_employee e ON e.employee_id = p.employee_id
WHERE e.employee_id IN (SELECT record_id FROM etl_quarantine WHERE entity = 'employee')
   OR e.term_date IS NULL
   OR p.pay_month <= strftime('%Y-%m', e.term_date);

-- Requisitions: days to fill for good filled requisitions, age for open ones.
DROP TABLE IF EXISTS fact_requisition;
CREATE TABLE fact_requisition AS
SELECT req_id, department, level, status, open_date, filled_date,
       CASE WHEN status = 'Filled' AND filled_date >= open_date
            THEN CAST(julianday(filled_date) - julianday(open_date) AS INTEGER) END      AS days_to_fill,
       CASE WHEN status = 'Open'
            THEN CAST(julianday((SELECT as_of FROM etl_meta)) - julianday(open_date) AS INTEGER) END AS age_days
FROM stg_requisition
WHERE req_id NOT IN (SELECT record_id FROM etl_quarantine WHERE entity = 'requisition');

-- Indexes for the joins the reports use most.
CREATE INDEX IF NOT EXISTS ix_comp_emp_month ON fact_comp_monthly (employee_id, month);
CREATE INDEX IF NOT EXISTS ix_comp_month ON fact_comp_monthly (month);
CREATE INDEX IF NOT EXISTS ix_emp_id ON dim_employee (employee_id);
CREATE INDEX IF NOT EXISTS ix_payroll_emp ON stg_payroll (employee_id);
CREATE INDEX IF NOT EXISTS ix_stg_emp ON stg_employee (employee_id);
