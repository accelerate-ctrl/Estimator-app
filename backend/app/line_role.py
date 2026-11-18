"""The role a line counts as (PLAN.md §53.9 answer 12; migration 0028).

A library line keeps the library's role in its snapshot (`snap_role`, never rewritten). The estimator may choose
another role for it on the estimate (`chosen_role`). Every calculation, gate, check, description, export and the
connector read the role in effect, which is the chosen role when there is one and the snapshot's otherwise. This
module is the one place that says so, for Python (`role_in_effect`) and for SQL (`SQL`).
"""

SQL = "coalesce(l.chosen_role, l.snap_role)"


def role_in_effect(line) -> str | None:
    return line.get("chosen_role") or line.get("snap_role")
