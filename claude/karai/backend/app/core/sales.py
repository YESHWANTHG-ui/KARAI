"""Order verification, approval/invoicing, dispatch. Stock leaves ONLY via dispatch."""
from dataclasses import dataclass
from datetime import date
from .ledger import InsufficientStock, Kind, StockLedger
from .gst import Invoice, build_invoice
from .money import D


@dataclass(frozen=True)
class Availability:
    item: str; requested: object; available: object; shortage: object
    ok: bool


def check_availability(ledger: StockLedger, item, qty) -> Availability:
    qty, avail = D(qty), ledger.on_hand(item)
    short = max(qty - avail, D(0))
    return Availability(item, qty, avail, short, short == 0)


def approve_and_invoice(ledger, order_lines, customer, customer_state, number, d: date,
                        seller_state="Tamil Nadu", rate_bp=500, hsn="19059090") -> Invoice:
    """order_lines: (product, qty, price_paise). Raises InsufficientStock -> no invoice exists."""
    for product, qty, _ in order_lines:
        a = check_availability(ledger, product, qty)
        if not a.ok:
            raise InsufficientStock(product, a.available, a.requested)
    return build_invoice(number() if callable(number) else number, d, customer, customer_state, seller_state,
                         [(p, hsn, q, pr) for p, q, pr in order_lines], rate_bp)


def dispatch(ledger: StockLedger, invoice: Invoice):
    with ledger.transaction():
        for l in invoice.lines:
            ledger.post(l.product, Kind.SALE, l.qty, "invoice", invoice.number, note="Dispatch")


def preview_tax(customer_state, taxable_paise, seller_state="Tamil Nadu", rate_bp=500):
    from .gst import gst_split
    return gst_split(taxable_paise, rate_bp, customer_state.lower() == seller_state.lower())
