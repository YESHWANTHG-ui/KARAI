from datetime import date
from .gst import Invoice


def record_payment(invoice: Invoice, amount_paise: int, ref: str):
    if invoice.status == "CANCELLED":
        raise ValueError("cannot pay a cancelled invoice")
    if amount_paise <= 0 or amount_paise > invoice.outstanding:
        raise ValueError("payment must be positive and not exceed outstanding")
    invoice.payments.append((ref, amount_paise))


def allocate_fifo(invoices: list, amount_paise: int, ref: str) -> list:
    """Allocate one customer payment to oldest invoices first. Returns [(invoice_no, paise)]."""
    out, left = [], amount_paise
    for inv in sorted(invoices, key=lambda i: i.date):
        if left <= 0:
            break
        part = min(left, inv.outstanding)
        if part > 0:
            record_payment(inv, part, ref); out.append((inv.number, part)); left -= part
    if left:
        raise ValueError("payment exceeds total outstanding")
    return out


def ageing(invoices: list, as_of: date) -> dict:
    b = {"0-30": 0, "31-60": 0, "61-90": 0, "90+": 0}
    for i in invoices:
        if i.outstanding <= 0:
            continue
        d = (as_of - i.date).days
        b["0-30" if d <= 30 else "31-60" if d <= 60 else "61-90" if d <= 90 else "90+"] += i.outstanding
    return b
