"""GST: CGST+SGST for intra-state, IGST for inter-state. Educational prototype only."""
from dataclasses import dataclass, field
from datetime import date
from .money import D, round_paise


def financial_year(d: date) -> str:
    y = d.year if d.month >= 4 else d.year - 1
    return f"{y}-{str(y + 1)[2:]}"


class InvoiceNumberer:
    def __init__(self, prefix="KRI"):
        self.prefix, self._seq = prefix, {}

    def next(self, d: date) -> str:
        fy = financial_year(d)
        self._seq[fy] = self._seq.get(fy, 0) + 1
        return f"{self.prefix}/{fy}/{self._seq[fy]:05d}"


def gst_split(taxable_paise: int, rate_bp: int, intra_state: bool) -> dict:
    tax = round_paise(D(taxable_paise) * rate_bp / 10000)
    if intra_state:
        cgst = tax // 2
        return {"cgst": cgst, "sgst": tax - cgst, "igst": 0}
    return {"cgst": 0, "sgst": 0, "igst": tax}


@dataclass
class InvoiceLine:
    product: str; hsn: str; qty: object; unit_price_paise: int
    taxable: int; cgst: int; sgst: int; igst: int


@dataclass
class Invoice:
    number: str; date: date; customer: str; customer_state: str; seller_state: str
    place_of_supply: str; lines: list; rate_bp: int
    status: str = "POSTED"
    payments: list = field(default_factory=list)   # (ref, paise)

    taxable = property(lambda s: sum(l.taxable for l in s.lines))
    cgst = property(lambda s: sum(l.cgst for l in s.lines))
    sgst = property(lambda s: sum(l.sgst for l in s.lines))
    igst = property(lambda s: sum(l.igst for l in s.lines))
    total = property(lambda s: s.taxable + s.cgst + s.sgst + s.igst)
    paid = property(lambda s: sum(p for _, p in s.payments))
    outstanding = property(lambda s: 0 if s.status == "CANCELLED" else s.total - s.paid)


def build_invoice(number, d, customer, customer_state, seller_state, items, rate_bp=500) -> Invoice:
    """items: (product, hsn, qty, unit_price_paise). Place of supply = customer state."""
    intra = customer_state.strip().lower() == seller_state.strip().lower()
    lines = []
    for product, hsn, qty, price in items:
        taxable = round_paise(D(qty) * price)
        lines.append(InvoiceLine(product, hsn, D(qty), price, taxable, **gst_split(taxable, rate_bp, intra)))
    return Invoice(number, d, customer, customer_state, seller_state, customer_state, lines, rate_bp)
