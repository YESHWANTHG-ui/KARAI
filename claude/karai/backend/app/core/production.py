"""BOM-driven production engine: ledger postings, variances, costing."""
from dataclasses import dataclass, field
from decimal import Decimal
from .money import D, round_paise
from .ledger import Kind, StockLedger

TWO = Decimal("0.01")


@dataclass(frozen=True)
class BomLine:
    item: str
    std_qty: Decimal
    category: str            # 'raw' | 'packaging'


@dataclass(frozen=True)
class Bom:
    product: str
    expected_output: Decimal  # good packets per standard batch
    lines: tuple


@dataclass
class Variance:
    name: str; planned: Decimal; actual: Decimal; pct: Decimal; flagged: bool; category: str


@dataclass
class ProductionResult:
    run_id: str; product: str; good_output: Decimal; expected_output: Decimal
    consumption_cost_paise: int
    variances: list = field(default_factory=list)
    labour_paise: int = 0; gas_power_paise: int = 0
    cost_lines: dict = field(default_factory=dict)

    @property
    def total_cost_paise(self) -> int:
        return self.consumption_cost_paise + self.labour_paise + self.gas_power_paise

    @property
    def cost_per_good_packet_paise(self) -> Decimal:
        return D(self.total_cost_paise) / self.good_output

    @property
    def cost_per_good_packet_rupees(self) -> Decimal:
        return (self.cost_per_good_packet_paise / 100).quantize(TWO)


def variance_pct(actual, planned) -> Decimal:
    planned = D(planned)
    if planned == 0:
        raise ZeroDivisionError("planned quantity is zero")
    return ((D(actual) - planned) / planned * 100).quantize(TWO)


def run_production(ledger: StockLedger, bom: Bom, run_id: str, consumed: dict, good_output,
                   damaged: dict | None = None, batches=1, tolerance_pct=Decimal(3),
                   flag_packaging_variance=False) -> ProductionResult:
    """consumed: item -> qty used for good output. damaged: item -> qty lost (e.g. pouches).
    Actual consumption (for variance) = consumed + damaged. Atomic: all-or-nothing."""
    damaged, good_output, tol = damaged or {}, D(good_output), D(tolerance_pct)
    src = "production_run"
    res = ProductionResult(run_id, bom.product, good_output, bom.expected_output * batches, 0)
    with ledger.transaction():
        cost = Decimal(0)
        for line in bom.lines:
            used, lost = D(consumed.get(line.item, 0)), D(damaged.get(line.item, 0))
            planned, actual = line.std_qty * batches, used + lost
            if used > 0:
                v0 = ledger.value_paise(line.item)
                ledger.post(line.item, Kind.ISSUE, used, src, run_id, note="BOM consumption")
                cost += v0 - ledger.value_paise(line.item)
            if lost > 0:
                v0 = ledger.value_paise(line.item)
                ledger.post(line.item, Kind.DAMAGE, lost, src, run_id, note="Damaged / wasted")
                cost += v0 - ledger.value_paise(line.item)
            pct = variance_pct(actual, planned)
            flagged = abs(pct) > tol and (line.category == "raw" or flag_packaging_variance)
            res.variances.append(Variance(line.item, planned, actual, pct, flagged, line.category))
        res.consumption_cost_paise = round_paise(cost)
        ypct = variance_pct(good_output, res.expected_output)
        res.variances.append(Variance("YIELD", res.expected_output, good_output, ypct, abs(ypct) > tol, "yield"))
        if good_output > 0:
            ledger.post(bom.product, Kind.PRODUCTION_OUT, good_output, src, run_id,
                        unit_cost_paise=cost / good_output, note="Good output at material cost")
    return res


def add_conversion_costs(ledger: StockLedger, res: ProductionResult, labour_paise: int, gas_power_paise: int):
    """Absorb labour + gas/power into finished-goods value (value-only ledger entry)."""
    res.labour_paise, res.gas_power_paise = labour_paise, gas_power_paise
    ledger.revalue(res.product, labour_paise + gas_power_paise, "production_run", res.run_id,
                   "Labour + gas/power absorbed")
    return res
