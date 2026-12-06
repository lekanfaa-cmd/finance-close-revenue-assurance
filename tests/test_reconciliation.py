"""
Controls tests. Run with:  python -m unittest discover -s tests -v   (or pytest)

The key idea: the seeded-error manifest is the "answer key". The detective controls in
sql/ never read it, so matching it proves recall and precision of the controls.
"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import generate_data  # noqa: E402
import run_reconciliation as rr  # noqa: E402

CUTOFF_KEYS = ["CUTOFF_LATE_POSTED", "CUTOFF_YEAR_END", "CUTOFF_PRIOR_YEAR", "CUTOFF_EARLY_POSTED"]


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data = Path(cls.tmp.name) / "data"
        generate_data.generate(cls.data)
        cls.res = rr.run(cls.data, Path(cls.tmp.name) / "out", charts=False)
        cls.manifest = json.loads((cls.data / "injection_manifest.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_generator_is_deterministic(self):
        with tempfile.TemporaryDirectory() as d2:
            generate_data.generate(Path(d2))
            for f in ("gl_revenue_ledger.csv", "finance_control_totals.csv", "billing_documents.csv"):
                h1 = hashlib.sha256((self.data / f).read_bytes()).hexdigest()
                h2 = hashlib.sha256((Path(d2) / f).read_bytes()).hexdigest()
                self.assertEqual(h1, h2, f)

    def test_billing_subledger_ties_to_control_totals(self):
        bill = pd.read_csv(self.data / "billing_documents.csv")
        bill = bill[(bill.invoice_date >= "2025-01-01") & (bill.invoice_date <= "2025-12-31")]
        by_p = bill.groupby(bill.invoice_date.str[:7]).amount_usd.sum().round(2)
        ctl = pd.read_csv(self.data / "finance_control_totals.csv").set_index("fiscal_period")
        self.assertTrue((by_p - ctl.approved_net_revenue_usd).abs().max() < 0.01)

    def test_variance_is_fully_explained(self):
        self.assertLess(self.res["summary"].unexplained_usd.abs().max(), 0.01)

    def test_adjusting_entries_tie_ledger_to_control(self):
        self.assertLess(self.res["adjusted"].remaining_difference_usd.abs().max(), 0.01)

    def test_detective_controls_match_seeded_errors(self):
        reg = self.res["register"]
        detected = {k: set(g.doc_no) for k, g in reg.groupby("exception_type")}
        expected = {
            "DUPLICATE": set(self.manifest["DUPLICATE"]),
            "SIGN_ERROR": set(self.manifest["SIGN_ERROR"]),
            "FX_ERROR": set(self.manifest["FX_ERROR"]),
            "MISSING_POSTING": set(self.manifest["MISSING_POSTING"]),
            "UNSUPPORTED_JE": set(self.manifest["UNSUPPORTED_JE"]),
            "UNMAPPED_ACCOUNT": set(self.manifest["UNMAPPED_ACCOUNT"]),
            "CUTOFF_IN": set().union(*[set(self.manifest[k]) for k in CUTOFF_KEYS]),
        }
        for kind, exp in expected.items():
            self.assertEqual(detected.get(kind, set()), exp, f"{kind}: recall/precision < 100%")

    def test_cutoff_effects_net_to_zero_across_periods(self):
        reg = self.res["register"]
        cin = reg[reg.exception_type == "CUTOFF_IN"].effect_usd.sum()
        cout = reg[reg.exception_type == "CUTOFF_OUT"].effect_usd.sum()
        self.assertAlmostEqual(cin + cout, 0.0, places=2)

    def test_unmapped_accounts_are_flagged(self):
        self.assertEqual(len(self.res["register"][self.res["register"].exception_type == "UNMAPPED_ACCOUNT"]), 4)

    def test_credit_notes_are_negative_in_billing(self):
        bill = pd.read_csv(self.data / "billing_documents.csv")
        self.assertTrue((bill[bill.doc_type == "CN"].amount_usd < 0).all())

    def test_manual_journals_all_flagged_no_source(self):
        self.assertEqual(int(self.res["je"].no_source_document.sum()), len(self.res["je"]))


if __name__ == "__main__":
    unittest.main()
