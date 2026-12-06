-- 40_ar_aging.sql   (as-of date 2025-12-31)
DROP VIEW IF EXISTS ar_open_items;
CREATE VIEW ar_open_items AS
SELECT i.doc_no, i.customer_id, i.invoice_date, i.due_date, i.amount_usd AS invoice_usd,
       ROUND(COALESCE(cn.cn_usd, 0), 2)  AS credit_notes_usd,
       ROUND(COALESCE(p.paid_usd, 0), 2) AS paid_usd,
       ROUND(i.amount_usd + COALESCE(cn.cn_usd, 0) - COALESCE(p.paid_usd, 0), 2) AS open_usd,
       CAST(julianday('2025-12-31') - julianday(i.due_date) AS INTEGER) AS days_past_due
FROM billing_documents i
LEFT JOIN (SELECT orig_doc_no, SUM(amount_usd) AS cn_usd
           FROM billing_documents WHERE doc_type = 'CN' AND invoice_date <= '2025-12-31'
           GROUP BY orig_doc_no) cn ON cn.orig_doc_no = i.doc_no
LEFT JOIN (SELECT doc_no, SUM(amount_usd) AS paid_usd
           FROM ar_payments WHERE payment_date <= '2025-12-31' GROUP BY doc_no) p ON p.doc_no = i.doc_no
WHERE i.doc_type = 'INV' AND i.invoice_date <= '2025-12-31'
  AND ROUND(i.amount_usd + COALESCE(cn.cn_usd, 0) - COALESCE(p.paid_usd, 0), 2) > 0.005;

DROP VIEW IF EXISTS ar_aging_summary;
CREATE VIEW ar_aging_summary AS
WITH b AS (
  SELECT *, CASE WHEN days_past_due <= 0  THEN '1 Current'
                 WHEN days_past_due <= 30 THEN '2 1-30 days'
                 WHEN days_past_due <= 60 THEN '3 31-60 days'
                 WHEN days_past_due <= 90 THEN '4 61-90 days'
                 ELSE '5 90+ days' END AS bucket
  FROM ar_open_items)
SELECT bucket, COUNT(*) AS n_invoices, ROUND(SUM(open_usd), 2) AS open_usd,
       ROUND(100.0 * SUM(open_usd) / (SELECT SUM(open_usd) FROM ar_open_items), 1) AS pct_of_ar,
       CASE bucket WHEN '1 Current' THEN 0.01 WHEN '2 1-30 days' THEN 0.03
                   WHEN '3 31-60 days' THEN 0.10 WHEN '4 61-90 days' THEN 0.25 ELSE 0.50 END AS ecl_rate,
       ROUND(SUM(open_usd) * CASE bucket WHEN '1 Current' THEN 0.01 WHEN '2 1-30 days' THEN 0.03
                   WHEN '3 31-60 days' THEN 0.10 WHEN '4 61-90 days' THEN 0.25 ELSE 0.50 END, 2) AS ecl_provision_usd
FROM b GROUP BY bucket ORDER BY bucket;

-- Top customer concentration in open AR
DROP VIEW IF EXISTS ar_top_customers;
CREATE VIEW ar_top_customers AS
SELECT o.customer_id, c.customer_name, c.segment, ROUND(SUM(o.open_usd), 2) AS open_usd,
       ROUND(100.0 * SUM(o.open_usd) / (SELECT SUM(open_usd) FROM ar_open_items), 1) AS pct_of_ar
FROM ar_open_items o JOIN dim_customer c USING (customer_id)
GROUP BY o.customer_id ORDER BY open_usd DESC LIMIT 10;
