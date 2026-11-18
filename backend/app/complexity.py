"""The complexity-tier vocabulary, in one place.

A Scope Item carries three hour figures — the source columns "Level 1 Hours",
"Level 2 Hours" and "Level 3 Hours" — and an estimate line records which of them
it is using in `estimate.estimate_line.selected_complexity` (1, 2 or 3). Those
are COMPLEXITY TIERS.

They are not the Capability Catalogue's levels. In the catalogue L1 is a
capability, L2 a sub-capability, L3 a platform and L4 a feature area, and those
letters are all over the same screens: the Capability rail, the trace panel's
justification line, the legal-set picker. Writing a tier as "L1" put two
different meanings on one word in one view — a card said "L3 40" beside a rail
that said L3 was a platform.

So the tiers are read as Low, Medium and High wherever a person sees them, and
the numbers stay where they belong: in the database. Low / Medium / High is what
`estimate.estimate_revision.overall_complexity` has always used, so the two
complexity words on the screen now agree.

The source column names ("Level 1 Hours") are still shown verbatim where the
point is the source row itself — the trace panel's "From the GSIM" block — with
the tier named alongside so neither reading is guessed at.
"""

TIER_LABELS: dict[int, str] = {1: "Low", 2: "Medium", 3: "High"}

DEFAULT_TIER = 2

# What a Scope Definition Worksheet may put in its "Level" column. Estimators
# write the words they see in the application, so the words must be understood:
# before this, "High" parsed as a number, failed, and silently became Medium.
_TIER_WORDS: dict[str, int] = {
    "low": 1, "l1": 1, "level 1": 1, "tier 1": 1, "simple": 1,
    "medium": 2, "moderate": 2, "med": 2, "l2": 2, "level 2": 2, "tier 2": 2,
    "high": 3, "complex": 3, "l3": 3, "level 3": 3, "tier 3": 3,
}


def tier_label(tier: int | None) -> str:
    """The word for a stored tier; anything unexpected reads as itself."""
    return TIER_LABELS.get(tier, str(tier))


def tier_from_cell(value) -> int | None:
    """Read a worksheet's Level cell as a tier, by number or by word, or None when the cell is
    blank or says nothing this can recognise.

    It used to fall back to Medium, as the prototype's parseSDW did. A blank Level is no longer
    turned into Medium (PLAN.md §52.5): the import keeps the row and marks it incomplete, and the
    estimator chooses. A cell that says "High" means High; a cell that says nothing means nothing.
    """
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    word = _TIER_WORDS.get(text)
    if word is not None:
        return word
    try:
        number = round(float(text))
    except (TypeError, ValueError):
        return None
    if number == 0:
        return None
    return min(3, max(1, number))
