"""Unit conversion within a dimension. Base: g, ml, pcs. 1 carton = 20 packets."""
import math
from decimal import Decimal
from .money import D

_F = {"kg": ("mass", Decimal(1000)), "g": ("mass", Decimal(1)),
      "l": ("volume", Decimal(1000)), "ml": ("volume", Decimal(1)),
      "pcs": ("count", Decimal(1)), "packet": ("pack", Decimal(1)),
      "carton": ("carton", Decimal(1))}
PACKETS_PER_CARTON = 20


def convert(qty, frm: str, to: str) -> Decimal:
    (d1, f1), (d2, f2) = _F[frm], _F[to]
    if d1 != d2:
        raise ValueError(f"cannot convert {frm} to {to}")
    return D(qty) * f1 / f2


def cartons_for(packets) -> int:
    return math.ceil(D(packets) / PACKETS_PER_CARTON)
