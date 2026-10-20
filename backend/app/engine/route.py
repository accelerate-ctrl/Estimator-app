"""Step B: routing, one rule per line, evaluated in order (document 11 §4).

| condition                                       | route                       | workbook                     |
| hours ≤ 0                                       | none                        | contributes nothing          |
| role = P36 Developer                            | lane:<platform>|developer   | Calc C37 = Lbl_Dev, E37      |
| role = P37 Consultant                           | lane:<platform>|consultant  | Calc C38 = Lbl_Cons          |
| role = P38 Change Management Consultant         | pool:cm                     | Calc B9                      |
| role = P39 Data Architect, any platform         | pool:da                     | Calc B10 (row 88)            |
| role ∈ staffing.solutionArchitectScopeLabels    | pool:sa|<platform>          | decision D12, not in the workbook |
| otherwise                                       | excluded                    | Calc B11 unmapped            |
"""
from dataclasses import dataclass
from decimal import Decimal

from .normalise import canon, key

ROUTE_NONE = "none"
ROUTE_EXCLUDED = "excluded"
POOL_CM = "pool:cm"
POOL_DA = "pool:da"
KIND_DEVELOPER = "developer"
KIND_CONSULTANT = "consultant"


@dataclass
class RoutedLine:
    id: object
    line_no: int
    platform: str            # as written on the line
    role: str                # as written on the line
    hours: Decimal
    normalized_platform: str
    route: str

    @property
    def lane_kind(self):
        return self.route.rsplit("|", 1)[1] if self.route.startswith("lane:") else None

    @property
    def is_lane(self) -> bool:
        return self.route.startswith("lane:")

    @property
    def is_routed(self) -> bool:
        return self.route not in (ROUTE_NONE, ROUTE_EXCLUDED)


def route_lines(lines, params: dict) -> list[RoutedLine]:
    labels = {name: key(label) for name, label in params["scopeRoleLabels"].items()}          # P36–P39
    sa_labels = {key(label) for label in params["staffing"]["solutionArchitectScopeLabels"]}
    out = []
    for ln in lines:
        hours = Decimal(str(ln["hours"]))
        platform = canon(ln["platform"], params)
        rk = key(ln["role"])
        if hours <= 0:
            route = ROUTE_NONE
        elif rk == labels["developer"]:
            route = f"lane:{platform}|{KIND_DEVELOPER}"
        elif rk == labels["consultant"]:
            route = f"lane:{platform}|{KIND_CONSULTANT}"
        elif rk == labels["changeManagement"]:
            route = POOL_CM
        elif rk == labels["dataArchitect"]:
            route = POOL_DA
        elif rk in sa_labels:
            route = f"pool:sa|{platform}"
        else:
            route = ROUTE_EXCLUDED
        out.append(RoutedLine(ln["id"], int(ln["line_no"]), ln["platform"], ln["role"], hours, platform, route))
    return out
