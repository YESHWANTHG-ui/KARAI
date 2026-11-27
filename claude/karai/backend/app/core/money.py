"""Money = integer paise. Quantities / unit costs = Decimal. Never float."""
from decimal import Decimal, ROUND_HALF_UP, getcontext

getcontext().prec = 28
ZERO = Decimal(0)


def D(x) -> Decimal:
    if isinstance(x, float):
        raise TypeError("floating point is not allowed in KARAI calculations")
    return x if isinstance(x, Decimal) else Decimal(str(x))


def round_paise(p) -> int:
    return int(D(p).quantize(Decimal(1), ROUND_HALF_UP))


def to_paise(rupees) -> int:
    return round_paise(D(rupees) * 100)


def fmt_inr(paise: int) -> str:
    sign, p = ("-" if paise < 0 else ""), abs(paise)
    rupees, ps = divmod(p, 100)
    s = str(rupees)
    if len(s) > 3:
        head, tail, groups = s[:-3], s[-3:], []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups + [tail])
    return f"{sign}₹{s}.{ps:02d}"
