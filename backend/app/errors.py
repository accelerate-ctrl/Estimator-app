"""Translate database rule violations into named errors (TRD-API-004).

The database enforces the rules (TRD-ARC-004); the API's job is to surface a
violation as the rule in its own words, never as a generic failure. Constraint
names map where PostgreSQL provides them; trigger- and function-raised errors
map by their message text, which the schema writes as the rule itself (UI
brief §6 requires exactly those words to reach the user).
"""
import re

import logging

import psycopg
from fastapi import HTTPException

# constraint name -> (error code, HTTP status, rule text)
CONSTRAINT_RULES = {
    "scope_item_natural_key": (
        "DUPLICATE_COMPOSITE_KEY", 409,
        "A Scope Item with this Platform, Group and Template already exists.",
    ),
    "line_override_needs_reason": (
        "OVERRIDE_NEEDS_REASON", 422,
        "An hours override requires a reason.",
    ),
    "scope_item_hours_monotonic": (
        "HOURS_NOT_MONOTONIC", 422,
        "Complexity hours must rise: Low must not exceed Medium, which must not exceed High.",
    ),
    "capability_release_one_current": (
        "RELEASE_ALREADY_CURRENT", 409,
        "Exactly one catalogue release can be current.",
    ),
    "estimate_revision_estimate_id_revision_no_key": (
        "REVISION_NUMBER_TAKEN", 409,
        "This revision number already exists for the estimate.",
    ),
    "scope_item_candidate_check": (
        "HOURS_NOT_MONOTONIC", 422,
        "Complexity hours must rise: Low must not exceed Medium, which must not exceed High.",
    ),
    "app_user_email_check": (
        "EMAIL_NOT_ZENNIFY", 403,
        "This workspace is restricted to Zennify accounts.",
    ),
    # named FK rules: a violated reference is described as what it means, not
    # as a generic failure about some other operation
    "scope_item_estimating_factor_fkey": (
        "UNKNOWN_ESTIMATING_FACTOR", 422,
        "This estimating factor is not in the governed vocabulary. Publication adds new units automatically; "
        "if you see this, the publication path skipped that step.",
    ),
    "scope_item_role_name_fkey": (
        "UNKNOWN_ROLE", 422,
        "This role is not one of the governed GSIM roles.",
    ),
    "scope_item_candidate_role_name_fkey": (
        "UNKNOWN_ROLE", 422,
        "This role is not one of the governed GSIM roles.",
    ),
    # the direct offering link (migration 0016)
    "offering_link_capability_of_offering": (
        "CAPABILITY_NOT_OF_OFFERING", 422,
        "The capability does not belong to the offering. A productised Scope Item builds one capability of its own offering.",
    ),
    "offering_link_secondary_capability_of_offering": (
        "CAPABILITY_NOT_OF_OFFERING", 422,
        "The capability does not belong to the offering.",
    ),
    "line_resolution_capability_of_offering": (
        "CAPABILITY_NOT_OF_OFFERING", 422,
        "The capability does not belong to the offering.",
    ),
    "offering_link_status_fields": (
        "OFFERING_LINK_SHAPE", 422,
        "A productised decision names an offering and a capability and no gap; a gap decision names a gap cluster and no offering; "
        "an enabling decision names neither.",
    ),
    "line_resolution_override_needs_reason": (
        "OVERRIDE_NEEDS_REASON", 422,
        "An offering override requires a reason.",
    ),
    "estimate_offering_one_lead": (
        "ONE_LEAD_OFFERING", 409,
        "A deal has at most one lead offering.",
    ),
    # the v5.2 re-base (migration 0019)
    "offering_link_ruling_shape": (
        "OFFERING_LINK_RULING_SHAPE", 422,
        "A decision pending a ruling names the ruling; a final decision names none.",
    ),
    "line_resolution_bucket_shape": (
        "LINE_RESOLUTION_SHAPE", 422,
        "A line's hours land in an offering when, and only when, the resolution names one.",
    ),
    "offering_link_secondary_shape": (
        "OFFERING_LINK_SHAPE", 422,
        "A DELIVERS link names the capability it builds; an ENABLES link names none.",
    ),
}

# (pattern in the raised message, error code, HTTP status); the raised message
# itself is returned as the rule text — the schema states the rule there.
MESSAGE_RULES = [
    (r"is not bridged to platform", "L3_NOT_BRIDGED_TO_PLATFORM", 409),
    (r"Cannot approve group bridge", "PLATFORM_BRIDGE_NOT_APPROVED", 409),
    (r"cannot be linked wider than its Group", "ITEM_LINK_WIDENS_GROUP", 409),
    (r"Cannot approve item feature", "GROUP_BRIDGE_NOT_APPROVED", 409),
    (r"only APPROVED candidates publish", "CANDIDATE_NOT_APPROVED", 409),
    (r"Natural key already exists", "DUPLICATE_COMPOSITE_KEY", 409),
    (r"Unknown GSIM platform|No key counter initialised", "PLATFORM_KEY_COUNTER_MISSING", 500),
    # the direct offering link's validator trigger (migration 0016, PLAN.md §31.2.2 S31)
    (r"is not allowed for platform", "OFFERING_NOT_ALLOWED_FOR_PLATFORM", 422),
    (r"disagrees with routing rule", "OFFERING_DISAGREES_WITH_RULE", 422),
    # the v5.2 re-base (migration 0019, PLAN.md §32.3 S47, S49, S50)
    (r"is not in the offering's GTM tech stack", "LINK_OFF_TECH_STACK", 422),
    (r"is retired; a new gap decision names an active cluster", "GAP_CLUSTER_RETIRED", 422),
    (r"PRODUCTISED_SERVICE is the GTM-sold exception", "SERVICE_TYPE_NOT_ALLOWED", 422),
    (r"Rule change refused", "RULE_CHANGE_BREAKS_REFERENCE", 409),
]


def translate_db_error(exc: psycopg.Error) -> HTTPException:
    diag = getattr(exc, "diag", None)
    constraint = getattr(diag, "constraint_name", None)
    message = (getattr(diag, "message_primary", None) or str(exc)).strip()

    if constraint and constraint in CONSTRAINT_RULES:
        code, status, rule = CONSTRAINT_RULES[constraint]
        return HTTPException(status_code=status, detail={"code": code, "rule": rule})

    for pattern, code, status in MESSAGE_RULES:
        if re.search(pattern, message):
            return HTTPException(status_code=status, detail={"code": code, "rule": message})

    # An unmapped foreign-key violation can be either direction: a delete met a
    # row that still points here, or an insert named a row that does not exist.
    # The old text assumed the first and told a person publishing a candidate
    # that something "cannot be removed" (QA 2026-08-28, F2) — the fallback now
    # states the fact without guessing the operation. Named constraints above
    # say the precise rule.
    if isinstance(exc, psycopg.errors.ForeignKeyViolation):
        return HTTPException(status_code=409, detail={
            "code": "REFERENCE_VIOLATION",
            "rule": "This change refers to a row that does not exist, or something still depends on this row. "
                    "Reload and look again."})

    # THE POOL RUNNING DRY IS NOT A RULE VIOLATION. PoolTimeout subclasses
    # psycopg.OperationalError, so without this it fell to the 500 below and
    # told the caller "The change was rejected by the database" — on a read,
    # after a thirty-second wait, blaming the database for a capacity problem
    # and leaving nothing in the logs to say the pool was the cause. It is
    # checked by name so this module keeps no import of psycopg_pool.
    # BOTH of psycopg_pool's overload exceptions, not just the one. PoolTimeout
    # is raised when the wait expires; TooManyRequests when max_waiting is
    # already full. Both subclass psycopg.OperationalError, and naming only the
    # first left the second falling through to the 500 below — the exact
    # message this branch exists to stop ("The change was rejected by the
    # database", on a read, for a capacity problem). Reproduced with a real
    # pool at max_size=1, max_waiting=1 (PLAN.md §25.5).
    if type(exc).__name__ in ("PoolTimeout", "TooManyRequests"):
        logging.getLogger("estimator.db").error(
            "connection pool exhausted: no connection free within the wait. "
            "If this repeats, the pool is too small for the request concurrency.")
        return HTTPException(status_code=503, detail={
            "code": "SERVICE_BUSY",
            "rule": "The service is busy and could not get a database connection. Try again in a moment."})

    # A MISSING GRANT MUST NOT BE SILENT. This returns 403, and the handler in
    # main.py only logs at 500 and above, so a feature that stopped working
    # because roles.sql had not been applied looked exactly like an ordinary
    # role check and left no trace at all — which is how a missing GRANT went
    # unexplained for a fortnight (see infra/scripts/release.sh). The 403 the
    # caller sees is unchanged; what changes is that we can find out why.
    if isinstance(exc, psycopg.errors.InsufficientPrivilege):
        logging.getLogger("estimator.db").error(
            "a database GRANT is missing: %s. This is not a role check in the application — "
            "the database refused the statement. Has db/bootstrap/roles.sql been applied here?",
            str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__)
        return HTTPException(status_code=403, detail={"code": "FORBIDDEN", "rule": "Not permitted."})

    return HTTPException(
        status_code=500,
        detail={"code": "DATABASE_ERROR", "rule": "The change was rejected by the database."},
    )
