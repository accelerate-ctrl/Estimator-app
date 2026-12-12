"""Steps C and D: lanes, pools, size, tier, contingency, builders, sprints and the phases
(document 11 §5, §6).

Arithmetic (document 11 §2): roundHalfUp is Excel ROUND(x,0) for x ≥ 0; ceil is ROUNDUP(x,0);
floor is INT / ROUNDDOWN(x,0). Tier: Low or Small = 1, Medium = 2, High or Large = 3
(Calc B13, B14), expressed as the position in the vocabulary so that no tier number is a
constant in this package.
"""
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

ONE = Decimal(1)
ZERO = Decimal(0)
COMPLEXITIES = ("Low", "Medium", "High")
SIZES = ("Small", "Medium", "Large")
PHASE_KEYS = ("pre", "disc", "s0", "build", "uat", "train", "golive", "post")
PHASE_LABELS = {"pre": "Pre-Kick Off", "disc": "Discovery & Refinement", "s0": "Sprint 0", "build": "Build",
                "uat": "UAT", "train": "Training & Prep", "golive": "Go Live", "post": "Post Go-Live"}


def round_half_up(x: Decimal) -> Decimal:
    return x.quantize(ONE, rounding=ROUND_HALF_UP)


def ceil(x: Decimal) -> int:
    i = int(x)
    return i if x == i else i + 1


def floor(x: Decimal) -> int:
    return int(x)


def whole(x) -> int:
    """A week or sprint setting as the whole number it is. The publish validation refuses a
    fractional one (PLAN.md §52.10 rows 2 and 3); the engine no longer truncates it, so a
    fractional value that reaches it is an error and never a silently shorter phase."""
    value = Decimal(str(x))
    if value != value.to_integral_value():
        raise ValueError(f"{x} is not a whole number of weeks or sprints; the publish validation refuses it")
    return int(value)


def band(x: Decimal, params: dict) -> Decimal:
    """MIN(BandMax, MAX(BandMin, ROUND(x / BandStep, 0) × BandStep)) with P3, P4, P5."""
    step = Decimal(str(params["rounding"]["step"]))
    lo = Decimal(str(params["rounding"]["min"]))
    hi = Decimal(str(params["rounding"]["max"]))
    return min(hi, max(lo, round_half_up(x / step) * step))


def tier(level: str) -> int:
    """Calc B13 / B14: the position of the level in its vocabulary, counted from 1."""
    vocab = COMPLEXITIES if level in COMPLEXITIES else SIZES
    return vocab.index(level) + 1


@dataclass
class Lane:
    platform: str
    kind: str
    hours: Decimal
    lines: list = field(default_factory=list)


@dataclass
class Phase:
    key: str
    label: str
    seq: int
    weeks: int
    start: int | None      # NULL when weeks = 0 (document 10 §4.8)
    end: int | None
    pos_start: int         # the workbook's arithmetic (Calc C21:D28): Build_Start = C24 even when B24 = 0
    pos_end: int


def lanes_of(routed, params: dict) -> list[Lane]:
    """Calc rows 37–48: platforms in first-appearance order, Developer before Consultant, a lane
    only when its hours > 0 (document 11 §5.1). No six-platform limit (G-7P)."""
    platforms: list[str] = []
    for ln in routed:
        if ln.is_lane and ln.normalized_platform not in platforms:
            platforms.append(ln.normalized_platform)
    kinds = ("developer", "consultant")
    lanes = []
    for platform in platforms:
        for kind in kinds:
            members = [ln for ln in routed if ln.route == f"lane:{platform}|{kind}"]
            hours = sum((ln.hours for ln in members), ZERO)
            if hours > 0:
                lanes.append(Lane(platform, kind, hours, members))
    return lanes


def derive_size(total_build: Decimal, params: dict) -> str:
    """Calc B12: Small < P17 ≤ Medium ≤ P18 < Large."""
    if total_build < Decimal(str(params["size"]["smallBelowHours"])):
        return SIZES[0]
    if total_build <= Decimal(str(params["size"]["mediumUpToHours"])):
        return SIZES[1]
    return SIZES[-1]


def builders_and_sprints(largest: Decimal, params: dict) -> tuple[int, int]:
    """Calc B17 and B24: the first ladder rung whose max sprints cover the largest lane (or the
    last rung), then sprints = max(rung min, ceil(largest / (builders × P1 × P2)))."""
    if largest == 0:
        return 0, 0
    cap = Decimal(str(params["time"]["hoursPerFteWeek"])) * Decimal(str(params["time"]["sprintLengthWeeks"]))
    rungs = params["builderLadder"]
    rung = rungs[-1]
    for r in rungs:
        if r["maxSprints"] is None or largest <= Decimal(str(r["builders"])) * cap * Decimal(str(r["maxSprints"])):
            rung = r
            break
    builders = whole(rung["builders"])
    sprints = max(whole(rung["minSprints"]), ceil(largest / (Decimal(builders) * cap)))
    return builders, sprints


def ladder_rung(largest: Decimal, params: dict) -> int:
    """The position (from 1) of the rung `builders_and_sprints` chose, or 0 when there is no lane."""
    if largest == 0:
        return 0
    cap = Decimal(str(params["time"]["hoursPerFteWeek"])) * Decimal(str(params["time"]["sprintLengthWeeks"]))
    rungs = params["builderLadder"]
    for position, r in enumerate(rungs, 1):
        if r["maxSprints"] is None or largest <= Decimal(str(r["builders"])) * cap * Decimal(str(r["maxSprints"])):
            return position
    return len(rungs)


def phases_of(sprints: int, deal: dict, params: dict) -> list[Phase]:
    """Calc B21:D28 — eight contiguous phases from week 1."""
    ph = params["phases"]
    high = deal["complexity"] == COMPLEXITIES[-1]
    build_weeks = sprints * whole(params["time"]["sprintLengthWeeks"])                             # B24
    pre = whole(ph["preKickoffWeeksNewLogoHigh"]) if (deal["newLogo"] and high) else whole(ph["preKickoffWeeks"])  # B21
    disc = max(whole(ph["discoveryMinWeeks"]), sprints >> 1)                                         # B22: floor(sprints / 2)
    s0 = whole(ph["sprint0Weeks"]) if sprints <= whole(ph["sprint0Threshold"]) else whole(ph["sprint0WeeksLarge"])   # B23
    uat = disc + (whole(ph["uatExtraWeeksHigh"]) if high else 0)                                    # B25
    if sprints <= whole(ph["trainingSmallMaxSprints"]):                                              # B26
        train = whole(ph["trainingSmallWeeks"])
    elif sprints > whole(ph["trainingLargeMinSprints"]):
        train = whole(ph["trainingLargeWeeks"])
    else:
        train = whole(ph["trainingMidWeeks"])
    weeks = {"pre": pre, "disc": disc, "s0": s0, "build": build_weeks, "uat": uat, "train": train,
             "golive": whole(ph["goLiveWeeks"]), "post": whole(ph["postGoLiveWeeks"])}
    phases, start = [], 1
    for seq, k in enumerate(PHASE_KEYS, 1):
        w = weeks[k]
        end = start + w - 1                                                                          # Dn = Cn + Bn − 1
        phases.append(Phase(k, PHASE_LABELS[k], seq, w, start if w else None, end if w else None, start, end))
        start = end + 1                                                                              # C(n+1) = Dn + 1
    return phases


def sprints_in(build_weeks: int, params: dict) -> int:
    """The number of sprints a Build of `build_weeks` is cut into, the last one shorter when the weeks
    are not a whole number of sprints (PLAN.md §72.3): ceil(weeks / P2)."""
    return ceil(Decimal(build_weeks) / Decimal(whole(params["time"]["sprintLengthWeeks"]))) if build_weeks > 0 else 0


def adjust(phases: list[Phase], timeline: dict, params: dict) -> list[Phase]:
    """The calculated phases with a timeline adjustment laid over them (PLAN.md §72.3). `timeline` is
    {phase key: {"delta_weeks": n, "delta_sprints": n}}: each figure is the phase's whole difference
    from the calculated timeline, `delta_sprints` (Build only) counted in sprints of P2 weeks. Only an
    adjusted phase changes length; every phase's first and last week are worked out again end to end
    by the arithmetic of `phases_of` (Dn = Cn + Bn − 1; C(n+1) = Dn + 1). No rule is read but P2.
    A difference that takes a phase below zero weeks is an error: the caller refuses it first."""
    sprint_len = whole(params["time"]["sprintLengthWeeks"])
    unknown = [k for k in timeline if k not in PHASE_KEYS]
    if unknown:
        raise ValueError(f"unknown phase in a timeline adjustment: {', '.join(sorted(unknown))}")
    out, start = [], 1
    for p in phases:
        change = timeline.get(p.key) or {}
        by_sprints = whole(change.get("delta_sprints") or 0)
        if by_sprints and p.key != "build":
            raise ValueError(f"sprints can be adjusted on Build only, not on {p.key}")
        w = p.weeks + whole(change.get("delta_weeks") or 0) + by_sprints * sprint_len
        if w < 0:
            raise ValueError(f"a timeline adjustment takes {p.key} below zero weeks")
        end = start + w - 1
        out.append(Phase(p.key, p.label, p.seq, w, start if w else None, end if w else None, start, end))
        start = end + 1
    return out
