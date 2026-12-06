# Methodology

## 1. Scope and sources
| Source | Role |
|---|---|
| `billing_documents` | Sub-ledger and source of truth (invoices `INV`, credit notes `CN`) |
| `gl_revenue_ledger` | What the ERP actually posted (Jan-2025 to Jan-2026 postings) |
| `finance_control_totals` | Controller-approved net revenue by fiscal month (invoice-date basis) |
| `deals`, `ar_payments`, `fx_rates`, `dim_*` | Deal room, cash application, translation rates, masters |

Reporting currency USD. Foreign invoices are translated at the invoice-month average rate. Credit notes use the original invoice's rate.

## 2. Reconciliation logic
For each fiscal period *p* in FY2025:

```
variance(p) = ledger(p) - control(p)
            = sum of effects(p), over exception types
```
| Type | Detection rule (data only) | Effect in period |
|---|---|---|
| DUPLICATE | 2nd+ GL row for a billing doc | +posted amount (posting period) |
| UNSUPPORTED_JE | GL row with no billing document | +posted amount |
| SIGN_ERROR | primary row, sign differs from billing | posted - correct |
| FX_ERROR | primary row, same sign, amounts differ >= $0.01 | posted - correct |
| CUTOFF_IN | primary row, GL period <> invoice period | +correct amount (posting period) |
| CUTOFF_OUT | same row | -correct amount (invoice period) |
| MISSING_POSTING | FY2025 billing doc with no GL row | -correct amount (invoice period) |
| UNMAPPED_ACCOUNT | GL account not in chart of accounts | 0 (data quality) |

Cut-off rows that fall outside FY2025 (e.g. a December invoice posted in January 2026) appear in the register and adjusting entries flagged "Outside FY2025 - controller approval".

## 3. Tolerance and status
Period status is **Within 0.1% tolerance** or **Investigate** based on absolute variance / control total, before adjustments. Independent of tolerance, the bridge must leave zero unexplained variance.

## 4. Proposed adjusting entries
`correction = -effect`. Positive corrections debit AR (1100) and credit revenue; negative corrections debit revenue and credit AR. Entries are proposals: unsupported JEs are reversed pending support, not deleted.

## 5. Control matrix
| Risk | Control observed failing | Recommended control |
|---|---|---|
| Duplicate interface posting | None / retry without idempotency | Unique constraint on document number + daily duplicate report |
| Cut-off | Posting date set manually near month end | Period-lock + invoice-date vs posting-period check before close |
| Sign error | No interface validation | CN must post as negative; reject on failure |
| FX | Wrong-month rate | Rate table locked by period; variance check vs table |
| Missing posting | Interface failure not alerted | Sub-ledger-to-GL completeness check, daily |
| Manual top-side JEs | No support, created after period end | Mandatory support + second approver; quarterly JE testing |
| Unmapped accounts | No master-data validation | Chart-of-accounts validation on posting |

## 6. Other analytics
* **AR aging / ECL:** as-of 31-Dec-2025, invoice net of credit notes less payments; provision matrix 1% / 3% / 10% / 25% / 50% (illustrative). DSO = open AR / last-90-day net revenue x 90.
* **Deal room:** win rate = won / (won + lost); weighted pipeline = value x stage probability (10 / 25 / 50 / 75%); bookings by quarter vs FY2025 billed.
* **Journal tests:** weekend posting, round-thousand amounts, created > 2 days after period end, missing description, no source document.

## 7. Assumptions
Control totals use the invoice date. Billing sub-ledger is complete and correct. One document, one GL line. Materiality thresholds for seeding errors are above $1,500.
