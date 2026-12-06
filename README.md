# Revenue Close & Assurance: GL-to-Control-Total Reconciliation

A month-end close project for a fictional multi-currency company (**Harlow Trading Group**, FY2025).
It reconciles the general-ledger revenue extract to Finance's approved monthly control totals, explains
every dollar of variance, proposes correcting journals, and adds AR, deal-room and journal-entry analytics.


**Stack:** SQL (SQLite dialect, window functions, views), Python (pandas, matplotlib), Tableau-ready outputs, unittest, GitHub Actions.

---

## The business problem

Finance approved FY2025 net revenue of **$12.39M** from the billing sub-ledger. The ERP general ledger shows
**$12.66M**, a gross difference of **$269K**. Month by month the differences swing as far as +$321K and -$185K
and mostly cancel out, so the annual total hides the problem. The questions are:

1. Which postings explain each month's variance, and is anything left unexplained?
2. What journals fix it, and does the ledger then tie to the penny?
3. What does this tell us about interface and close controls?
4. Is the rest of the order-to-cash picture (AR, pipeline, manual journals) healthy?

## Results (seed 2025)

| Metric | Value |
|---|---|
| GL revenue as posted | $12,659,956 |
| Approved control revenue | $12,390,921 |
| Gross variance | $269,035 |
| Sum of absolute monthly variances | $943,448 |
| **Unexplained variance after bridge** | **$0.00** |
| **Residual after proposed adjusting entries** | **$0.00** (all 12 months) |
| Exceptions detected | 82 (21 cut-off pairs, 11 duplicates, 9 FX, 6 sign, 6 unsupported JEs, 4 missing, 4 unmapped accounts) |
| Detection recall / precision vs seeded errors | 100% / 100% (see `tests/`) |
| Open AR at 31-Dec-2025 | $3.27M; DSO 98 days; matrix ECL provision $461K |

![Monthly variance](outputs/charts/01_monthly_variance.png)
![Variance bridge](outputs/charts/02_variance_bridge.png)

### What drove the variance

| Exception type | Items | Net effect in FY2025 | Why it matters |
|---|---|---|---|
| Cut-off (timing) | 21 | nets to ~$0 across periods but moves single months by up to $300K | Period misstatement; year-end items cross into FY2026 |
| Duplicate postings | 11 | overstated revenue | Interface retry without a unique-document constraint |
| Unsupported manual journals | 6 | $151.5K, no billing support | Top-side entries, round amounts, created after period end |
| Sign errors on credit notes | 6 | overstated revenue (each error is 2x the credit) | Missing interface validation |
| Wrong FX rate | 9 | small net, but a rate-lock control gap | Prior-month rate applied |
| Missing postings | 4 | understated revenue | Billed, never reached the GL |
| Unmapped account (4999) | 4 | $0 (data quality) | Chart-of-accounts validation gap |

Full detail: [`outputs/exception_register.csv`](outputs/exception_register.csv),
[`outputs/proposed_adjusting_entries.csv`](outputs/proposed_adjusting_entries.csv).

## How it works

```
data/*.csv  ->  SQLite (in memory)  ->  sql/*.sql views  ->  outputs/*.csv + charts
 (synthetic)       src/run_reconciliation.py
```

| Step | File | What it does |
|---|---|---|
| 1 | `src/generate_data.py` | Builds CRM deals, billing sub-ledger, FX, payments, GL extract and control totals; seeds documented errors |
| 2 | `sql/10_gl_enriched.sql` | Joins GL to billing; numbers repeat postings per document |
| 3 | `sql/20_recon_effects.sql` | Detects every exception type from the data alone and prices its effect per period |
| 4 | `sql/30_recon_summary.sql` | Monthly reconciliation, tolerance status, variance bridge |
| 5 | `sql/40_ar_aging.sql` | Open items, aging buckets, ECL provision matrix, customer concentration |
| 6 | `sql/50_deal_kpis.sql` | Win rate, sales cycle, weighted pipeline, bookings vs billed revenue |
| 7 | `sql/60_journal_tests.sql` | Manual-journal risk tests (weekend, round amount, late creation, no source) |
| 8 | `src/run_reconciliation.py` | Runs everything, builds adjusting entries, proves the ledger ties to control |

**Core idea:** each exception is expressed as an *effect* on a period (`ledger impact - control impact`).
Timing items produce two offsetting rows (`CUTOFF_IN` in the posting period, `CUTOFF_OUT` in the invoice period),
so the monthly bridge sums to the variance exactly. Correcting entries are the negation of those effects.

## Run it

```bash
pip install -r requirements.txt
python src/generate_data.py --out data
python src/run_reconciliation.py --data data --out outputs
python -m unittest discover -s tests -v
```

## Quality controls

* Deterministic generator (hash-tested).
* Billing sub-ledger ties to approved control totals in every period.
* Bridge leaves **zero** unexplained variance; adjusted ledger ties to control to the cent.
* Detective SQL never reads the seeded-error manifest; tests compare detections to it (100% recall and precision).

## Docs

* [`docs/methodology.md`](docs/methodology.md): reconciliation logic, tolerance, control matrix, assumptions
* [`docs/data_dictionary.md`](docs/data_dictionary.md): every table and field
* [`docs/tableau_dashboard_guide.md`](docs/tableau_dashboard_guide.md): build a 3-dashboard Tableau story from `outputs/`



## Author

Francis Olamilekan Ajayi (GitHub: lekanfaa-cmd). MIT licence.
