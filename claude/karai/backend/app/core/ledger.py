"""Append-only, source-referenced stock ledger with moving weighted-average valuation.

Closing = Opening + Receipts (+ production output) - Issues - Damage - Sales + Adjustments.
Balances are DERIVED from movements; they are never overwritten.
"""
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from .money import D, ZERO, round_paise


class Kind(str, Enum):
    OPENING = "OPENING"; RECEIPT = "RECEIPT"; PRODUCTION_OUT = "PRODUCTION_OUT"
    ADJUSTMENT_IN = "ADJUSTMENT_IN"; ISSUE = "ISSUE"; DAMAGE = "DAMAGE"
    SALE = "SALE"; ADJUSTMENT_OUT = "ADJUSTMENT_OUT"; REVALUE = "REVALUE"


INFLOW = {Kind.OPENING, Kind.RECEIPT, Kind.PRODUCTION_OUT, Kind.ADJUSTMENT_IN}
OUTFLOW = {Kind.ISSUE, Kind.DAMAGE, Kind.SALE, Kind.ADJUSTMENT_OUT}


class InsufficientStock(Exception):
    def __init__(self, item, available, requested):
        self.item, self.available, self.requested = item, D(available), D(requested)
        self.shortage = self.requested - self.available
        super().__init__(f"{item}: need {self.requested}, available {self.available}, short {self.shortage}")


@dataclass(frozen=True)
class Movement:
    seq: int; item: str; kind: Kind
    qty_delta: Decimal; unit_cost: Decimal; value_delta: Decimal
    qty_after: Decimal; source_type: str; source_id: str; note: str = ""


class StockLedger:
    def __init__(self):
        self._moves: list[Movement] = []
        self._qty: dict[str, Decimal] = defaultdict(Decimal)
        self._val: dict[str, Decimal] = defaultdict(Decimal)

    @property
    def movements(self) -> tuple:
        return tuple(self._moves)

    def on_hand(self, item) -> Decimal:
        return self._qty[item]

    def value_paise(self, item) -> Decimal:
        return self._val[item]

    def avg_cost(self, item) -> Decimal:
        q = self._qty[item]
        return self._val[item] / q if q else ZERO

    @contextmanager
    def transaction(self):
        snap = (list(self._moves), dict(self._qty), dict(self._val))
        try:
            yield
        except Exception:
            self._moves = snap[0]
            self._qty = defaultdict(Decimal, snap[1]); self._val = defaultdict(Decimal, snap[2])
            raise

    def post(self, item, kind: Kind, qty, source_type, source_id, unit_cost_paise=None, note="") -> Movement:
        qty = D(qty)
        if qty <= 0:
            raise ValueError("movement quantity must be positive")
        if not source_type or not source_id:
            raise ValueError("every stock movement needs a source document")
        on_hand, value = self._qty[item], self._val[item]
        if kind in INFLOW:
            if unit_cost_paise is None:
                raise ValueError("inflow needs a unit cost")
            unit = D(unit_cost_paise); dq, dv = qty, qty * unit
        elif kind in OUTFLOW:
            if qty > on_hand:
                raise InsufficientStock(item, on_hand, qty)   # negative stock is impossible
            unit = value / on_hand
            dq, dv = -qty, (-value if qty == on_hand else -(qty * unit))
        else:
            raise ValueError("use revalue() for value-only entries")
        self._qty[item] += dq; self._val[item] += dv
        m = Movement(len(self._moves) + 1, item, kind, dq, unit, dv, self._qty[item], source_type, source_id, note)
        self._moves.append(m)
        return m

    def revalue(self, item, delta_paise, source_type, source_id, note="") -> Movement:
        """Value-only entry (e.g. labour/power absorbed into finished goods)."""
        dv = D(delta_paise)
        self._val[item] += dv
        m = Movement(len(self._moves) + 1, item, Kind.REVALUE, ZERO, ZERO, dv,
                     self._qty[item], source_type, source_id, note)
        self._moves.append(m)
        return m

    def summary(self, item) -> dict:
        t = defaultdict(Decimal)
        for m in self._moves:
            if m.item == item and m.kind != Kind.REVALUE:
                t[m.kind] += abs(m.qty_delta)
        closing = (t[Kind.OPENING] + t[Kind.RECEIPT] + t[Kind.PRODUCTION_OUT] + t[Kind.ADJUSTMENT_IN]
                   - t[Kind.ISSUE] - t[Kind.DAMAGE] - t[Kind.SALE] - t[Kind.ADJUSTMENT_OUT])
        assert closing == self._qty[item], f"ledger does not reconcile for {item}"
        return {"item": item, "opening": t[Kind.OPENING], "receipts": t[Kind.RECEIPT],
                "production_out": t[Kind.PRODUCTION_OUT], "issues": t[Kind.ISSUE],
                "damage": t[Kind.DAMAGE], "sales": t[Kind.SALE],
                "adjustments": t[Kind.ADJUSTMENT_IN] - t[Kind.ADJUSTMENT_OUT],
                "closing": closing, "value_paise": round_paise(self._val[item])}
