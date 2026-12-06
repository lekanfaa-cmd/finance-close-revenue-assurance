"""
Revenue close & assurance pipeline.

  1. Load the CSV extracts into an in-memory SQLite database
  2. Create the SQL views in /sql (enrichment, exception detection, recon, AR, deals, JE tests)
  3. Export reconciliation, bridge, exception register, AR aging, deal KPIs and JE tests
  4. Build proposed adjusting journal entries and prove the adjusted ledger ties to control
  5. Draw charts

Usage:  python src/run_reconciliation.py --data data --out outputs
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TABLES = ["dim_customer", "dim_account", "fx_rates", "deals", "billing_documents",
          "ar_payments", "gl_revenue_ledger", "finance_control_totals"]
FY_PERIODS = [f"2025-{m:02d}" for m in range(1, 13)]
ACTION = {
    "DUPLICATE": "Reverse the second posting; fix interface retry logic / add unique-document constraint",
    "UNSUPPORTED_JE": "Reverse pending support; require documented approval for top-side journals",
    "SIGN_ERROR": "Correct sign of credit note; add interface validation (CN must be negative)",
    "FX_ERROR": "Re-translate at the invoice-month rate; lock FX table to period",
    "CUTOFF_IN": "Reclassify to the period the invoice belongs to (reverse here)",
    "CUTOFF_OUT": "Reclassify into this period (post here)",
    "MISSING_POSTING": "Post the missing billing document; investigate interface failure",
    "UNMAPPED_ACCOUNT": "Remap to the correct revenue account; add account validation",
}


def build_db(data_dir: Path) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    for t in TABLES:
        pd.read_csv(data_dir / f"{t}.csv").to_sql(t, con, index=False)
    for f in sorted((ROOT / "sql").glob("*.sql")):
        con.executescript(f.read_text())
    return con


def q(con, sql: str) -> pd.DataFrame:
    return pd.read_sql_query(sql, con)


def adjusting_entries(con) -> pd.DataFrame:
    eff = q(con, """
        SELECT e.entry_id, e.doc_no, e.exception_type, e.period, e.effect_usd,
               COALESCE(b.account_code, g.account_code) AS account_code
        FROM recon_effects e
        LEFT JOIN billing_documents b ON b.doc_no = e.doc_no
        LEFT JOIN (SELECT doc_no, MIN(account_code) AS account_code FROM gl_revenue_ledger GROUP BY doc_no) g
               ON g.doc_no = e.doc_no
        ORDER BY e.period, e.exception_type, e.doc_no""")
    eff["correction_usd"] = (-eff.effect_usd).round(2)
    eff["je_ref"] = [f"ADJ-{i + 1:04d}" for i in range(len(eff))]
    eff["debit_account"] = [("1100 AR" if c > 0 else f"{int(a)} Revenue")
                            for c, a in zip(eff.correction_usd, eff.account_code)]
    eff["credit_account"] = [(f"{int(a)} Revenue" if c > 0 else "1100 AR")
                             for c, a in zip(eff.correction_usd, eff.account_code)]
    eff["amount_usd"] = eff.correction_usd.abs()
    eff["scope"] = ["FY2025" if p in FY_PERIODS else "Outside FY2025 - controller approval"
                    for p in eff.period]
    return eff[["je_ref", "period", "doc_no", "entry_id", "exception_type", "debit_account",
                "credit_account", "amount_usd", "correction_usd", "scope"]]


def run(data_dir: Path, out_dir: Path, charts: bool = True) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    con = build_db(data_dir)

    summary = q(con, "SELECT * FROM recon_summary")
    bridge = q(con, "SELECT * FROM recon_bridge")
    effects = q(con, "SELECT * FROM recon_effects ORDER BY period, exception_type, doc_no")
    dq = q(con, "SELECT * FROM dq_exceptions")
    adj = adjusting_entries(con)

    # Exception register: every item, with action
    reg = pd.concat([effects, dq.rename(columns={"detail": "detail"})], ignore_index=True)
    reg["in_fy2025_scope"] = reg.period.isin(FY_PERIODS)
    reg["recommended_action"] = reg.exception_type.map(ACTION)
    reg.insert(0, "exception_id", [f"EX-{i + 1:04d}" for i in range(len(reg))])

    # Adjusted ledger must tie to control totals
    corr = adj[adj.period.isin(FY_PERIODS)].groupby("period").correction_usd.sum()
    adjusted = summary[["fiscal_period", "ledger_usd", "control_usd"]].copy()
    adjusted["adjustments_usd"] = adjusted.fiscal_period.map(corr).fillna(0.0).round(2)
    adjusted["adjusted_ledger_usd"] = (adjusted.ledger_usd + adjusted.adjustments_usd).round(2)
    adjusted["remaining_difference_usd"] = (adjusted.adjusted_ledger_usd - adjusted.control_usd).round(2)

    ar = q(con, "SELECT * FROM ar_aging_summary")
    ar_top = q(con, "SELECT * FROM ar_top_customers")
    ar_open = q(con, "SELECT * FROM ar_open_items ORDER BY days_past_due DESC")
    seg = q(con, "SELECT * FROM deal_kpis_segment")
    pipe = q(con, "SELECT * FROM pipeline_open")
    book = q(con, "SELECT * FROM bookings_vs_billing")
    je = q(con, "SELECT * FROM je_flags")
    je_sum = q(con, "SELECT * FROM je_test_summary")

    # DSO (count-back, last 90 days of FY2025 net revenue)
    rev90 = con.execute("SELECT SUM(amount_usd) FROM billing_documents "
                        "WHERE invoice_date BETWEEN '2025-10-03' AND '2025-12-31'").fetchone()[0]
    ar_total = float(ar.open_usd.sum())
    dso = round(ar_total / rev90 * 90, 1)
    kpi = pd.DataFrame([
        ("FY2025 ledger revenue (as posted)", summary.ledger_usd.sum()),
        ("FY2025 approved control revenue", summary.control_usd.sum()),
        ("Gross variance (ledger - control)", summary.variance_usd.sum()),
        ("Sum of absolute monthly variances", summary.variance_usd.abs().sum()),
        ("Unexplained variance after bridge", summary.unexplained_usd.abs().sum()),
        ("Remaining difference after adjusting entries", adjusted.remaining_difference_usd.abs().sum()),
        ("Open AR at 31-Dec-2025", ar_total),
        ("Expected credit-loss provision (matrix)", float(ar.ecl_provision_usd.sum())),
        ("DSO (90-day count-back, days)", dso),
        ("Exceptions detected (monetary + DQ)", len(reg)),
    ], columns=["metric", "value"])
    kpi["value"] = kpi.value.round(2)

    for name, df in {"reconciliation_summary": summary, "variance_bridge": bridge,
                     "exception_register": reg, "proposed_adjusting_entries": adj,
                     "adjusted_ledger_tie_out": adjusted, "ar_aging_summary": ar,
                     "ar_top_customers": ar_top, "ar_open_items": ar_open,
                     "deal_kpis_by_segment": seg, "pipeline_open": pipe,
                     "bookings_vs_billing": book, "journal_entry_flags": je,
                     "journal_entry_test_summary": je_sum, "headline_kpis": kpi}.items():
        df.to_csv(out_dir / f"{name}.csv", index=False)

    if charts:
        make_charts(summary, bridge, ar, pipe, out_dir / "charts")
    con.close()
    return dict(summary=summary, bridge=bridge, register=reg, adj=adj, adjusted=adjusted,
                kpi=kpi, ar=ar, seg=seg, pipe=pipe, book=book, je_sum=je_sum, je=je)


def make_charts(summary, bridge, ar, pipe, chart_dir: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    chart_dir.mkdir(parents=True, exist_ok=True)
    navy, red, grey, green = "#1f3a5f", "#c0392b", "#8a8f98", "#2e8b57"
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False})

    # 1. Monthly variance
    fig, ax = plt.subplots(figsize=(9, 4.2))
    cols = [red if v > 0 else navy for v in summary.variance_usd]
    ax.bar(summary.fiscal_period.str[5:], summary.variance_usd / 1000, color=cols)
    ax.axhline(0, color="black", lw=0.8)
    ax.set_title("Ledger minus approved control total, by fiscal month (FY2025)")
    ax.set_xlabel("Month"); ax.set_ylabel("USD thousands")
    fig.tight_layout(); fig.savefig(chart_dir / "01_monthly_variance.png", dpi=150); plt.close(fig)

    # 2. Waterfall: full-year bridge
    fy = bridge.groupby("exception_type").effect_usd.sum()
    order = ["CUTOFF_IN", "CUTOFF_OUT", "DUPLICATE", "UNSUPPORTED_JE", "SIGN_ERROR", "FX_ERROR",
             "MISSING_POSTING"]
    vals = [fy.get(k, 0.0) for k in order]
    fig, ax = plt.subplots(figsize=(9, 4.4))
    run, labels = 0.0, []
    for i, (k, v) in enumerate(zip(order, vals)):
        ax.bar(i, v / 1000, bottom=run / 1000, color=red if v > 0 else navy)
        run += v
        labels.append(k.replace("_", "\n"))
    ax.bar(len(order), run / 1000, color=grey)
    ax.set_xticks(range(len(order) + 1)); ax.set_xticklabels(labels + ["NET\nVARIANCE"], fontsize=8)
    ax.axhline(0, color="black", lw=0.8)
    ax.margins(y=0.10)
    ax.set_title("FY2025 variance bridge: what explains ledger vs control (USD thousands)")
    ax.set_ylabel("USD thousands")
    fig.tight_layout(); fig.savefig(chart_dir / "02_variance_bridge.png", dpi=150); plt.close(fig)

    # 3. AR aging
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(ar.bucket.str[2:], ar.open_usd / 1000, color=[green, navy, navy, red, red])
    for i, (v, p) in enumerate(zip(ar.open_usd, ar.pct_of_ar)):
        ax.text(i, v / 1000, f"{p:.0f}%", ha="center", va="bottom")
    ax.set_title("Open AR by days past due, 31-Dec-2025"); ax.set_ylabel("USD thousands")
    fig.tight_layout(); fig.savefig(chart_dir / "03_ar_aging.png", dpi=150); plt.close(fig)

    # 4. Pipeline
    fig, ax = plt.subplots(figsize=(8, 4))
    x = range(len(pipe))
    ax.bar([i - 0.2 for i in x], pipe.pipeline_usd / 1000, 0.4, label="Unweighted", color=grey)
    ax.bar([i + 0.2 for i in x], pipe.weighted_pipeline_usd / 1000, 0.4, label="Probability-weighted", color=navy)
    ax.set_xticks(list(x)); ax.set_xticklabels(pipe.stage)
    ax.set_title("Open pipeline by stage"); ax.set_ylabel("USD thousands"); ax.legend(frameon=False)
    fig.tight_layout(); fig.savefig(chart_dir / "04_pipeline.png", dpi=150); plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data", default=ROOT / "data", type=Path)
    ap.add_argument("--out", default=ROOT / "outputs", type=Path)
    ap.add_argument("--no-charts", action="store_true")
    a = ap.parse_args()
    r = run(a.data, a.out, charts=not a.no_charts)
    pd.set_option("display.width", 200, "display.float_format", "{:,.2f}".format)
    print("\n=== Reconciliation summary ===\n", r["summary"].to_string(index=False))
    print("\n=== Adjusted ledger tie-out ===\n", r["adjusted"].to_string(index=False))
    print("\n=== Headline KPIs ===\n", r["kpi"].to_string(index=False))


if __name__ == "__main__":
    main()
