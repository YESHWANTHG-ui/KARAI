"""The mandatory Murukku 200 g benchmark, executed end-to-end through the engine."""
from datetime import date
from decimal import Decimal as Dc
from .ledger import InsufficientStock, Kind, StockLedger
from .production import Bom, BomLine, add_conversion_costs, run_production
from .sales import approve_and_invoice, check_availability, dispatch, preview_tax
from .receivables import record_payment
from .gst import InvoiceNumberer
from .money import to_paise, fmt_inr

FG = "Murukku 200 g"
BOM = Bom(FG, Dc(200), (BomLine("Flour", Dc(40), "raw"), BomLine("Cooking oil", Dc(10), "raw"),
                        BomLine("Salt and spice mix", Dc("1.2"), "raw"),
                        BomLine("200 g pouch", Dc(200), "packaging"), BomLine("Carton", Dc(10), "packaging")))
OPENING = [("Flour", 100, 42), ("Cooking oil", 30, 140), ("Salt and spice mix", 5, 200),
           ("200 g pouch", 500, "2.50"), ("Carton", 30, 15)]


def run_benchmark() -> dict:
    L, nums, r = StockLedger(), InvoiceNumberer(), {}
    for item, q, rate in OPENING:
        L.post(item, Kind.OPENING, q, "opening_balance", "OB-1", to_paise(rate))
    L.post(FG, Kind.OPENING, 50, "opening_balance", "OB-1", 0, note="Opening cost not specified -> 0")
    # 1 purchase
    L.post("Flour", Kind.RECEIPT, 60, "purchase", "PUR-0001", to_paise(45))
    r["flour_avg_rupees"] = L.avg_cost("Flour") / 100
    # 2-3 production + variance
    run = run_production(L, BOM, "PR-0001", {"Flour": 40, "Cooking oil": Dc("10.5"), "Salt and spice mix": Dc("1.2"),
                                             "200 g pouch": 188, "Carton": 9}, 188, {"200 g pouch": 6})
    r["run"], r["after_production_fg"] = run, L.on_hand(FG)
    # 4-5 Retailer A
    inv_a = approve_and_invoice(L, [(FG, 150, to_paise(50))], "Retailer A", "Tamil Nadu",
                                (lambda: nums.next(date(2026, 11, 27))), date(2026, 11, 27))
    dispatch(L, inv_a)
    r["invoice_a"], r["after_dispatch_fg"] = inv_a, L.on_hand(FG)
    # 6 Distributor B
    r["avail_b"] = check_availability(L, FG, 120)
    try:
        approve_and_invoice(L, [(FG, 120, to_paise(50))], "Distributor B", "Karnataka", (lambda: nums.next(date(2026, 11, 27))), date(2026, 11, 27))
        r["b_invoiced"] = True
    except InsufficientStock as e:
        r["b_invoiced"], r["b_error"] = False, e
    r["b_igst_preview"] = preview_tax("Karnataka", 120 * to_paise(50))
    # 7 payment
    record_payment(inv_a, to_paise(4000), "PAY-0001")
    # 8 conversion cost
    add_conversion_costs(L, run, to_paise(1200), to_paise(600))
    r["ledger"], r["closing"] = L, {i: L.on_hand(i) for i in [x[0] for x in OPENING] + [FG]}
    return r


if __name__ == "__main__":
    r = run_benchmark(); run, a = r["run"], r["invoice_a"]
    print("Closing stock:", {k: str(v) for k, v in r["closing"].items()})
    print("Variances:", [(v.name, str(v.pct), "FLAG" if v.flagged else "ok") for v in run.variances])
    print("Invoice A:", a.number, fmt_inr(a.taxable), fmt_inr(a.cgst), fmt_inr(a.sgst), fmt_inr(a.total),
          "outstanding", fmt_inr(a.outstanding))
    print("B shortage:", r["avail_b"].shortage, "invoiced:", r["b_invoiced"], "IGST preview:", r["b_igst_preview"])
    print("Production cost:", fmt_inr(run.total_cost_paise), "per packet:", run.cost_per_good_packet_rupees)
