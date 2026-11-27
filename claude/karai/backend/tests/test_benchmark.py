import unittest
from datetime import date
from decimal import Decimal as Dc
from app.core.benchmark import FG, BOM, run_benchmark
from app.core.ledger import InsufficientStock, Kind, StockLedger
from app.core.gst import gst_split, build_invoice, InvoiceNumberer, financial_year
from app.core.money import to_paise, fmt_inr
from app.core.production import run_production, variance_pct
from app.core.receivables import allocate_fifo, ageing, record_payment
from app.core.sales import approve_and_invoice, dispatch
from app.core.units import convert, cartons_for


class Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = run_benchmark()

    def test_weighted_average_flour(self):
        self.assertEqual(self.r["flour_avg_rupees"], Dc("43.125"))

    def test_receipt_and_issue_closing_stocks(self):
        c = self.r["closing"]
        self.assertEqual((c["Flour"], c["Cooking oil"], c["Salt and spice mix"]), (120, Dc("19.5"), Dc("3.8")))

    def test_packaging_consumption(self):
        c = self.r["closing"]
        self.assertEqual((c["200 g pouch"], c["Carton"]), (306, 21))
        s = self.r["ledger"].summary("200 g pouch")
        self.assertEqual((s["issues"], s["damage"]), (188, 6))      # damage recorded separately

    def test_production_output_and_dispatch_deduction(self):
        self.assertEqual(self.r["after_production_fg"], 238)
        self.assertEqual(self.r["after_dispatch_fg"], 88)

    def test_variances_and_flags(self):
        v = {x.name: x for x in self.r["run"].variances}
        self.assertEqual(v["YIELD"].pct, Dc("-6")); self.assertTrue(v["YIELD"].flagged)
        self.assertEqual(v["Cooking oil"].pct, Dc("5")); self.assertTrue(v["Cooking oil"].flagged)
        self.assertFalse(v["Flour"].flagged); self.assertFalse(v["200 g pouch"].flagged)  # -3% is not > 3%

    def test_gst_intra_state(self):
        a = self.r["invoice_a"]
        self.assertEqual((a.taxable, a.cgst, a.sgst, a.igst, a.total), (750000, 18750, 18750, 0, 787500))

    def test_gst_inter_state_igst(self):
        self.assertEqual(self.r["b_igst_preview"], {"cgst": 0, "sgst": 0, "igst": 30000})
        inv = build_invoice("X", date(2026, 11, 27), "B", "Karnataka", "Tamil Nadu", [(FG, "1905", 120, 5000)])
        self.assertEqual((inv.igst, inv.total), (30000, 630000))

    def test_insufficient_stock_blocks_invoice_and_dispatch(self):
        self.assertEqual((self.r["avail_b"].available, self.r["avail_b"].shortage), (88, 32))
        self.assertFalse(self.r["b_invoiced"])
        self.assertEqual(self.r["b_error"].shortage, 32)
        self.assertEqual(len(self.r["ledger"].movements and [m for m in self.r["ledger"].movements if m.kind == Kind.SALE]), 1)

    def test_payment_and_outstanding(self):
        a = self.r["invoice_a"]
        self.assertEqual((a.paid, a.outstanding), (400000, 387500))

    def test_costing(self):
        run = self.r["run"]
        self.assertEqual(run.consumption_cost_paise, 405500)   # 1725+1470+240+485+135 rupees
        self.assertEqual(run.total_cost_paise, 585500)
        self.assertEqual(run.cost_per_good_packet_rupees, Dc("31.14"))

    def test_ledger_reconciles_for_every_item(self):
        L = self.r["ledger"]
        for item in ["Flour", "Cooking oil", "Salt and spice mix", "200 g pouch", "Carton", FG]:
            self.assertEqual(L.summary(item)["closing"], L.on_hand(item))
            self.assertEqual(sum(m.qty_delta for m in L.movements if m.item == item), L.on_hand(item))
        self.assertTrue(all(m.source_type and m.source_id for m in L.movements))

    def test_deterministic_after_reset(self):
        again = run_benchmark()
        self.assertEqual(again["closing"], self.r["closing"])


class Units(unittest.TestCase):
    def test_conversions(self):
        self.assertEqual(convert(1500, "g", "kg"), Dc("1.5")); self.assertEqual(convert(2, "l", "ml"), 2000)
        with self.assertRaises(ValueError): convert(1, "kg", "l")
        self.assertEqual(cartons_for(188), 10)


class Safety(unittest.TestCase):
    def test_no_negative_stock_and_atomic_production(self):
        L = StockLedger(); L.post("Flour", Kind.OPENING, 10, "ob", "1", 4200)
        with self.assertRaises(InsufficientStock): L.post("Flour", Kind.ISSUE, 11, "x", "1")
        self.assertEqual(L.on_hand("Flour"), 10)
        with self.assertRaises(InsufficientStock):           # oil missing -> nothing posted
            run_production(L, BOM, "PR-X", {"Flour": 5, "Cooking oil": 1}, 10)
        self.assertEqual(L.on_hand("Flour"), 10)

    def test_floats_rejected(self):
        with self.assertRaises(TypeError): to_paise(45.5)

    def test_split_odd_paise_sums_exactly(self):
        s = gst_split(10010, 500, True); self.assertEqual(s["cgst"] + s["sgst"], 501)

    def test_fifo_allocation_ageing_and_numbering(self):
        n = InvoiceNumberer()
        i1 = build_invoice(n.next(date(2026, 3, 31)), date(2026, 3, 31), "C", "Tamil Nadu", "Tamil Nadu", [("P", "1", 10, 5000)])
        i2 = build_invoice(n.next(date(2026, 4, 1)), date(2026, 4, 1), "C", "Tamil Nadu", "Tamil Nadu", [("P", "1", 10, 5000)])
        self.assertEqual((i1.number, i2.number), ("KRI/2025-26/00001", "KRI/2026-27/00001"))
        self.assertEqual(allocate_fifo([i2, i1], 60000, "P1"), [(i1.number, 52500), (i2.number, 7500)])
        with self.assertRaises(ValueError): record_payment(i1, 1, "P2")
        self.assertEqual(ageing([i2], date(2026, 6, 15))["61-90"], i2.outstanding)

    def test_fmt_inr(self):
        self.assertEqual(fmt_inr(123456789), "₹12,34,567.89")


if __name__ == "__main__":
    unittest.main()
