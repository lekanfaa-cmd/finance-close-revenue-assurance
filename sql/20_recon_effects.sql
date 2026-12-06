-- 20_recon_effects.sql
-- One row per (exception, period) showing how much that exception moves the GL away from
-- the approved control total in that period:   effect = ledger impact - control impact.
-- Every exception type is detected from the data alone (no use of the seeded-error manifest).
DROP VIEW IF EXISTS recon_effects;
CREATE VIEW recon_effects AS

-- 1. Interface retry: 2nd+ posting of the same billing document
SELECT entry_id, doc_no, 'DUPLICATE' AS exception_type, fiscal_period AS period,
       ROUND(amount_usd, 2) AS effect_usd
FROM gl_enriched
WHERE occurrence > 1 AND correct_usd IS NOT NULL

UNION ALL
-- 2. Manual journals with no billing support
SELECT entry_id, doc_no, 'UNSUPPORTED_JE', fiscal_period, ROUND(amount_usd, 2)
FROM gl_enriched
WHERE correct_usd IS NULL

UNION ALL
-- 3. Value errors on the primary posting: sign flipped, or wrong FX rate applied
SELECT entry_id, doc_no,
       CASE WHEN (amount_usd < 0) <> (correct_usd < 0) THEN 'SIGN_ERROR' ELSE 'FX_ERROR' END,
       fiscal_period, ROUND(amount_usd - correct_usd, 2)
FROM gl_enriched
WHERE occurrence = 1 AND correct_usd IS NOT NULL
  AND ABS(amount_usd - correct_usd) >= 0.01

UNION ALL
-- 4a. Cut-off: posted in a different period than the invoice period (adds to posting period)
SELECT entry_id, doc_no, 'CUTOFF_IN', fiscal_period, ROUND(correct_usd, 2)
FROM gl_enriched
WHERE occurrence = 1 AND correct_usd IS NOT NULL AND fiscal_period <> invoice_period

UNION ALL
-- 4b. Cut-off: the matching reduction in the period the revenue belongs to
SELECT entry_id, doc_no, 'CUTOFF_OUT', invoice_period, ROUND(-correct_usd, 2)
FROM gl_enriched
WHERE occurrence = 1 AND correct_usd IS NOT NULL AND fiscal_period <> invoice_period

UNION ALL
-- 5. Billed in FY2025 but never reached the GL
SELECT NULL, b.doc_no, 'MISSING_POSTING', substr(b.invoice_date, 1, 7), ROUND(-b.amount_usd, 2)
FROM billing_documents b
WHERE b.invoice_date BETWEEN '2025-01-01' AND '2025-12-31'
  AND NOT EXISTS (SELECT 1 FROM gl_revenue_ledger g WHERE g.doc_no = b.doc_no);

-- Non-monetary data-quality exceptions (no effect on totals)
DROP VIEW IF EXISTS dq_exceptions;
CREATE VIEW dq_exceptions AS
SELECT g.entry_id, g.doc_no, 'UNMAPPED_ACCOUNT' AS exception_type, g.fiscal_period AS period,
       0.0 AS effect_usd, 'Account ' || g.account_code || ' is not in the chart of accounts' AS detail
FROM gl_revenue_ledger g
WHERE g.account_code NOT IN (SELECT account_code FROM dim_account);
