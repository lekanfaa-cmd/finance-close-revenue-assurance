-- 10_gl_enriched.sql
-- GL rows joined to the billing sub-ledger (source of truth) with an occurrence counter
-- per document so interface retries (duplicates) can be isolated.
DROP VIEW IF EXISTS gl_enriched;
CREATE VIEW gl_enriched AS
SELECT
    g.*,
    b.invoice_date,
    substr(b.invoice_date, 1, 7)                                   AS invoice_period,
    b.amount_usd                                                   AS correct_usd,
    b.account_code                                                 AS billing_account,
    ROW_NUMBER() OVER (PARTITION BY g.doc_no ORDER BY g.entry_id)  AS occurrence
FROM gl_revenue_ledger g
LEFT JOIN billing_documents b ON b.doc_no = g.doc_no;
