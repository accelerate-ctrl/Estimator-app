"""Steps E, F and G: the staffing rows as weekly segments, their weeks, order and rates, and the
totals (document 11 §7, §8, §9). Every row is a list of segments (fromWeek, toWeek, hoursPerWeek);
a week's hours are the sum of the segments covering it (Matrix!D6 formula).
"""
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

from .route import KIND_DEVELOPER, KIND_CONSULTANT, POOL_CM, POOL_DA
from .timeline import ZERO, band, round_half_up, ceil, floor, tier, whole, COMPLEXITIES

ROLE_ORDER = ("principal", "technicalDirector", "projectManager", "businessAnalyst", "solutionArchitect",
              "build", "offshoreQa", "dataArchitectMulesoft", "dataArchitectAssessment", "changeManagement")
TYPE_FT = "Build, full-time"
TYPE_PT = "Build, part-time"
TYPE_SHARE = "Share of build hours"
TYPE_SCOPED = "Scoped hours"
TYPE_SCOPED_EVEN = "Scoped hours, spread evenly"         # Calc O87 (refinement 1 §4)
TYPE_FIXED = "Fixed weekly"
PLATFORM_ALL = "All"
PLATFORM_ASSESSMENT = "Migration Assessment"
CENT = Decimal("0.01")


@dataclass
class Row:
    row_key: str
    role_key: str
    staffing_role: str
    platform_scope: str
    row_type: str
    headcount: int
    segments: list                      # [(from_week, to_week, hours_per_week)]
    drivers: list                       # RoutedLine, in line order (D15)
    seq: int = 0
    weekly: list = field(default_factory=list)
    hours: Decimal = ZERO
    priced_as: str = ""
    bill_rate: Decimal = ZERO
    revenue: Decimal = ZERO
    cost_rate: Decimal = ZERO
    cost: Decimal = ZERO


@dataclass
class LaneStaffing:
    lane: object
    resource: str
    ft: int
    ft_rate: Decimal
    remainder: Decimal
    p_rate: Decimal
    p_weeks: int
    ft_tail: Decimal
    p_tail: Decimal
    allocated: Decimal
    variance: Decimal

    @property
    def weekly_load(self) -> Decimal:
        """The hours this lane staffs on its build rows in the first Build week, when every builder
        is on: Calc F37 × G37 + I37 (PLAN.md §52.3, the weekly build load of one lane)."""
        return Decimal(self.ft) * self.ft_rate + self.p_rate


def q2(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def lane_staffing(lane, build_weeks: int, deal: dict, params: dict) -> LaneStaffing:
    """Calc row 37 (one lane): F37..N37, rule S1."""
    loc = params["locationMap"][deal["location"]]
    resource = loc["developerLane"] if lane.kind == KIND_DEVELOPER else loc["consultantLane"]       # D37 / D38
    hrs_per_fte = Decimal(str(params["time"]["hoursPerFteWeek"]))                                   # P1
    sprint_len = whole(params["time"]["sprintLengthWeeks"])                                         # P2
    tail_pct = Decimal(str(params["buildRoles"]["postBuildPct"]))                                   # P6
    bw = Decimal(build_weeks)
    ft = floor(lane.hours / (hrs_per_fte * bw)) if build_weeks > 0 else 0                           # F37
    ft_rate = hrs_per_fte if ft > 0 else ZERO                                                       # G37
    rem = lane.hours - Decimal(ft) * ft_rate * bw                                                   # H37
    p_rate = band(rem / bw, params) if (rem > 0 and build_weeks > 0) else ZERO                      # I37
    p_weeks = min(build_weeks, max(1, int(round_half_up(rem / p_rate)))) if p_rate > 0 else 0      # J37
    ft_tail = band(ft_rate * tail_pct, params) if (ft > 0 and tail_pct > 0) else ZERO              # K37 (per person)
    in_final_sprint = p_weeks >= build_weeks - sprint_len + 1
    p_tail = band(p_rate * tail_pct, params) if (p_rate > 0 and tail_pct > 0 and in_final_sprint) else ZERO   # L37
    allocated = Decimal(ft) * ft_rate * bw + p_rate * Decimal(p_weeks)                             # M37
    return LaneStaffing(lane, resource, ft, ft_rate, rem, p_rate, p_weeks, ft_tail, p_tail, allocated, allocated - lane.hours)   # N37


def build_rows(staffing: LaneStaffing, build_start: int, build_end: int, total_weeks: int) -> list[Row]:
    """Calc rows 53 and 54: the full-time row and the part-time row of one lane (document 11 §7.1)."""
    lane = staffing.lane
    rows = []
    if staffing.ft > 0:
        hc = Decimal(staffing.ft)
        rows.append(Row(f"lane:{lane.platform}|{lane.kind}|ft", "build", staffing.resource, lane.platform, TYPE_FT, staffing.ft,
                        [(build_start, build_end, hc * staffing.ft_rate),                          # G53..I53
                         (build_end + 1, total_weeks, hc * staffing.ft_tail)],                     # J53..L53
                        list(lane.lines)))
    if staffing.p_rate > 0:
        scope = f"{lane.platform} (additional)" if staffing.ft > 0 else lane.platform             # B54
        rows.append(Row(f"lane:{lane.platform}|{lane.kind}|pt", "build", staffing.resource, scope, TYPE_PT, 1,
                        [(build_start, build_start + staffing.p_weeks - 1, staffing.p_rate),       # G54..I54
                         (build_end + 1, total_weeks, staffing.p_tail)],                           # J54..L54
                        list(lane.lines)))
    return rows


def nearest_band(x: Decimal, bands: list) -> Decimal:
    """The value of `ratioRoles.bands` nearest to x, a tie going up (PLAN.md §52.3; document 11 §2).
    `bands` is ascending. Walking it upwards and accepting an equal distance moves a tie to the
    higher band; below the lowest band the answer is the lowest, above the highest the highest."""
    best = bands[0]
    for b in bands:
        if abs(x - b) <= abs(x - best):
            best = b
    return best


def shared_weekly(role, platform, load: Decimal, pct: Decimal, span_from: int, span_to: int, drivers, bands: list, checks=None) -> Decimal:
    """The weekly hours of a shared role (document 11 §7.2; PLAN.md §52.3): the nearest band of
    pct × the weekly build load of its base, or 0 when it is not staffed (no load, a share of 0,
    or a span of no weeks). RATIO_CAPPED when pct × load is above the highest band: the share asks
    for more than the one person the rule staffs, and the role is held at that band."""
    if load <= 0 or pct <= 0 or span_to - span_from + 1 <= 0:
        return ZERO
    raw = pct * load
    if checks is not None and raw > bands[-1]:
        checks.add("RATIO_CAPPED", f"{role} ({platform}): {raw} h/wk is above the highest weekly value {bands[-1]} and is held there",
                   [ln.id for ln in drivers])
    return nearest_band(raw, bands)


def spread_row(row_key, role_key, role, platform, hours: Decimal, pct: Decimal, span_from: int, span_to: int,
               drivers, params: dict, row_type=TYPE_SCOPED_EVEN, checks=None):
    """Calc row 87, Change Management: weekly = Band(pct × scoped hours / span) over the span, provided
    hours > 0, span > 0 and pct > 0 (document 11 §7.2). It is not a shared role: it keeps the
    workbook's formula and the workbook's Band. RATIO_CAPPED when pct × hours / span > P5."""
    span = Decimal(span_to - span_from + 1)
    if hours <= 0 or span <= 0 or pct <= 0:
        return None
    raw = pct * hours / span
    if checks is not None and raw > Decimal(str(params["rounding"]["max"])):
        checks.add("RATIO_CAPPED", f"{role} ({platform}): {raw} h/wk exceeds the {params['rounding']['max']} h/wk maximum and is capped",
                   [ln.id for ln in drivers])
    return Row(row_key, role_key, role, platform, row_type, 1, [(span_from, span_to, band(raw, params))], list(drivers))


def weekly_of(row: Row, total_weeks: int) -> list[Decimal]:
    """Matrix!D6: SegA hrs if the week is in SegA + SegB hrs if the week is in SegB."""
    return [sum((h for (a, b, h) in row.segments if a <= w <= b), ZERO) for w in range(1, total_weeks + 1)]


def price_rows(rows: list[Row], total_weeks: int, params: dict, rates: dict, checks) -> list[Row]:
    """Step F (document 11 §8): weeks, drop rows with 0 hours, order by role key, number, price."""
    kept = []
    for row in rows:
        row.weekly = weekly_of(row, total_weeks)
        row.hours = sum(row.weekly, ZERO)
        if row.hours > 0:
            kept.append(row)
    kept.sort(key=lambda r: ROLE_ORDER.index(r.role_key))                 # stable: creation order within a role key
    missing_bill, missing_cost = [], []
    for seq, row in enumerate(kept, 1):
        row.seq = seq
        row.priced_as = params["staffing"]["pricedAs"].get(row.staffing_role, row.staffing_role)
        rate = rates.get(row.priced_as)
        if rate is None:
            missing_bill.append(row.priced_as)
            missing_cost.append(row.priced_as)
            row.bill_rate = row.cost_rate = ZERO
        else:
            row.bill_rate = Decimal(str(rate["bill"]))
            row.cost_rate = Decimal(str(rate["cost"]))
        # Matrix!BF6 = BD6 × BE6, kept at the cent the way the result stores it (numeric(14,2)): the
        # totals and the line trace are built from the stored figures, so Σ rows = total exactly
        # whatever the rates' and hours' decimals (code review C-1)
        row.revenue = q2(row.hours * row.bill_rate)
        row.cost = q2(row.hours * row.cost_rate)
    if missing_bill:
        roles = sorted(set(missing_bill))
        checks.add("MISSING_RATE", "no bill rate on the rate card for: " + ", ".join(roles), [])
        checks.add("MISSING_COST_RATE", "no cost rate on the rate card for: " + ", ".join(roles), [])
    return kept


def totals_of(rows: list[Row], contingency_pct: Decimal) -> dict:
    """Step G (document 11 §9): Matrix BD44 (hours), BF45 (revenue, the workbook's 'cost'), BF48, BF49."""
    staffed = sum((r.hours for r in rows), ZERO)
    revenue = sum((r.revenue for r in rows), ZERO)
    contingency = q2(revenue * contingency_pct)
    price = q2(revenue * (Decimal(1) + contingency_pct))
    cost = q2(sum((r.cost for r in rows), ZERO))
    # the margins are kept at full precision here (the golden file carries them to 6 dp); the
    # calculation stores them at the column's precision, numeric(6,4) (document 10 §4.4)
    margin = (price - cost) / price if price > 0 else None
    margin_bc = (revenue - cost) / revenue if revenue > 0 else None
    return {"staffed_hours": staffed, "revenue": revenue, "contingency_pct": contingency_pct, "contingency": contingency,
            "revenue_with_contingency": price, "cost": cost, "margin": margin, "margin_before_contingency": margin_bc}
