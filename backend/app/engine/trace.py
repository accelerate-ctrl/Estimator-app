"""Step H: traceability (decision D15, document 11 §10).

For each row, the driver lines with hours > 0 share the row's hours, revenue and cost in
proportion to their hours; when the drivers carry 0 hours in total each of the n drivers takes
1/n (refinement 1 §3). Each share is quantised to 6 dp half up and the residual goes to the driver
with the most hours (ties: the lowest line_no), so that for every run Σ line staffed hours =
staffed hours, Σ line revenue = revenue and Σ line cost = Σ row cost, exactly.
"""
from decimal import Decimal, ROUND_HALF_UP

from .timeline import ZERO

MICRO = Decimal("0.000001")


def q6(x: Decimal) -> Decimal:
    return x.quantize(MICRO, rounding=ROUND_HALF_UP)


def trace(rows, routed) -> dict:
    alloc = {ln.id: {"staffed_hours": ZERO, "revenue": ZERO, "cost": ZERO} for ln in routed}
    for row in rows:
        drivers = [ln for ln in row.drivers if ln.hours > 0] or list(row.drivers)
        if not drivers:
            continue
        base = sum((ln.hours for ln in drivers), ZERO)
        n = Decimal(len(drivers))
        weights = {ln.id: (ln.hours / base if base > 0 else Decimal(1) / n) for ln in drivers}
        top = max(drivers, key=lambda ln: (ln.hours, -ln.line_no))
        for amount, field in ((row.hours, "staffed_hours"), (row.revenue, "revenue"), (row.cost, "cost")):
            shares = [(ln, q6(amount * weights[ln.id])) for ln in drivers]
            residual = amount - sum((s for _, s in shares), ZERO)
            for ln, share in shares:
                alloc[ln.id][field] += share + (residual if ln is top else ZERO)
    return alloc
