# Data dictionary (all synthetic)

**dim_customer**: customer_id, customer_name, segment (Enterprise / Mid-Market / SMB), country, billing_currency, payment_terms_days
**dim_account**: account_code, account_name, account_class, is_active (4000 Product, 4100 Services, 4200 Subscription, 4900 Returns, 1100 AR)
**fx_rates**: fx_month (YYYY-MM), currency, usd_per_unit
**deals**: deal_id, customer_id, owner, product_line, contract_value_usd, status (Won / Lost / Open), stage, created_date, closed_date, expected_close_date, loss_reason
**billing_documents**: doc_no, doc_type (INV / CN), orig_doc_no (for CN), deal_id, customer_id, account_code, invoice_date, due_date, currency, amount_local, fx_rate, amount_usd (signed)
**ar_payments**: payment_id, doc_no, customer_id, payment_date, amount_usd
**gl_revenue_ledger**: entry_id, doc_no, doc_type (INV / CN / ADJ), posting_date, created_date, fiscal_period, customer_id, account_code, currency, amount_local, fx_rate, amount_usd, entry_source (ERP_INTERFACE / MANUAL_JE), posted_by, memo
**finance_control_totals**: fiscal_period, approved_net_revenue_usd, approved_by, approved_date
**injection_manifest.json**: the "answer key" of seeded errors, used only by tests

## Output files (`outputs/`)
reconciliation_summary, variance_bridge, exception_register, proposed_adjusting_entries, adjusted_ledger_tie_out, ar_aging_summary, ar_top_customers, ar_open_items, deal_kpis_by_segment, pipeline_open, bookings_vs_billing, journal_entry_flags, journal_entry_test_summary, headline_kpis (CSV) and four PNG charts.
