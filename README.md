# PeoplePulse

**A dashboard that turns a company's messy people records into clear answers: who is joining, who is leaving, how
long hiring takes, and whether pay is on track.**

Link - https://peoplepulse-pied.vercel.app

> Every person, salary and job opening in this project is **sample** data. It does not describe any real company or
> employee. The one real input is a public industry statistic from the U.S. government (see "Real vs sample").

---

## The problem, in plain words

A company keeps records about its people: who works there, who has left, who is being hired, and what everyone is
paid. Those records live in **different systems** (HR, payroll, recruiting). The systems disagree with each other,
they contain mistakes, and the most sensitive part, pay, must only be seen by the right people.

Leaders still need simple answers:

- Are we growing? Are people leaving faster than we can hire?
- Which teams are losing people, and is that normal for our industry?
- How long does it take to fill a job?
- Is pay where it should be?
- Can we trust these numbers?

A **people analytics** team answers those questions. PeoplePulse is a small, working version of that job.

---

## What it shows

### How many people work here, and how fast do people come and go?

![Headcount, hires and exits](docs/chart_workforce.png)

The line is the number of people employed at the end of each month. The bars underneath show people joining (up) and
leaving (down) in each month. Together they explain why the line moves.

### Which teams are losing people?

![Attrition by department](docs/chart_attrition.png)

Some people **chose to leave** and some were **let go**, and they mean very different things. A team where many
people choose to leave is worth a conversation. The dashboard also compares the firm's rate with the real rate for
U.S. finance and insurance companies, so you can tell "high for us" from "high for everyone".

### Can we trust the data?

![Problems found in the raw data](docs/chart_quality.png)

Real data is messy. This sample has a known list of mistakes planted in it: people listed twice, someone leaving
before they were hired, a salary typed ten times too high, pay still being sent after someone left. The project
checks for each one, and the dashboard lists what it found. Nothing is quietly hidden. Each problem is **fixed**,
**set aside** until the source is corrected, or **flagged** for whoever owns that system.

---

## Try it: five things to do in the dashboard

1. **Read the six findings at the top.** They are written in plain English and update from the data.
2. **Pick a department** in the "Look at" box and watch the numbers and charts change.
3. **Hover over any chart** to see the exact value for each month.
4. **Switch the "View as" role** at the top right (Executive, HR business partner, HR admin), then open the *Pay*
   tab. Different roles see different things. Group pay by "department and level" and the very small groups show
   as hidden.
5. **Open "Data health"** to see every problem found and what was done about it.

---

## Who sees what

Pay is the most sensitive data a people team holds, so what you can see depends on your role.

- **Executive:** trends for the firm and its departments. Pay is shown only as a ratio to the pay band, never as
  salaries.
- **HR business partner:** all the group statistics, including average salaries. No individuals.
- **HR admin:** everything, including individual records, so they can fix mistakes at the source.

For everyone except the admin, any group with **fewer than five people is hidden**. The average pay of a group of
one is simply that one person's pay.

A **comp ratio** is a person's pay divided by the middle of the pay band for their level. 1.00 means paid exactly at
the middle, and 1.10 means 10% above it.

> In this demo you pick the role on the page. In a real company the role would come from the person's login and
> could never be chosen by them.

---

## How it works

```mermaid
flowchart LR
    A["Three exports<br/>HR, payroll, recruiting"] --> B["Clean<br/>fix spellings, remove duplicates,<br/>set aside bad records"]
    B --> C["Check<br/>10 data checks"]
    C --> D["Protect<br/>apply who-sees-what rules"]
    D --> E["Dashboard<br/>and monthly report"]
    F["Public industry data<br/>U.S. Bureau of Labor Statistics"] --> E
```

1. **Collect.** Three exports arrive, exactly as the source systems produce them.
2. **Clean.** SQL removes duplicates, standardises spellings, converts dates and numbers, and sets aside records that
   make no sense.
3. **Check.** Ten checks look for problems and count them.
4. **Protect.** Before anything is shown, it passes through the viewer's role.
5. **Show.** A dashboard and a monthly report read the cleaned numbers. The same API behind the dashboard can be
   queried directly from the "Ask the data" tab.

---

## Real vs sample

| What | Real or sample |
|---|---|
| People, salaries, job openings, payroll | **Sample.** Generated with a fixed seed, so every run is identical |
| Mistakes in the raw data | **Sample.** Planted on purpose so the checks have something to find |
| Industry quits rate (U.S. Finance and Insurance) | **Real** public data from the Bureau of Labor Statistics when a free FRED key is added. Without a key, a flat line labelled SAMPLE is shown |

---

## Why this matters for a hedge fund

A firm that pays people well and competes for scarce talent needs to know quickly if people are leaving, if hiring is
slow, and if pay data is right, because a wrong pay report is a serious problem. The tool also shows how to share
sensitive data safely, which matters as much as the analysis. And the monthly report writes a month-by-month pay cost
file that a finance team's model can read, so workforce data connects to the firm's budget.

---

## Words used in this project

- **Headcount:** how many people work at the firm at a given time.
- **Attrition:** the share of people who left over the past 12 months.
- **Quits rate:** the share of people who chose to leave in a month.
- **Comp ratio:** pay divided by the middle of the pay band for the person's level.
- **Time to fill:** days from opening a job to hiring someone.
- **Pipeline:** the steps that take raw exports and turn them into trusted numbers.

---

## Under the hood

Python, SQL (SQLite), GraphQL, and a single-page dashboard with hand-drawn charts. It runs on Vercel. Automatic checks
confirm that the numbers add up, the data checks find exactly what was planted, and the who-sees-what rules hold.

```
lib/data/      Sample exports and the list of planted mistakes
lib/sql/       The cleaning and warehouse steps
lib/           Checks, calculations, access rules and the API
public/        The dashboard
scripts/       Sample-data generator and the monthly report
docs/          Pictures used in this page
```

## Limits and next steps

Everything about the firm is sample data. The data is a monthly snapshot, not a live feed. A real version would need
real logins and a record of who looked at what. Next steps: scheduled refreshes, a pay-fairness analysis that follows
the same privacy rules, and plain-English questions typed into a box.
