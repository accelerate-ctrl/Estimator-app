"""The fact record of a run (document 11 §11; PLAN.md §52.8).

For every derived value and every staffing row the engine records which rule applied, which
branch of it was taken, the parameters it read (with the value read), the numbers it worked from
and the lines involved. The description on Results is built from this record only, by fixed
templates in the application; the engine writes no sentences.

    {"derived": [entry, …], "rows": [entry, …], "absent": [entry, …]}

    entry = {"key":    the derived value's name (build_hours, size, role_tier, builders, sprints,
                       phase:<key> for the eight phases, total_weeks, contingency) or the row's row_key,
             "rule":   the section of document 11 that states the rule,
             "branch": the branch of that rule that applied,
             "params": {dotted parameter path: the value read from the rule set},
             "inputs": {name: number} — the figures the rule worked from and what it gave,
             "lines":  [line id, …] — the lines summed into a derived value, or the row's drivers}

The record is plain JSON: numbers are int or float, never Decimal. "rows" holds one entry for
each row of the result, in the result's order, and none for a row that was not staffed. "absent"
holds one entry for each role the rules could have staffed on this scope and did not, keyed as its
row would have been, its branch saying why: `qa` (`role_tier_low`), `pc` or `td` (`no_hours_at_this_tier`),
`sa|<platform>` (`below_minimum`, `mulesoft`), `damule` (`consultant_only`).
"""
from decimal import Decimal


def number(x):
    """A figure as JSON holds it: an int when whole, else a float; None stays None."""
    if x is None or isinstance(x, (bool, int, float)):
        return x
    value = Decimal(x)
    return int(value) if value == value.to_integral_value() else float(value)


class Facts:
    def __init__(self, params: dict):
        self._params = params
        self._derived: list[dict] = []
        self._rows: dict[str, dict] = {}
        self._absent: list[dict] = []

    def _read(self, paths) -> dict:
        out = {}
        for path in paths:
            node = self._params
            for part in path.split("."):
                node = node[part]
            out[path] = node
        return out

    def _entry(self, key, rule, branch, paths, inputs, lines) -> dict:
        return {"key": key, "rule": rule, "branch": branch, "params": self._read(paths),
                "inputs": {name: number(value) for name, value in inputs.items()},
                "lines": [getattr(ln, "id", ln) for ln in lines]}

    def derive(self, key, rule, branch, paths=(), inputs=None, lines=()):
        self._derived.append(self._entry(key, rule, branch, paths, inputs or {}, lines))

    def row(self, row_key, rule, branch, paths=(), inputs=None):
        """The facts of a row the rules produced. Its lines are filled in from the row's drivers
        when the record is assembled, so the two can never disagree."""
        self._rows[row_key] = self._entry(row_key, rule, branch, paths, inputs or {}, ())

    def absent(self, key, rule, branch, paths=(), inputs=None, lines=()):
        """A row the rules could have staffed and did not, with why: the branch that left it out."""
        self._absent.append(self._entry(key, rule, branch, paths, inputs or {}, lines))

    def amend(self, key, inputs: dict):
        """Further inputs on a derived value already recorded (a timeline adjustment, PLAN.md §72.3)."""
        for entry in self._derived:
            if entry["key"] == key:
                entry["inputs"] = {**entry["inputs"], **{name: number(value) for name, value in inputs.items()}}

    def record(self, rows) -> dict:
        out = []
        for r in rows:
            entry = dict(self._rows[r.row_key])
            entry["lines"] = [ln.id for ln in r.drivers]
            entry["inputs"] = {**entry["inputs"], "hours": number(r.hours), "headcount": r.headcount}
            # the role staffed from scoped hours (Change Management): the scoped hours its rounded or capped weekly
            # figure leaves unstaffed, 0 when it staffs them all or more
            if r.row_key == "cm":
                asked = Decimal(str(entry["inputs"]["scoped_hours"])) * Decimal(str(entry["inputs"].get("pct", 1)))
                entry["inputs"]["scoped_hours_not_staffed"] = number(max(asked - r.hours, Decimal(0)))
            out.append(entry)
        return {"derived": list(self._derived), "rows": out, "absent": list(self._absent)}
