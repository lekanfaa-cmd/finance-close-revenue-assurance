"""
Synthetic data generator for the Revenue Close & Assurance project.

Builds a fictional company (Harlow Trading Group) with:
  * a CRM "deal room" (won / lost / open deals)
  * a billing sub-ledger (invoices and credit notes, multi-currency)
  * a general-ledger revenue extract (what ERP actually posted)
  * Finance's approved monthly control totals
  * AR payments

The billing sub-ledger is the source of truth. Known posting errors are then
seeded into the GL extract (duplicates, cut-off, sign, FX, missing postings,
unsupported manual journals, unmapped accounts). The seeded errors are written
to data/injection_manifest.json so the detective controls in the reconciliation
can be tested for recall and precision.

All data is SYNTHETIC. Fully deterministic for a given seed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 2025
FY_START = pd.Timestamp("2025-01-01")
FY_END = pd.Timestamp("2025-12-31")
GL_EXTRACT_END = pd.Timestamp("2026-01-31")

ACCOUNTS = [
    (4000, "Product Revenue", "Revenue", True),
    (4100, "Services Revenue", "Revenue", True),
    (4200, "Subscription Revenue", "Revenue", True),
    (4900, "Sales Returns & Allowances", "Contra-Revenue", True),
    (1100, "Accounts Receivable", "Asset", True),
]
LINE_TO_ACCOUNT = {"Product": 4000, "Services": 4100, "Subscription": 4200}

PREFIX = ["Apex", "Bluewave", "Cedar", "Delta", "Evergreen", "Falcon", "Granite", "Harbor",
          "Ivory", "Juniper", "Kestrel", "Lagoon", "Monarch", "Nimbus", "Orchid", "Pinnacle",
          "Quartz", "Riverstone", "Summit", "Tidewater", "Unity", "Vertex", "Willow", "Zenith"]
SUFFIX = ["Logistics", "Foods", "Energy", "Retail", "Health", "Telecom", "Capital", "Agro",
          "Media", "Industries"]
COUNTRIES = [("Nigeria", "NGN", 0.22), ("United Kingdom", "GBP", 0.10), ("Germany", "EUR", 0.08),
             ("France", "EUR", 0.05), ("Netherlands", "EUR", 0.04), ("United States", "USD", 0.33),
             ("Kenya", "USD", 0.08), ("Ghana", "USD", 0.05), ("South Africa", "USD", 0.05)]
OWNERS = ["A. Bello", "C. Eze", "D. Mensah", "F. Okoro", "H. Musa", "K. Adewale"]
SEG_MEDIAN = {"Enterprise": 180_000, "Mid-Market": 60_000, "SMB": 15_000}
SEG_CYCLE = {"Enterprise": (60, 150), "Mid-Market": (30, 90), "SMB": (10, 45)}
SEG_TERMS = {"Enterprise": 60, "Mid-Market": 45, "SMB": 30}
STAGE_PROB = {"Prospect": 0.10, "Qualified": 0.25, "Proposal": 0.50, "Negotiation": 0.75}


def _bizday(d: pd.Timestamp) -> pd.Timestamp:
    """Roll weekend dates forward to Monday."""
    return d + pd.Timedelta(days=(7 - d.weekday())) if d.weekday() >= 5 else d


def _iso(d) -> str | None:
    return None if d is None or pd.isna(d) else pd.Timestamp(d).strftime("%Y-%m-%d")


def build_customers(rng) -> pd.DataFrame:
    names = [f"{p} {s} Ltd" for p in PREFIX for s in SUFFIX]
    rng.shuffle(names)
    probs = np.array([c[2] for c in COUNTRIES])
    probs = probs / probs.sum()
    rows = []
    for i in range(60):
        country, cur, _ = COUNTRIES[rng.choice(len(COUNTRIES), p=probs)]
        seg = rng.choice(["Enterprise", "Mid-Market", "SMB"], p=[0.15, 0.35, 0.50])
        rows.append(dict(customer_id=f"C{i + 1:03d}", customer_name=names[i], segment=seg,
                         country=country, billing_currency=cur,
                         payment_terms_days=SEG_TERMS[seg]))
    return pd.DataFrame(rows)


def build_fx(rng) -> pd.DataFrame:
    months = pd.period_range("2024-12", "2026-01", freq="M")
    base = {"USD": 1.0, "EUR": 1.06, "GBP": 1.26, "NGN": 1 / 1550}
    vol = {"EUR": 0.02, "GBP": 0.02, "NGN": 0.025}
    drift = {"EUR": 0.0, "GBP": 0.0, "NGN": -0.01}  # naira weakens over the year
    rows, cur = [], dict(base)
    for m in months:
        for c in base:
            if c != "USD":
                cur[c] = cur[c] * float(np.exp(rng.normal(drift[c], vol[c])))
            rows.append(dict(fx_month=str(m), currency=c, usd_per_unit=round(cur[c], 8)))
    return pd.DataFrame(rows)


def build_deals(rng, customers: pd.DataFrame):
    deals = []

    def new_deal(i, status):
        cust = customers.iloc[rng.integers(len(customers))]
        seg = cust.segment
        amount = float(np.round(rng.lognormal(np.log(SEG_MEDIAN[seg]), 0.5), -2))
        line = rng.choice(["Product", "Services", "Subscription"], p=[0.30, 0.30, 0.40])
        lo, hi = SEG_CYCLE[seg]
        cycle = int(rng.integers(lo, hi + 1))
        d = dict(deal_id=f"D{i:04d}", customer_id=cust.customer_id, owner=rng.choice(OWNERS),
                 product_line=line, contract_value_usd=amount, status=status)
        if status == "Won":
            closed = pd.Timestamp("2024-10-01") + pd.Timedelta(days=int(rng.integers(0, 425)))
            d.update(stage="Closed Won", created_date=closed - pd.Timedelta(days=cycle),
                     closed_date=closed, expected_close_date=closed, loss_reason=None)
        elif status == "Lost":
            closed = pd.Timestamp("2025-01-15") + pd.Timedelta(days=int(rng.integers(0, 340)))
            d.update(stage="Closed Lost", created_date=closed - pd.Timedelta(days=cycle),
                     closed_date=closed, expected_close_date=closed,
                     loss_reason=rng.choice(["Price", "Competitor", "No decision", "Budget freeze"]))
        else:
            created = pd.Timestamp("2025-06-01") + pd.Timedelta(days=int(rng.integers(0, 197)))
            d.update(stage=rng.choice(list(STAGE_PROB)), created_date=created, closed_date=pd.NaT,
                     expected_close_date=pd.Timestamp("2026-01-15")
                     + pd.Timedelta(days=int(rng.integers(0, 166))), loss_reason=None)
        deals.append(d)

    i = 1
    for status, n in (("Won", 230), ("Lost", 110), ("Open", 55)):
        for _ in range(n):
            new_deal(i, status)
            i += 1
    return pd.DataFrame(deals)


def build_invoice_schedule(rng, deals, customers):
    """Invoice lines (pre-FX) from won deals plus small stand-alone invoices."""
    cust = customers.set_index("customer_id")
    lines = []
    won = deals[deals.status == "Won"]
    for d in won.itertuples():
        start = d.closed_date + pd.Timedelta(days=int(rng.integers(5, 26)))
        if d.product_line == "Product":
            sched = [start]
        elif d.product_line == "Services":
            k = int(rng.integers(2, 5))
            sched = [start + pd.Timedelta(days=int(rng.integers(30, 46)) * j) for j in range(k)]
        else:
            n = int(rng.choice([6, 12]))
            sched = [start + pd.DateOffset(months=j) for j in range(n)]
        for dt in sched:
            lines.append(dict(deal_id=d.deal_id, customer_id=d.customer_id,
                              product_line=d.product_line,
                              invoice_date=_bizday(pd.Timestamp(dt)),
                              usd_target=d.contract_value_usd / len(sched)))
    for _ in range(260):  # stand-alone, no deal
        c = customers.iloc[rng.integers(len(customers))]
        dt = pd.Timestamp("2024-12-01") + pd.Timedelta(days=int(rng.integers(0, 396)))
        lines.append(dict(deal_id=None, customer_id=c.customer_id,
                          product_line=rng.choice(["Product", "Services"]),
                          invoice_date=_bizday(dt),
                          usd_target=float(np.round(rng.lognormal(np.log(4000), 0.6), -1))))
    df = pd.DataFrame(lines)
    df = df[(df.invoice_date >= "2024-12-01") & (df.invoice_date <= FY_END)]
    df = df.sort_values(["invoice_date", "customer_id"]).reset_index(drop=True)
    df["currency"] = df.customer_id.map(cust.billing_currency)
    df["terms"] = df.customer_id.map(cust.payment_terms_days)
    return df


def build_billing(rng, sched, fx) -> pd.DataFrame:
    fxk = {(r.fx_month, r.currency): r.usd_per_unit for r in fx.itertuples()}
    rows, seq = [], 1
    for r in sched.itertuples():
        rate = fxk[(r.invoice_date.strftime("%Y-%m"), r.currency)]
        local = round(r.usd_target / rate, 2)
        usd = round(local * rate, 2)
        rows.append(dict(doc_no=f"INV-{r.invoice_date.year}-{seq:06d}", doc_type="INV",
                         orig_doc_no=None, deal_id=r.deal_id, customer_id=r.customer_id,
                         account_code=LINE_TO_ACCOUNT[r.product_line], invoice_date=r.invoice_date,
                         due_date=r.invoice_date + pd.Timedelta(days=int(r.terms)),
                         currency=r.currency, amount_local=local, fx_rate=rate, amount_usd=usd))
        seq += 1
    inv = pd.DataFrame(rows)

    # credit notes: ~5.5% of FY2025 invoices, at the original invoice's FX rate
    cand = inv[(inv.invoice_date >= FY_START) & (inv.invoice_date <= "2025-11-30")]
    pick = cand.sample(frac=0.055, random_state=SEED)
    cns, cseq = [], 1
    for r in pick.sort_values("invoice_date").itertuples():
        cn_date = _bizday(r.invoice_date + pd.Timedelta(days=int(rng.integers(10, 61))))
        if cn_date > FY_END:
            continue
        pct = float(rng.choice([0.10, 0.25, 0.50, 1.0]))
        local = -round(r.amount_local * pct, 2)
        cns.append(dict(doc_no=f"CN-{cn_date.year}-{cseq:05d}", doc_type="CN", orig_doc_no=r.doc_no,
                        deal_id=r.deal_id, customer_id=r.customer_id, account_code=4900,
                        invoice_date=cn_date, due_date=cn_date, currency=r.currency,
                        amount_local=local, fx_rate=r.fx_rate,
                        amount_usd=-r.amount_usd if pct == 1.0 else round(local * r.fx_rate, 2)))
        cseq += 1
    bill = pd.concat([inv, pd.DataFrame(cns)], ignore_index=True)
    return bill.sort_values(["invoice_date", "doc_no"]).reset_index(drop=True)


def build_payments(rng, bill, asof=FY_END) -> pd.DataFrame:
    cn = bill[bill.doc_type == "CN"].groupby("orig_doc_no").agg(cn_total=("amount_usd", "sum"),
                                                                 cn_last=("invoice_date", "max"))
    rows = []
    for r in bill[(bill.doc_type == "INV") & (bill.invoice_date <= asof)].itertuples():
        net = r.amount_usd + (cn.cn_total.get(r.doc_no, 0.0))
        if net <= 0.005 or rng.random() < 0.04:  # fully credited, or never pays
            continue
        delay = int(rng.normal(5, 18)) if rng.random() > 0.07 else int(rng.integers(60, 121))
        pay_date = max(_bizday(r.due_date + pd.Timedelta(days=delay)),
                       r.invoice_date + pd.Timedelta(days=3))
        if r.doc_no in cn.index:
            pay_date = max(pay_date, cn.cn_last[r.doc_no])
        if pay_date > asof:
            continue
        amt = round(net * (rng.uniform(0.6, 0.9) if rng.random() < 0.10 else 1.0), 2)
        rows.append(dict(payment_id=f"PAY-{len(rows) + 1:06d}", doc_no=r.doc_no,
                         customer_id=r.customer_id, payment_date=pay_date, amount_usd=amt))
    return pd.DataFrame(rows)


def build_gl(rng, bill, fx):
    """Post billing into the GL and seed documented errors. Returns (gl, control, manifest)."""
    fxk = {(r.fx_month, r.currency): r.usd_per_unit for r in fx.itertuples()}
    fy_inv = bill[(bill.doc_type == "INV") & (bill.invoice_date >= FY_START)]
    used: set[str] = set()
    manifest: dict[str, list] = {}

    def take(pool: pd.DataFrame, n: int, key: str):
        pool = pool[~pool.doc_no.isin(used)].sample(frac=1, random_state=int(rng.integers(1_000_000)))
        chosen = pool.head(n)
        used.update(chosen.doc_no)
        manifest[key] = chosen.doc_no.tolist()
        return chosen

    inv_dates = bill.invoice_date
    last_day = inv_dates + pd.offsets.MonthEnd(0)
    month_end_gap = (last_day - inv_dates).dt.days

    # --- cut-off errors ---------------------------------------------------------------
    inv_all = bill[bill.doc_type == "INV"]
    late = inv_all[(month_end_gap.loc[inv_all.index] <= 3) & (inv_all.amount_usd > 1500)
                   & (inv_all.invoice_date >= "2025-02-01") & (inv_all.invoice_date <= "2025-11-30")]
    ye = inv_all[(inv_all.invoice_date >= "2025-12-26") & (inv_all.amount_usd > 1500)]
    py = inv_all[(inv_all.invoice_date >= "2024-12-20") & (inv_all.invoice_date <= "2024-12-31")
                 & (inv_all.amount_usd > 1500)]
    early = inv_all[(inv_all.invoice_date.dt.day <= 3) & (inv_all.invoice_date >= "2025-03-01")
                    & (inv_all.invoice_date <= "2025-12-31") & (inv_all.amount_usd > 1500)]
    post_override: dict[str, pd.Timestamp] = {}
    for key, pool, n in (("CUTOFF_LATE_POSTED", late, 12), ("CUTOFF_YEAR_END", ye, 4),
                         ("CUTOFF_PRIOR_YEAR", py, 2), ("CUTOFF_EARLY_POSTED", early, 3)):
        ch = take(pool, n, key)
        for r in ch.itertuples():
            if key == "CUTOFF_EARLY_POSTED":
                post_override[r.doc_no] = r.invoice_date.replace(day=1) - pd.Timedelta(days=1)
            else:
                nxt = (r.invoice_date + pd.offsets.MonthBegin(1)).normalize()
                post_override[r.doc_no] = nxt + pd.Timedelta(days=int(rng.integers(0, 3)))

    # --- value errors -------------------------------------------------------------------
    big = fy_inv[fy_inv.amount_usd > 5000]
    take(big, 11, "DUPLICATE")
    take(bill[(bill.doc_type == "CN") & (bill.invoice_date >= FY_START)], 6, "SIGN_ERROR")
    fx_pool = big[big.currency != "USD"].copy()
    fx_pool["wrong_rate"] = [fxk.get(((r.invoice_date - pd.DateOffset(months=1)).strftime("%Y-%m"),
                                      r.currency)) for r in fx_pool.itertuples()]
    fx_pool = fx_pool[(abs(fx_pool.wrong_rate / fx_pool.fx_rate - 1) > 0.004)]
    fx_ch = take(fx_pool, 9, "FX_ERROR")
    wrong = dict(zip(fx_ch.doc_no, fx_pool.set_index("doc_no").loc[fx_ch.doc_no, "wrong_rate"]))
    take(fy_inv[fy_inv.amount_usd > 3000], 4, "MISSING_POSTING")
    take(fy_inv[fy_inv.account_code != 4900], 4, "UNMAPPED_ACCOUNT")

    # --- build GL rows -----------------------------------------------------------------
    gl, eid = [], 1

    def add(**kw):
        nonlocal eid
        kw["entry_id"] = f"JE{eid:07d}"
        eid += 1
        gl.append(kw)

    dup_set, sign_set, miss_set = set(manifest["DUPLICATE"]), set(manifest["SIGN_ERROR"]), set(manifest["MISSING_POSTING"])
    unm_set = set(manifest["UNMAPPED_ACCOUNT"])
    for r in bill.itertuples():
        if r.doc_no in miss_set:
            continue
        pdate = post_override.get(r.doc_no, r.invoice_date)
        local, rate, usd, acct = r.amount_local, r.fx_rate, r.amount_usd, r.account_code
        if r.doc_no in sign_set:
            local, usd = abs(local), abs(usd)
        if r.doc_no in wrong:
            rate = wrong[r.doc_no]
            usd = round(local * rate, 2)
        if r.doc_no in unm_set:
            acct = 4999
        row = dict(doc_no=r.doc_no, doc_type=r.doc_type, posting_date=pdate, created_date=pdate,
                   fiscal_period=pdate.strftime("%Y-%m"), customer_id=r.customer_id,
                   account_code=acct, currency=r.currency, amount_local=local, fx_rate=rate,
                   amount_usd=usd, entry_source="ERP_INTERFACE", posted_by="SYS_INTERFACE",
                   memo="Billing interface")
        add(**row)
        if r.doc_no in dup_set:
            add(**{**row, "memo": "Billing interface"})

    # --- unsupported manual journals ----------------------------------------------------
    jes = [("2025-03-31", 4200, 25000, "mgr.adeyemi", "Top-side adjustment", 4),
           ("2025-06-30", 4000, 40000, "mgr.adeyemi", "", 6),
           ("2025-08-31", 4100, 18500, "fin.temp01", "Manual accrual", 5),
           ("2025-09-30", 4200, 30000, "mgr.adeyemi", "Top-side adjustment", 8),
           ("2025-11-30", 4000, -12000, "fin.temp01", "", 3),
           ("2025-12-31", 4200, 50000, "mgr.adeyemi", "Year-end true-up", 9)]
    manifest["UNSUPPORTED_JE"] = []
    for k, (d, acct, amt, user, memo, lag) in enumerate(jes, 1):
        d = pd.Timestamp(d)
        docn = f"JE-MAN-{k:04d}"
        manifest["UNSUPPORTED_JE"].append(docn)
        add(doc_no=docn, doc_type="ADJ", posting_date=d, created_date=d + pd.Timedelta(days=lag),
            fiscal_period=d.strftime("%Y-%m"), customer_id=None, account_code=acct, currency="USD",
            amount_local=amt, fx_rate=1.0, amount_usd=float(amt), entry_source="MANUAL_JE",
            posted_by=user, memo=memo)

    gl = pd.DataFrame(gl)
    gl = gl[(gl.posting_date >= FY_START) & (gl.posting_date <= GL_EXTRACT_END)]
    gl = gl.sort_values(["posting_date", "entry_id"]).reset_index(drop=True)
    gl["entry_id"] = [f"JE{i + 1:07d}" for i in range(len(gl))]

    # --- Finance's approved control totals (net revenue by invoice month, FY2025) -------
    fy = bill[(bill.invoice_date >= FY_START) & (bill.invoice_date <= FY_END)].copy()
    fy["p"] = fy.invoice_date.dt.strftime("%Y-%m")
    ctl = fy.groupby("p").amount_usd.sum().round(2).reset_index()
    ctl.columns = ["fiscal_period", "approved_net_revenue_usd"]
    ctl["approved_by"] = "Financial Controller"
    ctl["approved_date"] = [_iso(_bizday(pd.Period(p).end_time.normalize() + pd.Timedelta(days=8)))
                            for p in ctl.fiscal_period]
    return gl, ctl, manifest


def generate(out_dir: Path, seed: int = SEED) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    customers = build_customers(rng)
    fx = build_fx(rng)
    deals = build_deals(rng, customers)
    sched = build_invoice_schedule(rng, deals, customers)
    bill = build_billing(rng, sched, fx)
    pay = build_payments(rng, bill)
    gl, ctl, manifest = build_gl(rng, bill, fx)

    coa = pd.DataFrame(ACCOUNTS, columns=["account_code", "account_name", "account_class", "is_active"])
    for df, cols in ((deals, ["created_date", "closed_date", "expected_close_date"]),
                     (bill, ["invoice_date", "due_date"]), (pay, ["payment_date"]),
                     (gl, ["posting_date", "created_date"])):
        for c in cols:
            df[c] = df[c].map(_iso)
    files = {"dim_customer": customers, "dim_account": coa, "fx_rates": fx, "deals": deals,
             "billing_documents": bill, "ar_payments": pay, "gl_revenue_ledger": gl,
             "finance_control_totals": ctl}
    for name, df in files.items():
        df.to_csv(out_dir / f"{name}.csv", index=False)
    (out_dir / "injection_manifest.json").write_text(json.dumps(manifest, indent=2))
    return {k: len(v) for k, v in files.items()}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--out", default="data", type=Path)
    ap.add_argument("--seed", default=SEED, type=int)
    a = ap.parse_args()
    for k, v in generate(a.out, a.seed).items():
        print(f"{k:24s}{v:>7,d} rows")
