-- Step 1: CLEAN. Turn the raw text extracts into typed, de-duplicated staging tables.
-- Nothing is silently dropped: rows that cannot be trusted go to etl_quarantine with a reason.

DROP TABLE IF EXISTS stg_employee;
CREATE TABLE stg_employee AS
WITH ranked AS (
    SELECT r.*, ROW_NUMBER() OVER (PARTITION BY TRIM(employee_id) ORDER BY rowid) AS rn
    FROM raw_hris r
)
SELECT TRIM(r.employee_id)                              AS employee_id,
       m.canonical                                      AS department,
       TRIM(r.department)                               AS department_raw,
       TRIM(r.level)                                    AS level,
       TRIM(r.location)                                 AS location,
       NULLIF(TRIM(r.manager_id), '')                   AS manager_id,
       date(NULLIF(TRIM(r.hire_date), ''))              AS hire_date,
       date(NULLIF(TRIM(r.term_date), ''))              AS term_date,
       NULLIF(TRIM(r.term_type), '')                    AS term_type,
       CAST(NULLIF(TRIM(r.base_salary), '') AS REAL)    AS salary
FROM ranked r
LEFT JOIN ref_department_alias m ON m.alias = LOWER(TRIM(r.department))
WHERE r.rn = 1;

DROP TABLE IF EXISTS etl_quarantine;
CREATE TABLE etl_quarantine AS
SELECT 'employee' AS entity, employee_id AS record_id, 'missing_or_unmapped_department' AS reason FROM stg_employee WHERE department IS NULL
UNION ALL
SELECT 'employee', employee_id, 'missing_hire_date' FROM stg_employee WHERE hire_date IS NULL
UNION ALL
SELECT 'employee', employee_id, 'term_before_hire' FROM stg_employee
 WHERE hire_date IS NOT NULL AND term_date IS NOT NULL AND term_date < hire_date;

DROP TABLE IF EXISTS stg_payroll;
CREATE TABLE stg_payroll AS
SELECT TRIM(employee_id)                               AS employee_id,
       TRIM(pay_month)                                 AS pay_month,
       CAST(base_pay AS REAL)                          AS base_pay,
       COALESCE(CAST(NULLIF(TRIM(bonus_paid), '') AS REAL), 0) AS bonus_paid
FROM raw_payroll;

DROP TABLE IF EXISTS stg_requisition;
CREATE TABLE stg_requisition AS
SELECT TRIM(r.req_id)                            AS req_id,
       m.canonical                               AS department,
       TRIM(r.level)                             AS level,
       date(NULLIF(TRIM(r.open_date), ''))       AS open_date,
       date(NULLIF(TRIM(r.filled_date), ''))     AS filled_date,
       TRIM(r.status)                            AS status,
       NULLIF(TRIM(r.hired_employee_id), '')     AS hired_employee_id
FROM raw_requisition r
LEFT JOIN ref_department_alias m ON m.alias = LOWER(TRIM(r.department));

INSERT INTO etl_quarantine
SELECT 'requisition', req_id, 'requisition_filled_before_open' FROM stg_requisition
 WHERE status = 'Filled' AND filled_date < open_date;
