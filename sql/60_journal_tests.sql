-- 60_journal_tests.sql   Manual-journal risk indicators (typical ISA 240 / SOX JE tests)
DROP VIEW IF EXISTS je_flags;
CREATE VIEW je_flags AS
SELECT entry_id, doc_no, posting_date, created_date, posted_by, account_code, amount_usd, memo,
       (strftime('%w', posting_date) IN ('0', '6'))                                    AS weekend_posting,
       (ABS(amount_usd) >= 1000 AND amount_usd = ROUND(amount_usd / 1000.0) * 1000)    AS round_amount,
       ((julianday(created_date) - julianday(date(posting_date, 'start of month', '+1 month', '-1 day'))) > 2)
                                                                                       AS created_after_period_end,
       (memo IS NULL OR TRIM(memo) = '')                                               AS missing_description,
       (NOT EXISTS (SELECT 1 FROM billing_documents b WHERE b.doc_no = g.doc_no))      AS no_source_document
FROM gl_revenue_ledger g
WHERE entry_source = 'MANUAL_JE';

DROP VIEW IF EXISTS je_test_summary;
CREATE VIEW je_test_summary AS
SELECT 'Weekend / non-business-day posting' AS test, SUM(weekend_posting) AS flagged, COUNT(*) AS population FROM je_flags
UNION ALL SELECT 'Round-thousand amounts', SUM(round_amount), COUNT(*) FROM je_flags
UNION ALL SELECT 'Created after period end', SUM(created_after_period_end), COUNT(*) FROM je_flags
UNION ALL SELECT 'Missing description', SUM(missing_description), COUNT(*) FROM je_flags
UNION ALL SELECT 'No supporting source document', SUM(no_source_document), COUNT(*) FROM je_flags;
