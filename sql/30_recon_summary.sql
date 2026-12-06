-- 30_recon_summary.sql
DROP VIEW IF EXISTS recon_ledger;
CREATE VIEW recon_ledger AS
SELECT fiscal_period, ROUND(SUM(amount_usd), 2) AS ledger_usd, COUNT(*) AS n_entries
FROM gl_revenue_ledger
WHERE fiscal_period BETWEEN '2025-01' AND '2025-12'
GROUP BY fiscal_period;

DROP VIEW IF EXISTS recon_summary;
CREATE VIEW recon_summary AS
SELECT c.fiscal_period,
       l.n_entries,
       l.ledger_usd,
       c.approved_net_revenue_usd                                              AS control_usd,
       ROUND(l.ledger_usd - c.approved_net_revenue_usd, 2)                     AS variance_usd,
       ROUND(100.0 * (l.ledger_usd - c.approved_net_revenue_usd)
             / c.approved_net_revenue_usd, 3)                                  AS variance_pct,
       ROUND(COALESCE(e.explained_usd, 0), 2)                                  AS explained_usd,
       ROUND(l.ledger_usd - c.approved_net_revenue_usd - COALESCE(e.explained_usd, 0), 2)
                                                                               AS unexplained_usd,
       CASE WHEN ABS(l.ledger_usd - c.approved_net_revenue_usd)
                 <= 0.001 * c.approved_net_revenue_usd
            THEN 'Within 0.1% tolerance' ELSE 'Investigate' END                AS status
FROM finance_control_totals c
JOIN recon_ledger l ON l.fiscal_period = c.fiscal_period
LEFT JOIN (SELECT period, SUM(effect_usd) AS explained_usd
           FROM recon_effects GROUP BY period) e ON e.period = c.fiscal_period
ORDER BY c.fiscal_period;

DROP VIEW IF EXISTS recon_bridge;
CREATE VIEW recon_bridge AS
SELECT period AS fiscal_period, exception_type,
       COUNT(*) AS n_items, ROUND(SUM(effect_usd), 2) AS effect_usd
FROM recon_effects
WHERE period BETWEEN '2025-01' AND '2025-12'
GROUP BY period, exception_type
ORDER BY period, exception_type;
