-- 50_deal_kpis.sql   (deal room analytics, as-of 2025-12-31)
DROP VIEW IF EXISTS deal_kpis_segment;
CREATE VIEW deal_kpis_segment AS
SELECT c.segment,
       SUM(d.status = 'Won')  AS won,
       SUM(d.status = 'Lost') AS lost,
       ROUND(100.0 * SUM(d.status = 'Won') / NULLIF(SUM(d.status IN ('Won','Lost')), 0), 1) AS win_rate_pct,
       ROUND(AVG(CASE WHEN d.status = 'Won'
                 THEN julianday(d.closed_date) - julianday(d.created_date) END), 0) AS avg_cycle_days,
       ROUND(SUM(CASE WHEN d.status = 'Won' THEN d.contract_value_usd ELSE 0 END), 0) AS won_value_usd,
       ROUND(AVG(CASE WHEN d.status = 'Won' THEN d.contract_value_usd END), 0) AS avg_won_deal_usd
FROM deals d JOIN dim_customer c USING (customer_id)
GROUP BY c.segment ORDER BY won_value_usd DESC;

DROP VIEW IF EXISTS pipeline_open;
CREATE VIEW pipeline_open AS
SELECT stage, COUNT(*) AS n_deals, ROUND(SUM(contract_value_usd), 0) AS pipeline_usd,
       CASE stage WHEN 'Prospect' THEN 0.10 WHEN 'Qualified' THEN 0.25
                  WHEN 'Proposal' THEN 0.50 ELSE 0.75 END AS stage_probability,
       ROUND(SUM(contract_value_usd) * CASE stage WHEN 'Prospect' THEN 0.10 WHEN 'Qualified' THEN 0.25
                  WHEN 'Proposal' THEN 0.50 ELSE 0.75 END, 0) AS weighted_pipeline_usd
FROM deals WHERE status = 'Open' GROUP BY stage ORDER BY stage_probability;

-- Bookings (closed-won, by quarter) vs revenue actually billed on those deals in FY2025
DROP VIEW IF EXISTS bookings_vs_billing;
CREATE VIEW bookings_vs_billing AS
WITH won AS (
  SELECT d.deal_id, d.contract_value_usd,
         CASE WHEN d.closed_date < '2025-01-01' THEN 'FY2024 Q4'
              ELSE '2025 Q' || ((CAST(substr(d.closed_date, 6, 2) AS INTEGER) + 2) / 3) END AS booking_quarter
  FROM deals d WHERE d.status = 'Won'),
billed AS (
  SELECT deal_id, SUM(amount_usd) AS billed_fy25
  FROM billing_documents WHERE deal_id IS NOT NULL AND invoice_date BETWEEN '2025-01-01' AND '2025-12-31'
  GROUP BY deal_id)
SELECT w.booking_quarter, COUNT(*) AS deals_won,
       ROUND(SUM(w.contract_value_usd), 0) AS bookings_usd,
       ROUND(SUM(COALESCE(b.billed_fy25, 0)), 0) AS billed_fy25_usd,
       ROUND(100.0 * SUM(COALESCE(b.billed_fy25, 0)) / SUM(w.contract_value_usd), 1) AS billed_pct_of_bookings
FROM won w LEFT JOIN billed b USING (deal_id)
GROUP BY w.booking_quarter ORDER BY w.booking_quarter;
