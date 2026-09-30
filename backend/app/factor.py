"""The estimating factor, read as what it is: a mode, not a label.

Product owner decision 2 (2026-08-28, migration 0008) classified every factor
text two ways — "Fixed Estimate" is FIXED, every other text is PER_UNIT with
the text itself as the unit. A third case is not a classification but an
absence: 13 source items carry no factor at all, and those stay NULL in the
database for ever (CLAUDE.md: a blank source field is never filled). They are
UNDEFINED here, and only here — this module labels, it never writes.

Everything that shows a factor to a person — the workbook, the workspace, the
results screen — reads it through these functions, so the three cases read the
same way everywhere (product owner, 2026-09-30).
"""
from decimal import Decimal

FIXED_TEXT = "Fixed Estimate"

FIXED = "FIXED"
PER_UNIT = "PER_UNIT"
UNDEFINED = "UNDEFINED"


def factor_mode(text: str | None) -> str:
    """FIXED, PER_UNIT or UNDEFINED — the same rule migration 0008 applies to
    gsim.estimating_factor_config, applied to a line's own snapshot so a custom
    line's unit (which need not be in the vocabulary yet) classifies too."""
    if text is None or not str(text).strip():
        return UNDEFINED
    return FIXED if str(text).strip() == FIXED_TEXT else PER_UNIT


def factor_label(text: str | None) -> str:
    """"Fixed estimate", "Per unit — Record Types", or "Undefined".

    The unit is the source text verbatim — "# of actions" stays "# of actions".
    Rewording it would be the application deciding what the source meant."""
    mode = factor_mode(text)
    if mode == FIXED:
        return "Fixed estimate"
    if mode == PER_UNIT:
        return f"Per unit — {str(text).strip()}"
    return "Undefined"


def is_fixed_with_quantity(text: str | None, quantity) -> bool:
    """A Fixed Estimate row counted more than once.

    It resolves like any other row — tier hours × quantity — and is never held
    flat (product owner, 2026-09-30). But a fixed item is by definition the
    whole piece of work, so a quantity above one is either a deliberate "we are
    doing this three times" or a slip, and only a person can say which. This is
    the flag that puts it in front of one."""
    if factor_mode(text) != FIXED or quantity is None:
        return False
    return Decimal(str(quantity)) > 1


REVIEW_FLAG_LABELS = {
    "FIXED_WITH_QUANTITY": "Fixed with quantity",
}
