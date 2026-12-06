# Tableau dashboard guide (3 dashboards from `outputs/`)

Connect the CSVs as text files. Use `reconciliation_summary` as the primary table.

## 1. Close Cockpit
* **KPI tiles:** ledger, control, variance, unexplained (from `headline_kpis`).
* **Monthly variance bars:** `fiscal_period` x `variance_usd`, colour by sign; reference line at 0.
* **Status table:** `fiscal_period`, `status`, `variance_pct` with a highlight rule.
* **Bridge:** `variance_bridge`, stacked bars by `exception_type` per month.

## 2. Exception Drilldown
* `exception_register`: filters for `exception_type`, `period`, `in_fy2025_scope`.
* Action filter from the bridge chart to the register.
* Table of `proposed_adjusting_entries` with a running total by period; a calculated field `tie_out = adjusted_ledger_usd - control_usd` should show 0.

## 3. Order-to-Cash Health
* `ar_aging_summary`: bar by bucket, label `pct_of_ar`; provision as a text card.
* `ar_top_customers`: top-10 bar.
* `pipeline_open`: weighted vs unweighted bars; `bookings_vs_billing` as a combo chart.

## Calculated fields
```
Abs Variance      = ABS([variance_usd])
Variance Status   = IF ABS([variance_pct]) <= 0.1 THEN "OK" ELSE "Investigate" END
Cumulative Effect = RUNNING_SUM(SUM([effect_usd]))
```
