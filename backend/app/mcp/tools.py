"""The tools the connector offers, and the one way any of them is allowed to run.

EVERY TOOL IS AN HTTP REQUEST TO THIS SAME APPLICATION. Not a database query,
not a direct call into a module function — a real request, dispatched through
the ASGI app in process, carrying a freshly minted session for the person who
authorised the connector. That is a deliberate constraint and it is the whole
security argument for this surface:

  * `require_roles` runs. A tool cannot approve a bridge for someone who is not
    a Reviewer, because the same dependency that refuses them in the interface
    refuses the tool.
  * `record_audit` runs. A decision made through Claude lands in
    audit.audit_event under the person's own address, indistinguishable from
    one made in Capability Mapping Review — which is what makes the ledger
    still answerable to the question "who decided this?".
  * every database trigger, snapshot rule and error translation applies,
    because none of them has been bypassed.

There is therefore no tool that can do anything the person could not do in the
browser, and no way to add one by accident: a tool is a method, a path and a
schema, and the path has to be a route that already exists.

WHAT IS DELIBERATELY NOT EXPOSED. Access administration (roles, users, database
access), permanent deletion of a Scope Item, synchronisation runs, worksheet
imports and file exports. Not because they are dangerous to describe, but
because they are rare, consequential and better done where the person can see
the whole screen. The catalogue is a curated subset of the API, not a
projection of it.

WHAT THE OWNER OPENED ON 2026-09-15 (PLAN.md §19.4). The library: proposing a
Scope Item, importing rows in bulk, reviewing and publishing candidates,
mapping, classifying and retiring an item. Every one of them is the same route
the console uses, ADMIN-gated by that route, and every audit row it writes
carries channel = connector — so the ledger can always say a decision came
through Claude. Rows proposed this way WAIT FOR A PERSON: nothing reaches the
master until someone publishes it.
"""
from dataclasses import dataclass, field
from urllib.parse import quote
import re

from ..modules.data_quality import DQ_VIEWS
from .. import channel
from . import compact

# Digits included deliberately: l3_id, l4_key, l1_key and si_id all carry one,
# and a pattern of [a-z_]+ matched none of them — which left the placeholder
# sitting in the URL and pushed the value into the request body, so every tool
# addressing a catalogue level called the wrong path with the wrong shape and
# came back "no such mapping row".
PATH_PARAM = re.compile(r"\{([a-z0-9_]+)\}")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    method: str
    path: str
    properties: dict = field(default_factory=dict)
    required: tuple = ()
    writes: bool = False
    destructive: bool = False
    # how the connector may shorten this tool's answer for a conversation (app/mcp/compact.py): "revision",
    # "calculation" and "try" take `detail`; "explain" reads one part of the revision's answer. The route
    # is the same and never sees these arguments.
    shape: str = ""

    @property
    def path_params(self) -> list[str]:
        return PATH_PARAM.findall(self.path)

    def schema(self) -> dict:
        properties = dict(self.properties)
        if self.shape in compact.SHAPES:
            properties["detail"] = compact.detail_spec(self.shape)
        if self.writes:
            properties["client"] = channel.CLIENT_SPEC
        return {"type": "object", "properties": properties,
                "required": list(self.required), "additionalProperties": False}

    @property
    def connector_only(self) -> tuple:
        """Arguments the connector itself answers; they are not the route's and are not sent to it."""
        own = ("detail",) if self.shape in compact.SHAPES else ("topics",) if self.shape == "explain" else ()
        return own + (("client",) if self.writes else ())

    def annotations(self) -> dict:
        return {"readOnlyHint": not self.writes,
                "destructiveHint": self.destructive,
                "idempotentHint": self.method in ("GET", "PUT", "DELETE")}

    def nullable(self, name: str) -> bool:
        """Does this property's own schema accept null?

        It matters because dropping every None is right for "I did not supply
        this" and wrong for "set this to nothing": set_scope_item_classification
        declares a null in its enum, and dropping it meant an explicit null
        never reached the body — the route's default happened to do the same
        thing, so the schema and the transport disagreed while the outcome was
        right. A schema that says null is a schema that sends null."""
        spec = self.properties.get(name) or {}
        kind = spec.get("type")
        return kind == "null" or (isinstance(kind, list) and "null" in kind)

    def split(self, args: dict) -> tuple[str, dict, dict | None]:
        """(url, query, body) for these arguments."""
        args = {k: v for k, v in args.items() if v is not None or self.nullable(k)}
        url = self.path
        for name in self.path_params:
            # quoted: Platform and Group names contain spaces ("Financial
            # Services Cloud"), and a raw space in a path is not a path
            url = url.replace("{" + name + "}", quote(str(args.pop(name, "")), safe=""))
        if self.method in ("GET", "DELETE"):
            return url, args, None
        return url, {}, args


# Small reusable schema fragments — written once so the wording a model reads is
# the same wherever the same concept appears.
_STR = {"type": "string"}
_SI = {"type": "string", "description": "Scope Item identifier, e.g. SI-DC-037."}
_STATUS = {"type": "string", "enum": ["PROPOSED", "IN_REVIEW", "APPROVED", "REJECTED", "STALE", "RETIRED"],
           "description": "Filter to one review status."}
_DECISION = {"type": "string", "enum": ["APPROVE", "REJECT"],
             "description": "APPROVE or REJECT. Recorded in the audit log under your address."}
# the routes page; a tool that hides it truncates at the route's default and
# says nothing, on exactly the lists a person decides approvals from
_PAGING = {"limit": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 500},
           "offset": {"type": "integer", "minimum": 0, "default": 0}}
# the two creates were built to be retried (409 ID_TAKEN on a repeat); a
# dispatcher timeout or a client retry duplicates the row without this
# An id the caller mints is a UUID: the routes take nothing else (422 VALIDATION), so the schema says so before
# the call instead of after it (PLAN.md §63, D1).
_IDEMPOTENCY = {"type": "string", "format": "uuid",
                "description": "Optional. A UUID you mint yourself, for example 3f2b8c1e-5a47-4d0b-9c6e-2f1a7b8d9e10, "
                               "so that a retry cannot create a second row. Anything that is not a UUID is refused."}
# the route's list is closed and answers 404 for anything outside it, with no
# 422 for the catalogue walk to catch — so the closed list belongs here too
_DQ_VIEW = {"type": "string", "enum": list(DQ_VIEWS),
            "description": "Which data quality view to page."}

CATALOGUE: tuple[Tool, ...] = (
    # ------------------------------------------------------------- who and what
    Tool("whoami",
         "The signed-in person this connector acts for, and the roles the database currently gives them. "
         "Roles decide which of these tools will succeed, so start here when a call is refused.",
         "GET", "/api/me"),
    Tool("vocabulary",
         "The words a line may use: the library's six role names (a custom line's role is one of them), the "
         "Fixed Estimate behaviour (quantity 1) and the known estimating-factor units. Read it before adding a "
         "custom line rather than guessing a role.",
         "GET", "/api/reference/vocabulary"),
    Tool("legal_binding_set",
         "The sub-capabilities a Scope Item under (Platform, Group) may bind to — the legal set. An item "
         "is never linked wider than its Group, so where the Group has a bridge that bridge IS the set; "
         "a Group nobody has bridged falls back to the Platform's approved L3s. `in_group_default` marks "
         "what 'use group defaults' would fill in. Call this before propose_scope_item or "
         "set_scope_item_mapping.",
         "GET", "/api/capabilities/legal-set",
         {"platform": {"type": "string", "description": "GSIM Platform name, e.g. Data Cloud."},
          "group": {"type": "string", "description": "Scope Item Group name. Omit for the Platform's whole set."}},
         ("platform",)),
    Tool("current_release",
         "The Capability Catalogue release the application is reading — its label and identifier. "
         "Every capability, offering and bridge below belongs to this release.",
         "GET", "/api/reference/release"),

    # ------------------------------------------------------------- scope items
    Tool("search_scope_items",
         "Search the Global Scope Item Master (387 items). Filter by ONE rail only: platform/group, "
         "or capability (l1/l2), or offering, or delivery_service. Combining rails is refused, because "
         "the three rails are different questions and an item can answer them differently. "
         "`q` matches words in the template name and description, not an identifier. Only APPROVED linkage "
         "feeds the capability and offering filters. An item this does not return does not exist: never invent "
         "one or its hours. In a conversation pass detail='summary': one row per "
         "item (id, platform, group, name, role, the three level hours, estimating factor, primary offering); "
         "the full answer carries every item's description and assumptions and is some 95 KB for forty items.",
         "GET", "/api/scope-items",
         {"platform": _STR, "group": _STR, "l1": {"type": "string", "description": "L1 capability key."},
          "l2": {"type": "string", "description": "L2 sub-capability id, e.g. P4C1.4.2."},
          "offering": {"type": "string", "description": "Productised Offering id."},
          "delivery_service": {"type": "boolean", "description": "Only items classified as delivery/service activities."},
          "q": {"type": "string", "description": "Free text over template name and description."},
          "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50},
          "offset": {"type": "integer", "minimum": 0, "default": 0}}, shape="items"),
    Tool("get_scope_item",
         "One Scope Item with all 13 supplied fields. Blank Assumptions, Estimating Factor, Scoping "
         "Guidance or Scoping Questions are blank in the source workbook and are never filled in.",
         "GET", "/api/scope-items/{si_id}", {"si_id": _SI}, ("si_id",)),
    Tool("scope_item_capabilities",
         "The capability trace for one item: its L4 features and the L2, L1 and L3 they roll up to, "
         "with the evidence each link rests on.",
         "GET", "/api/scope-items/{si_id}/capabilities", {"si_id": _SI}, ("si_id",)),
    Tool("scope_item_offerings",
         "One item's offering decision: whether it is PRODUCTISED (which offering, which capability), "
         "ENABLING (set-up work for the offerings it names), a GAP (estimable, in no offering) or a "
         "DELIVERY_SERVICE (engagement work with its service type, under the deal's lead), with the "
         "rule and confidence behind it and its review state; catalogue_alignment says whether the capability "
         "catalogue's own derivation aligns with the decision yet (ALIGNED, CATALOGUE_TO_ALIGN, CATALOGUE_UNMAPPED). "
         "Only an APPROVED decision reaches the Offering rail.",
         "GET", "/api/scope-items/{si_id}/offerings", {"si_id": _SI}, ("si_id",)),
    Tool("list_platforms",
         "The library's platforms and their Scope Item groups, with item counts: the names search_scope_items "
         "filters by and a custom line's platform must be one of.",
         "GET", "/api/scope-items/platforms"),

    # ------------------------------------------------------------ capabilities
    Tool("list_capabilities",
         "The L1 capabilities of the current catalogue release, with their categories and pillars.",
         "GET", "/api/capabilities/l1"),
    Tool("list_sub_capabilities",
         "The L2 sub-capabilities under one L1 capability.",
         "GET", "/api/capabilities/l1/{l1_key}/l2", {"l1_key": _STR}, ("l1_key",)),
    Tool("scope_items_for_sub_capability",
         "Every Scope Item that reaches one L2 sub-capability, through approved linkage only.",
         "GET", "/api/capabilities/l2/{sub_cap_id}/scope-items",
         {"sub_cap_id": {"type": "string", "description": "e.g. P4C1.4.2"}}, ("sub_cap_id",)),

    # -------------------------------------------------------------- offerings
    Tool("list_offerings",
         "The eight Productised Offerings Zennify sells (GTM Positioning names), with how many Scope Items "
         "each is approved to deliver.",
         "GET", "/api/offerings"),
    Tool("offering_capabilities",
         "The GTM capabilities one offering delivers, with how many Scope Items build each. Data Modernization "
         "has ONE capability; its data products are a separate field — see list_data_product_offerings.",
         "GET", "/api/offerings/{offering_id}/capabilities", {"offering_id": _STR}, ("offering_id",)),
    Tool("list_data_product_offerings",
         "The data-product offerings housed under one offering: Data Modernization (OFF-DMOD) has twenty-one "
         "(OFF-DMOD-D01 … D21), every other offering none. Each with how many Scope Items build it and whether "
         "it is estimable yet. Offering, data-product offering and capability are three separate fields; never "
         "match them by name (Campaign Performance Analytics is both a PCE capability and a DMOD data product).",
         "GET", "/api/offerings/{offering_id}/data-products", {"offering_id": _STR}, ("offering_id",)),
    Tool("scope_items_for_offering",
         "Every Scope Item approved as BUILDING a capability of one Productised Offering — its primary, or one "
         "it also delivers (membership is every DELIVERS link, never the primary alone). With "
         "include_enabling=true the items whose set-up work ENABLES the offering are listed separately.",
         "GET", "/api/offerings/{offering_id}/scope-items",
         {"offering_id": _STR, "include_enabling": {"type": "boolean", "default": False},
          "data_product": {"type": "string", "description": "Narrow Data Modernization to one data-product offering, e.g. OFF-DMOD-D08."}},
         ("offering_id",)),
    Tool("offering_membership",
         "One Scope Item's membership: the offerings it builds a capability of (primary first), the offerings "
         "its set-up work enables, and its decision — productised, enabling, a named gap, or a delivery "
         "service with its type. The same answer as scope_item_offerings, named for the question.",
         "GET", "/api/scope-items/{si_id}/offerings", {"si_id": _SI}, ("si_id",)),
    Tool("preview_offering_link",
         "How a Scope Item with these fields WOULD be linked — the routing rule's offering and the linker's "
         "status and capability — without recording anything. The offering always comes from the rule.",
         "POST", "/api/offerings/preview-link",
         {"platform": _STR, "group": _STR, "template_name": _STR, "description": _STR},
         ("platform", "group", "template_name")),

    # -------------------------------------------------------------- estimates
    # YOURS, AND ONLY YOURS: an estimate is visible to the person who built it
    # (PLAN.md §28). The connector acts as that person, so it lists and opens
    # their estimates and no one else's — Administrator or not. There is no
    # scope parameter because there is nothing else it could be set to.
    Tool("list_estimates",
         "Your estimates — the ones you built. Nobody else's estimates are visible through the connector.",
         "GET", "/api/estimates",
         {"include_archived": {"type": "boolean", "default": False}}),
    Tool("get_estimate",
         "One of your estimates with its revisions. Someone else's estimate is refused.",
         "GET", "/api/estimates/{estimate_id}", {"estimate_id": _STR}, ("estimate_id",)),
    Tool("create_estimate",
         "Create an estimate. It starts with revision 1 in DRAFT, owned by you. The revision's four deal settings "
         "read Medium complexity, Medium risk, not a new logo and Onshore: those are placeholders nobody has chosen "
         "(get_revision says settings_chosen=false), and the first calculate_revision must carry all four. "
         "Pass estimate_id — a UUID you mint yourself (for example 3f2b8c1e-5a47-4d0b-9c6e-2f1a7b8d9e10) — to make the call safe to retry: a second "
         "call with the same id creates nothing and returns the estimate that id already names, UNCHANGED "
         "(the name and client sent the second time are ignored, so compare what comes back). An id that "
         "belongs to someone else is refused as ID_TAKEN.",
         "POST", "/api/estimates",
         {"estimate_name": {"type": "string", "minLength": 1},
          "client_name": _STR, "estimate_id": _IDEMPOTENCY}, ("estimate_name",), writes=True),
    Tool("get_revision",
         "One revision in full: its settings, its lines with their 13-field snapshots, and the last "
         "calculation run with its full estimate (timeline, staffing plan by week, revenue, contingency, margin; "
         "cost only for Administrators and Margin Viewers). A superseded revision "
         "is readable and never editable. In a conversation pass detail='summary': the same figures in a "
         "few KB, without the line snapshots, the hours by week and the long explanation (explain_revision "
         "has that).",
         "GET", "/api/revisions/{revision_id}", {"revision_id": _STR}, ("revision_id",), shape="revision"),
    Tool("explain_revision",
         "Why each figure of a revision's calculated estimate is what it is, in words: the rule that produced "
         "it, what went into it and what would change it. Without topics, the list of topics (build hours, "
         "size, weeks, each staffing row, contingency, price) with each one's value; with topics=[key, ...], "
         "the text and working of those. It reads the stored estimate and changes nothing.",
         "GET", "/api/revisions/{revision_id}",
         {"revision_id": _STR,
          "topics": {"type": "array", "items": {"type": "string"},
                     "description": "Topic keys from this tool's own list. Leave out to get the list."}},
         ("revision_id",), shape="explain"),
    Tool("create_revision",
         "Open a new revision of an estimate, copying the current one. The previous revision becomes "
         "superseded and can no longer be changed.",
         "POST", "/api/estimates/{estimate_id}/revisions", {"estimate_id": _STR}, ("estimate_id",),
         writes=True, destructive=True),
    Tool("set_revision_settings",
         "Store the four deal settings the rules use: complexity, risk (which sets the contingency), new logo and "
         "delivery location. This tool takes all four together. Storing them here is not choosing them for "
         "the first calculation: a revision never calculated still needs calculate_revision to carry all four "
         "(get_revision's settings_chosen says whether that has happened). Overall size is derived from the build "
         "hours when the estimate is calculated and cannot be set.",
         "PUT", "/api/revisions/{revision_id}/settings",
         {"revision_id": _STR,
          "overall_complexity": {"type": "string", "enum": ["Low", "Medium", "High"]},
          "risk_level": {"type": "string", "enum": ["Low", "Medium", "High"]},
          "new_logo": {"type": "boolean"},
          "delivery_location": {"type": "string", "enum": ["Onshore", "Nearshore", "Offshore"]}},
         ("revision_id", "overall_complexity", "risk_level", "new_logo", "delivery_location"),
         writes=True),
    Tool("set_include_contingency",
         "Save whether the estimate is shown with contingency (the \"Include contingency\" tick). It changes what "
         "is shown, never what is calculated: no run is made and none goes stale. My Estimates, the export and "
         "get_revision show the estimate as saved.",
         "PUT", "/api/revisions/{revision_id}/settings",
         {"revision_id": _STR, "include_contingency": {"type": "boolean", "description": "True to show the estimate with contingency."}},
         ("revision_id", "include_contingency"), writes=True),
    Tool("list_staffing_adjustments",
         "The hand adjustments to a revision's staffing plan: each adjusted cell (row_key, week_no, hours) with the "
         "figure the rules gave, and every row that can be adjusted with the rules' hours week by week and the phases' weeks.",
         "GET", "/api/revisions/{revision_id}/staffing-adjustments", {"revision_id": _STR}, ("revision_id",)),
    Tool("set_staffing_adjustment",
         "Adjust the weekly hours of one staffing row the rules produced, by hand: for the whole row (scope=row: every "
         "week the rules staff it), a phase (scope=phase with phase = pre, disc, s0, build, uat, train, golive, post or "
         "after_build), a run of weeks (scope=weeks with from_week and to_week) or one week (scope=week with week_no). "
         "No reason is asked. Setting a week to the rules' own figure removes its adjustment. A row the rules did not "
         "produce is refused (a role cannot be added). The estimate is recalculated at once and returned: hours, revenue, "
         "contingency and margins follow the adjusted plan, and the rules' figures stay in full_estimate.adjustments.",
         "PUT", "/api/revisions/{revision_id}/staffing-adjustments",
         {"revision_id": _STR,
          "row_key": {"type": "string", "description": "The row's key from get_revision or list_staffing_adjustments, e.g. pm, ba, qa, sa|<platform>."},
          "hours": {"type": "number", "minimum": 0, "description": "Hours a week for each week of the scope."},
          "scope": {"type": "string", "enum": ["row", "phase", "weeks", "week"]},
          "phase": {"type": "string", "enum": ["pre", "disc", "s0", "build", "uat", "train", "golive", "post", "after_build"]},
          "from_week": {"type": "integer", "minimum": 1}, "to_week": {"type": "integer", "minimum": 1},
          "week_no": {"type": "integer", "minimum": 1}},
         ("revision_id", "row_key", "hours", "scope"), writes=True),
    Tool("clear_staffing_adjustments",
         "Return adjusted staffing cells to the rules' figures: one week of a row (row_key and week_no), a run of weeks "
         "(row_key, from_week, to_week), a whole row (row_key alone) or every adjustment of the revision (no row_key). "
         "The estimate is recalculated and returned.",
         "DELETE", "/api/revisions/{revision_id}/staffing-adjustments",
         {"revision_id": _STR, "row_key": {"type": "string"}, "week_no": {"type": "integer", "minimum": 1},
          "from_week": {"type": "integer", "minimum": 1}, "to_week": {"type": "integer", "minimum": 1}},
         ("revision_id",), writes=True),
    Tool("try_revision_settings",
         "Try changes: the full estimate the revision's lines would give with other deal settings, beside the "
         "calculated one, with the difference per staffed row and on the totals. Send only the settings to vary; "
         "any left out are the revision's own (note the names: complexity, risk, new_logo, location). Nothing is "
         "written or recorded; apply it with set_revision_settings and calculate_revision. It varies the deal "
         "settings only: the effect of changing a line is not known until the line is changed and the revision "
         "calculated. In a conversation pass detail='summary'.",
         "POST", "/api/revisions/{revision_id}/try",
         {"revision_id": _STR,
          "complexity": {"type": "string", "enum": ["Low", "Medium", "High"], "description": "Overall complexity to try."},
          "risk": {"type": "string", "enum": ["Low", "Medium", "High"], "description": "Risk level to try; it sets the contingency."},
          "new_logo": {"type": "boolean", "description": "New-logo client to try."},
          "location": {"type": "string", "enum": ["Onshore", "Nearshore", "Offshore"], "description": "Delivery location to try."}},
         ("revision_id",), shape="try"),
    Tool("clear_revision_lines",
         "Remove every line from an editable revision at once. Requires confirm=true. Stored calculation runs "
         "are kept and the revision reads as stale until it is calculated again.",
         "POST", "/api/revisions/{revision_id}/lines/clear",
         {"revision_id": _STR, "confirm": {"type": "boolean", "description": "Must be true: this cannot be undone."}},
         ("revision_id", "confirm"), writes=True, destructive=True),
    Tool("add_line",
         "Add a Scope Item to a revision. The line stores its own 13-field snapshot and frozen "
         "attribution at this moment; it is never re-read from the master afterwards. A role other than the "
         "item's may be chosen for this estimate (role); only a role the rules count puts the hours in the estimate. "
         "Pass line_id — a UUID you mint yourself (for example 3f2b8c1e-5a47-4d0b-9c6e-2f1a7b8d9e10) — to make the call safe to retry.",
         "POST", "/api/revisions/{revision_id}/lines",
         {"revision_id": _STR, "si_id": _SI,
          "selected_complexity": {"type": "integer", "minimum": 1, "maximum": 3, "default": 2,
                                  "description": "1, 2 or 3 — which of the item's three hour levels applies."},
          "quantity": {"type": "number", "exclusiveMinimum": 0, "default": 1},
          "deal_assumptions": _STR, "story_name": _STR, "line_id": _IDEMPOTENCY,
          "role": {"type": "string", "description": "The role this library line counts as on this estimate: one of the rule set's four scope roles (Developer, Consultant, Change Management Consultant, Data Architect), or the item's own library role to go back to it. Omitted, the library's role. The library item is never changed."}},
         ("revision_id", "si_id"), writes=True),
    Tool("add_custom_line",
         "Add scope the library does not have: a custom line with its own three hour levels (Low ≤ Medium "
         "≤ High), on one of the platforms and one of the six library roles (vocabulary lists both). It "
         "is estimated, staffed and priced like any other line, resolves to no offering, and the custom "
         "-scope scout watches for it recurring. Prefer a library item when one fits (search_scope_items). "
         "Pass line_id — a UUID you mint yourself (for example 3f2b8c1e-5a47-4d0b-9c6e-2f1a7b8d9e10) — to make the call safe to retry.",
         "POST", "/api/revisions/{revision_id}/lines/custom",
         {"revision_id": _STR, "template_name": {"type": "string", "minLength": 1},
          "platform": {"type": "string", "minLength": 1, "description": "A platform the library knows, e.g. Financial Services Cloud."},
          "group": {"type": "string", "default": "Custom"},
          "role": {"type": "string", "default": "Consultant", "description": "One of the library's six roles."},
          "level_1_hours": {"type": "number", "minimum": 0}, "level_2_hours": {"type": "number", "minimum": 0},
          "level_3_hours": {"type": "number", "minimum": 0},
          "selected_complexity": {"type": "integer", "minimum": 1, "maximum": 3, "default": 2,
                                  "description": "1, 2 or 3 — which of the three hour levels applies."},
          "quantity": {"type": "number", "exclusiveMinimum": 0, "default": 1},
          "description": _STR, "assumptions": _STR, "estimating_factor": _STR,
          "scoping_guidance": _STR, "scoping_questions": _STR, "story_name": _STR, "line_id": _IDEMPOTENCY},
         ("revision_id", "template_name", "platform", "level_1_hours", "level_2_hours", "level_3_hours"), writes=True),
    Tool("update_line",
         "Change a line. To override the resolved hours set adjusted_hours; adjustment_reason is optional "
         "(an override is accepted with or without one, and the checks count those without). "
         "Set clear_override to remove an existing override. Setting clear_override together with "
         "adjusted_hours is refused rather than silently resolved: say which one you mean. "
         "role chooses the role a library line counts as on this estimate (the library item is never changed); "
         "on a custom line it is the line's own role.",
         "PATCH", "/api/lines/{line_id}",
         {"line_id": _STR,
          "selected_complexity": {"type": "integer", "minimum": 1, "maximum": 3},
          "quantity": {"type": "number", "exclusiveMinimum": 0},
          "deal_assumptions": _STR,
          "adjusted_hours": {"type": "number", "minimum": 0},
          "adjustment_reason": {"type": "string", "description": "Optional: why the hours were adjusted."},
          "story_name": _STR,
          "role": {"type": "string", "description": "The role this library line counts as on this estimate: one of the rule set's four scope roles (Developer, Consultant, Change Management Consultant, Data Architect), or the item's own library role to go back to it. The library item is never changed."},
          "clear_override": {"type": "boolean", "default": False}},
         ("line_id",), writes=True),
    Tool("edit_lines",
         "Add, change and remove lines of a revision in ONE call, all or nothing: the way to build an estimate or "
         "rework it. Lists are applied in this order: remove (line ids), update (each names its line_id and only the "
         "fields to change), add (library items by si_id), add_custom (work the library does not have). If any one "
         "item is refused, nothing in the call is applied and the refusal says which item. A library line's hours "
         "are its level's hours times its quantity; give adjusted_hours only where the person asked for a figure "
         "of their own, and say so. It answers with each line added or changed (line_id, line_no, hours), the "
         "number of lines and their total hours. Price, weeks and staffing come from calculate_revision afterwards.",
         "POST", "/api/revisions/{revision_id}/lines/batch",
         {"revision_id": _STR,
          "add": {"type": "array", "description": "Library items to add.", "items": {"type": "object", "additionalProperties": False, "required": ["si_id"], "properties": {
              "si_id": _SI,
              "selected_complexity": {"type": "integer", "minimum": 1, "maximum": 3, "default": 2, "description": "The level: 1 low, 2 medium, 3 high."},
              "quantity": {"type": "number", "exclusiveMinimum": 0, "default": 1, "description": "What the item's estimating factor counts; 1 for a Fixed Estimate."},
              "role": {"type": "string", "description": "Only to count the line as another of the rule set's scope roles than the library's."},
              "deal_assumptions": _STR, "story_name": _STR,
              "adjusted_hours": {"type": "number", "minimum": 0, "description": "The line's hours in place of level times quantity, where the person gave a figure."},
              "adjustment_reason": _STR, "line_id": _IDEMPOTENCY}}},
          "add_custom": {"type": "array", "description": "Lines for work no library item covers.", "items": {"type": "object", "additionalProperties": False, "required": ["template_name", "platform", "role"], "properties": {
              "template_name": {"type": "string", "minLength": 1, "description": "The line's name."},
              "platform": {"type": "string", "description": "A platform the library knows (list_platforms)."},
              "role": {"type": "string", "description": "One of the library's roles (vocabulary)."},
              "level_1_hours": {"type": "number", "minimum": 0}, "level_2_hours": {"type": "number", "minimum": 0}, "level_3_hours": {"type": "number", "minimum": 0},
              "selected_complexity": {"type": "integer", "minimum": 1, "maximum": 3, "default": 2},
              "quantity": {"type": "number", "exclusiveMinimum": 0, "default": 1},
              "description": _STR, "assumptions": _STR, "estimating_factor": _STR, "story_name": _STR, "line_id": _IDEMPOTENCY}}},
          "update": {"type": "array", "description": "Changes to lines of this revision; send only what changes.", "items": {"type": "object", "additionalProperties": False, "required": ["line_id"], "properties": {
              "line_id": _STR,
              "selected_complexity": {"type": "integer", "minimum": 1, "maximum": 3},
              "quantity": {"type": "number", "exclusiveMinimum": 0},
              "adjusted_hours": {"type": "number", "minimum": 0}, "adjustment_reason": _STR,
              "clear_override": {"type": "boolean", "description": "True to remove adjusted hours and return to level times quantity."},
              "role": _STR, "deal_assumptions": _STR, "story_name": _STR,
              "template_name": {"type": "string", "description": "A custom line's name."},
              "platform": {"type": "string", "description": "A custom line's platform."},
              "level_1_hours": {"type": "number", "minimum": 0}, "level_2_hours": {"type": "number", "minimum": 0}, "level_3_hours": {"type": "number", "minimum": 0}}}},
          "remove": {"type": "array", "description": "Ids of lines of this revision to remove.", "items": _STR}},
         ("revision_id",), writes=True, destructive=True),
    Tool("remove_line",
         "Remove a line from a revision.",
         "DELETE", "/api/lines/{line_id}", {"line_id": _STR}, ("line_id",), writes=True, destructive=True),
    Tool("validate_revision",
         "Check a revision without changing it: what would stop it calculating, and why.",
         "POST", "/api/revisions/{revision_id}/validate", {"revision_id": _STR}, ("revision_id",)),
    Tool("calculate_revision",
         "Calculate the full estimate of a revision and store it: resolved hours by role and platform, the "
         "eight-phase timeline, the staffing plan by role and week, revenue, contingency by risk, the margin, and (for "
         "Administrators and Margin Viewers) cost — on the active rule set and rate card, whose "
         "versions the run records. Size is derived from the build hours. The four deal settings are chosen "
         "here: the first calculation of a revision must carry complexity, risk, new_logo and location (note the "
         "names); later ones may leave them out and use the stored ones. Two gates block: a scope with no build "
         "hours, or settings never chosen, answer ESTIMATE_GATES_FAILED with every gate and no estimate. An "
         "incomplete line, an unrecognised role or a build line on an unknown platform is reported (gates G1 to "
         "G3, and the checks) and never blocks: the line is calculated with the hours it has. Every other check "
         "reports and never blocks. In a conversation pass detail='summary'.",
         "POST", "/api/revisions/{revision_id}/calculate",
         {"revision_id": _STR,
          "complexity": {"type": "string", "enum": ["Low", "Medium", "High"], "description": "Overall complexity."},
          "risk": {"type": "string", "enum": ["Low", "Medium", "High"], "description": "Risk level; it sets the contingency."},
          "new_logo": {"type": "boolean", "description": "Whether the client is a new logo."},
          "location": {"type": "string", "enum": ["Onshore", "Nearshore", "Offshore"], "description": "Development team location."}},
         ("revision_id",), writes=True, shape="calculation"),

    # ------------------------------------------- the artifact prototype's store (PLAN.md §55)
    Tool("list_prototype_estimates",
         "The Estimator PROTOTYPE's documents that you saved: each one whole, as the JSON the prototype page "
         "works on (its lines, deal settings, hand adjustments and rule overrides). These are not estimates of "
         "record: the prototype calculates in its own page, and nothing here was calculated or checked by the "
         "Estimator. For governed estimates use list_estimates.",
         "GET", "/api/prototype/estimates"),
    Tool("save_prototype_estimate",
         "Save one document of the Estimator PROTOTYPE under your name: create it, or replace it whole. `body` "
         "is the document as the prototype page holds it; it is stored as given and not validated or calculated.",
         "PUT", "/api/prototype/estimates/{doc_id}",
         {"doc_id": {"type": "string", "minLength": 1, "maxLength": 100,
                     "description": "The document's id, as the prototype page minted it."},
          "body": {"type": "object", "description": "The whole document."}},
         ("doc_id", "body"), writes=True),
    Tool("delete_prototype_estimate",
         "Remove one of your Estimator PROTOTYPE documents. A document that is already gone is not an error.",
         "DELETE", "/api/prototype/estimates/{doc_id}", {"doc_id": _STR}, ("doc_id",), writes=True, destructive=True),

    # ----------------------------------------------------------------- review
    Tool("review_queue",
         "Everything awaiting a review decision, across Platform bridges, Group bridges, item narrowing "
         "and classifications.",
         "GET", "/api/mapping/pending"),
    Tool("list_platform_links",
         "Platform-to-L3 bridges, with each one's origin, status, reviewer and the rationale the "
         "catalogue computed for it. A rationale beginning 'Needs review:' means the catalogue could "
         "corroborate nothing: no L3 names that Platform and no Group of it uses an L4 beneath that L3.",
         "GET", "/api/mapping/platform-links", {"platform": _STR, "status": _STATUS, **_PAGING}),
    Tool("decide_platform_link",
         "Approve or reject one Platform-to-L3 bridge. Needs the Administrator role. Approving one makes it "
         "feed the Capability and Offering filters, so read its rationale first — and be aware that "
         "approving a bridge the catalogue cannot corroborate is a judgement only a person should make.",
         "POST", "/api/mapping/platform-links/{platform_name}/{l3_id}/decision",
         {"platform_name": _STR, "l3_id": _STR, "decision": _DECISION},
         ("platform_name", "l3_id", "decision"), writes=True, destructive=True),
    Tool("list_group_links",
         "Group-to-L4 bridges — the level where a Scope Item Group is matched to catalogue features.",
         "GET", "/api/mapping/group-links", {"platform": _STR, "group": _STR, "status": _STATUS, **_PAGING}),
    Tool("decide_group_link",
         "Approve or reject one Group-to-L4 bridge. Needs the Administrator role. A Group bridge cannot be "
         "approved before the Platform bridge its L4 sits on.",
         "POST", "/api/mapping/group-links/{platform_name}/{group_name}/{l4_key}/decision",
         {"platform_name": _STR, "group_name": _STR, "l4_key": _STR, "decision": _DECISION},
         ("platform_name", "group_name", "l4_key", "decision"), writes=True, destructive=True),
    Tool("list_item_links",
         "Per-item narrowing rows: where one Scope Item keeps a subset of its Group's L4 features.",
         "GET", "/api/mapping/item-links", {"si_id": _SI, "status": _STATUS, **_PAGING}),
    Tool("decide_item_link",
         "Approve or reject one item-level narrowing row. Needs the Administrator role.",
         "POST", "/api/mapping/item-links/{si_id}/{l4_key}/decision",
         {"si_id": _SI, "l4_key": _STR, "decision": _DECISION},
         ("si_id", "l4_key", "decision"), writes=True, destructive=True),
    Tool("decide_capability_classification",
         "Approve or reject the capability classification of one item — the record that it needs no "
         "capability binding at all, such as a delivery or service activity. Needs the Administrator role.",
         "POST", "/api/mapping/capability-classifications/{si_id}/decision",
         {"si_id": _SI, "decision": _DECISION}, ("si_id", "decision"), writes=True, destructive=True),
    Tool("list_groups_for_review",
         "The Group worklist: every (Platform, Group) with the shape of its linkage and whether anyone "
         "has actually reviewed it for this release.",
         "GET", "/api/mapping/groups", {"platform": _STR, "reviewed": {"type": "boolean"}}),
    Tool("get_group_review",
         "One Group's full review picture: its bridges, its items and what each would inherit.",
         "GET", "/api/mapping/groups/{platform_name}/{group_name}",
         {"platform_name": _STR, "group_name": _STR}, ("platform_name", "group_name")),
    Tool("offering_review_items",
         "The offering decisions worklist: every published Scope Item's decision with its state. Filter by "
         "state (PROPOSED awaiting approval, APPROVED, REJECTED, UNCONFIRMED = approved by the linker and "
         "not yet by a person, CAPABILITY_TO_CONFIRM, PENDING_RULING = waiting on a business ruling R1–R4), "
         "link_status (PRODUCTISED, ENABLING, GAP, DELIVERY_SERVICE), confidence (H/M/L), platform, offering "
         "or si_id. Needs the Administrator role.",
         "GET", "/api/offering-review/items",
         {"si_id": _SI, "state": {"type": "string", "enum": ["PROPOSED", "APPROVED", "REJECTED", "UNCONFIRMED", "CAPABILITY_TO_CONFIRM", "PENDING_RULING"]},
          "link_status": {"type": "string", "enum": ["PRODUCTISED", "ENABLING", "GAP", "DELIVERY_SERVICE"]},
          "confidence": {"type": "string", "enum": ["H", "M", "L"]}, "platform": _STR, "offering": _STR, "q": _STR,
          **_PAGING}),
    Tool("decide_offering_link",
         "APPROVE or REJECT one Scope Item's PROPOSED offering decision (and its secondary links with it). "
         "Needs the Administrator role. Put the decision's offering, capability, rule and confidence in front "
         "of the person before deciding on their behalf.",
         "POST", "/api/offering-review/items/{si_id}/decision",
         {"si_id": _SI, "decision": _DECISION, "comment": _STR}, ("si_id", "decision"), writes=True, destructive=True),
    Tool("replace_offering_decision",
         "The reviewer's own offering decision for one Scope Item, replacing whatever stood (reference, automatic "
         "or an earlier reviewer's), with a reason: PRODUCTISED (gtm_offering_id + capability_id, or for Data "
         "Modernization data_product_offering_id), ENABLING (enables_offering_ids), GAP (gap_cluster_id) or "
         "DELIVERY_SERVICE (service_type: ADVISORY, CHANGE_MANAGEMENT, DEPLOYMENT, DISCOVERY_DESIGN, HANDOFF, "
         "MIGRATION, TESTING, TRAINING). The database refuses a platform-forbidden offering, an offering outside "
         "the stack, and a rule disagreement without override_reason. A delivery service has no offering; make "
         "the capability side agree with set_scope_item_classification so both rails say the same. Needs the "
         "Administrator role. Put the current decision in front of the person before replacing it on their behalf.",
         "PUT", "/api/offering-review/items/{si_id}",
         {"si_id": _SI,
          "link_status": {"type": "string", "enum": ["PRODUCTISED", "ENABLING", "GAP", "DELIVERY_SERVICE"]},
          "gtm_offering_id": _STR, "data_product_offering_id": _STR, "capability_id": _STR, "gap_cluster_id": _STR,
          "service_type": {"type": "string", "enum": ["ADVISORY", "CHANGE_MANAGEMENT", "DEPLOYMENT", "DISCOVERY_DESIGN", "HANDOFF", "MIGRATION", "TESTING", "TRAINING"]},
          "enables_offering_ids": {"type": "array", "items": _STR},
          "confidence": {"type": "string", "enum": ["H", "M", "L"], "default": "H"},
          "reason": _STR, "override_reason": _STR},
         ("si_id", "link_status", "reason"), writes=True, destructive=True),
    Tool("confirm_offering_link",
         "A person stands behind an automatic (auto-approved) offering decision, or confirms a capability the "
         "linker left to confirm — the 'Auto-approved — confirm' queue. Needs the Administrator role.",
         "POST", "/api/offering-review/items/{si_id}/confirm", {"si_id": _SI}, ("si_id",), writes=True, destructive=True),
    Tool("revert_auto_link",
         "A person does NOT stand behind an automatic offering decision: it goes back to PROPOSED, off every "
         "rail, with the person's note on the row. Needs the Administrator role.",
         "POST", "/api/offering-review/items/{si_id}/revert", {"si_id": _SI, "note": _STR}, ("si_id", "note"), writes=True, destructive=True),
    Tool("offering_trace",
         "One Scope Item's traceability: Scope Item -> productised offering (-> data-product offering for Data "
         "Modernization) + capability -> capability-catalogue offering, one row per link with its review state. "
         "Needs the Administrator role.",
         "GET", "/api/offering-review/items/{si_id}/trace", {"si_id": _SI}, ("si_id",)),
    Tool("delivery_service_disagreement",
         "Where the offering layer's own delivery-service list and the capability side's SERVICE_ACTIVITY "
         "classification differ (read only; neither is written from the other). Needs the Administrator role.",
         "GET", "/api/offering-review/disagreement"),
    Tool("offering_traceability",
         "The offering mapping of record beside the catalogue for every published Scope Item: the reviewed offering "
         "decision and whether the capability catalogue's own derivation aligns with it, counted by verdict (ALIGNED, "
         "CATALOGUE_TO_ALIGN, CATALOGUE_UNMAPPED, GAP, NOT_APPLICABLE, NO_DECISION). Pass verdict to list that "
         "verdict's items. The decision is the link; the catalogue bridges align to it later, never the other way "
         "round; a GAP is an IP signal. Needs the Administrator role.",
         "GET", "/api/offering-review/traceability",
         {"verdict": {"type": "string", "enum": ["ALIGNED", "CATALOGUE_TO_ALIGN", "CATALOGUE_UNMAPPED", "GAP", "NOT_APPLICABLE", "NO_DECISION"]},
          "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100},
          "offset": {"type": "integer", "minimum": 0, "default": 0}}),
    Tool("catalogue_alignment",
         "The catalogue aligned to the productised offerings, evaluated per Scope Item: for each item the offerings "
         "of record it delivers, the sub-capabilities it addresses, whether the catalogue's own derivation reaches "
         "every offering of record (offering_reach MATRIX / EXCEPTION / NONE) and whether those sub-capabilities are "
         "ones the offering's catalogue matrix lists (accuracy SUPPORTED / PARTIAL / UNSUPPORTED / NO_SUB_CAPABILITY), "
         "with the per-offering summary and accuracy percentage. Pass si_id for one item, offering / accuracy / reach "
         "to filter. Needs the Administrator role.",
         "GET", "/api/offering-review/alignment",
         {"si_id": _SI, "offering": _STR,
          "accuracy": {"type": "string", "enum": ["SUPPORTED", "PARTIAL", "UNSUPPORTED", "NO_SUB_CAPABILITY", "NOT_APPLICABLE"]},
          "reach": {"type": "string", "enum": ["MATRIX", "EXCEPTION", "NONE"]},
          "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100},
          "offset": {"type": "integer", "minimum": 0, "default": 0}}),
    Tool("align_catalogue_to_offerings",
         "Align the capability catalogue to the offerings of record: for every approved DELIVERS link whose catalogue "
         "twin the sub-capability matrix does not reach, write an approved commercial inclusion "
         "(mapping.scope_item_offering_exception) under your name with the offering of record as the rationale; retire "
         "the ones written earlier for links no longer of record. Idempotent; dry_run reports without writing. The "
         "accuracy (sub-capabilities vs the matrix) is measured, never changed. Needs the Administrator role. Show the "
         "dry run to the person before writing.",
         "POST", "/api/offering-review/alignment",
         {"dry_run": {"type": "boolean", "default": False}, "note": _STR}, writes=True),
    Tool("offering_gaps",
         "The gap register: every gap cluster with its items (each an IP signal: work delivered that no offering covers), the "
         "estimate lines and hours resolved to it in live revisions, and a hint when the candidate offering is already "
         "a catalogue offering by name — what the team builds that no productised offering covers. Also the catalogue "
         "offering coverage: which catalogue offerings the contract carries and where an uncontracted one's items were "
         "decided instead. Needs the Administrator role.",
         "GET", "/api/offering-review/gaps"),
    Tool("list_offering_rulings",
         "The business rulings the v5.2 reference mapping left open — R1-INTEGRATION, R2-EXPERIENCE-CLOUD, "
         "R3-GTM-SOLD-SERVICE, R4-GTM-OVERLAP-PRIMARY — each with its question as the workbook words it, the "
         "options, and the rows waiting on it. Needs the Administrator role.",
         "GET", "/api/offering-review/rulings"),
    Tool("apply_offering_ruling",
         "Decide one ruling for every row still carrying it: KEEP, or the ruling's alternative (GAP with a "
         "gap_cluster_id, ENABLING, RECLASSIFY with a fallback service_type, SWAP). Only those rows change; "
         "each is audited and becomes FINAL. Needs the Administrator role. Put the question and the rows in "
         "front of the person before deciding on their behalf.",
         "POST", "/api/offering-review/rulings/{ruling_id}",
         {"ruling_id": {"type": "string", "enum": ["R1-INTEGRATION", "R2-EXPERIENCE-CLOUD", "R3-GTM-SOLD-SERVICE", "R4-GTM-OVERLAP-PRIMARY"]},
          "decision": {"type": "string", "enum": ["KEEP", "GAP", "ENABLING", "RECLASSIFY", "SWAP"]},
          "note": _STR, "gap_cluster_id": _STR, "service_type": _STR},
         ("ruling_id", "decision", "note"), writes=True, destructive=True),
    Tool("register_platform_alias",
         "Register a GSIM Platform against one canonical GTM platform (one alias row). That alone makes "
         "links valid for every offering whose tech stack has the platform; the first Scope Item on it still "
         "goes to a person. Needs the Administrator role.",
         "POST", "/api/admin/platforms/aliases", {"gsim_platform": _STR, "platform_id": _STR, "note": _STR},
         ("gsim_platform", "platform_id"), writes=True),
    Tool("bulk_approve_offering_links",
         "Approve every PROPOSED offering decision of the given confidence bands (H, M, L), each audited on its "
         "own — how the reference workbook's rows are taken on: High, then Medium, then the Low rows singly. "
         "Needs the Administrator role.",
         "POST", "/api/offering-review/bulk-approve",
         {"confidence": {"type": "array", "items": {"type": "string", "enum": ["H", "M", "L"]}},
          "link_status": {"type": "string", "enum": ["PRODUCTISED", "ENABLING", "GAP", "DELIVERY_SERVICE"]}, "platform": _STR},
         ("confidence",), writes=True, destructive=True),

    # ------------------------------------------------------------- governance
    Tool("data_quality",
         "All thirteen data quality views at once — contradictions, gaps and anything the linkage cannot "
         "currently justify — with a first page of each. This is the honest picture of the catalogue's "
         "state, and it is large: when you know which view you want, call data_quality_view instead.",
         "GET", "/api/data-quality",
         # rows_per_view, not limit: `limit` is the single-view page size, and the
         # all-views answer needs its own knob or "not supplied" cannot be told
         # from the default (PLAN.md §25.5). This tool declaring `limit` while
         # the route ignored it is what the contract test structurally cannot
         # catch — it proves a tool never declares a field the route REJECTS,
         # not one the route accepts and discards.
         {"rows_per_view": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 20,
                            "description": "Rows per view. Each view also reports its full count."}}),
    Tool("audit_log",
         "The audit ledger. Every decision, override and administrative act, with who did it and when. "
         "Filter by actor, action, entity or entity_id.",
         "GET", "/api/audit",
         {"actor": _STR, "action": _STR, "entity": _STR, "entity_id": _STR,
          "date_from": {"type": "string", "description": "ISO 8601 timestamp."},
          "date_to": {"type": "string", "description": "ISO 8601 timestamp."},
          "limit": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 100},
          "offset": {"type": "integer", "minimum": 0, "default": 0}}),

    # ------------------------------------------------------------- the library (PLAN.md §19.4)
    Tool("propose_scope_item",
         "Propose ONE Scope Item for the shared library: a candidate that waits for an Administrator to "
         "review and publish. Needs the Administrator role. Give the fields the way the master holds them "
         "(Platform must be one of the ten GSIM Platforms; Role one of the six — call vocabulary for them); leave Assumptions, "
         "Estimating Factor, Scoping Guidance and Scoping Questions out when you do not know them — a blank "
         "is never filled. sub_cap_ids must lie inside the legal set for the Platform and Group; a "
         "SERVICE_ACTIVITY binds to none. Nothing reaches the master until a person publishes it.",
         "POST", "/api/candidates",
         {"platform_name": _STR, "group_name": _STR, "template_name": _STR, "description": _STR,
          "role_name": _STR,
          "level_1_hours": {"type": "number", "minimum": 0, "description": "Low-complexity hours."},
          "level_2_hours": {"type": "number", "minimum": 0, "description": "Medium-complexity hours (≥ level 1)."},
          "level_3_hours": {"type": "number", "minimum": 0, "description": "High-complexity hours (≥ level 2)."},
          "assumptions": _STR, "estimating_factor": _STR, "scoping_guidance": _STR, "scoping_questions": _STR,
          "designation": {"type": "string", "enum": ["PLATFORM_BUILD", "SERVICE_ACTIVITY"], "default": "PLATFORM_BUILD"},
          "sub_cap_ids": {"type": "array", "items": _STR, "maxItems": 6,
                          "description": "L2 sub-capability ids inside the legal set — call legal_binding_set for the Platform and Group first."}},
         ("platform_name", "group_name", "template_name", "description", "role_name",
          "level_1_hours", "level_2_hours", "level_3_hours"), writes=True),
    Tool("import_scope_items",
         "Propose MANY Scope Items at once — the same pipeline a spreadsheet upload goes through. Each row "
         "is an object whose keys are read like column headers (Platform, Group, Scope Item, Description, "
         "Role, Low/Medium/High hours, Assumptions, Estimating Factor, Guidance, Questions, Designation, "
         "Sub-capabilities); the automapper matches them and every row is validated the way the form is. "
         "With commit=false the result is a staged import you can read back row by row; with commit=true "
         "every VALID row becomes a candidate that WAITS FOR A PERSON, and the invalid ones are named. "
         "Needs the Administrator role. Never publishes.",
         "POST", "/api/admin/scope-items/imports/rows",
         {"rows": {"type": "array", "items": {"type": "object"}, "minItems": 1, "maxItems": 500},
          "file_name": {"type": "string", "default": "connector-rows.json"},
          "commit": {"type": "boolean", "default": False},
          "designation_default": {"type": "string", "enum": ["PLATFORM_BUILD", "SERVICE_ACTIVITY"], "default": "PLATFORM_BUILD"}},
         ("rows",), writes=True),
    Tool("list_candidates",
         "The library queue: Scope Items proposed and waiting, by status. `counts` says how many sit in "
         "each status; `import_id` narrows to one bulk import.",
         "GET", "/api/candidates",
         {"status": {"type": "string", "enum": ["DRAFT", "SUBMITTED", "IN_REVIEW", "APPROVED", "REJECTED", "PUBLISHED"]},
          "q": _STR, "created_by": _STR, "import_id": _STR,
          "scouted": {"type": "boolean", "description": "true: only candidates the custom-scope scout proposed from five or more estimates; false: only the others"},
          "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50},
          "offset": {"type": "integer", "minimum": 0, "default": 0}}),
    Tool("scout_clusters",
         "What the custom-scope scout has noticed across everyone's estimates: clusters of custom lines "
         "sharing a Platform, Group and Template, by state — WATCHING (with the reason each is not yet "
         "proposed), PROPOSED, PUBLISHED, MATCHES_EXISTING (the work is already a library item), "
         "BLOCKED_DUPLICATE, DISMISSED. Counts, similarities and keyed pseudonyms only: no estimate name, "
         "client or person. Needs the Administrator role.",
         "GET", "/api/scout/clusters",
         {"status": {"type": "string", "enum": ["WATCHING", "PROPOSED", "PUBLISHED", "MATCHES_EXISTING", "BLOCKED_DUPLICATE", "DISMISSED"]},
          "platform": _STR,
          "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50},
          "offset": {"type": "integer", "minimum": 0, "default": 0}}),
    Tool("reopen_scout_cluster",
         "Put a DISMISSED scout cluster back under watch so the next run may propose it again. The "
         "rejected candidate stays rejected. Needs the Administrator role; say why.",
         "POST", "/api/scout/clusters/{cluster_id}/reopen", {"cluster_id": _STR, "note": _STR}, ("cluster_id",),
         writes=True),
    Tool("review_candidate",
         "APPROVE, REJECT or RETURN one candidate. Needs the Administrator role. Approving does not "
         "publish; publishing is a separate act. Put the candidate's fields in front of the person before "
         "deciding for them.",
         "POST", "/api/candidates/{candidate_id}/review",
         {"candidate_id": _STR, "decision": {"type": "string", "enum": ["APPROVE", "REJECT", "RETURN"]}, "comment": _STR},
         ("candidate_id", "decision"), writes=True, destructive=True),
    Tool("publish_candidate",
         "Publish ONE APPROVED candidate into the master: the database mints its identifier, snapshots "
         "its fields, and it inherits its Group's approved capability linkage the moment it exists. Needs "
         "the Administrator role. This is the one act that changes the master; confirm with the person.",
         "POST", "/api/candidates/{candidate_id}/publish", {"candidate_id": _STR}, ("candidate_id",),
         writes=True, destructive=True),
    Tool("get_scope_item_admin",
         "One Scope Item as the Administrator sees it: its thirteen fields, what it resolves to, its "
         "classification, and everything in the database that points at it.",
         "GET", "/api/admin/scope-items/{si_id}", {"si_id": _SI}, ("si_id",)),
    Tool("set_scope_item_mapping",
         "PROPOSE that one Scope Item map onto sub-capabilities INSIDE its Group's approved bridge (an "
         "item is never linked wider than its Group). The rows land PROPOSED and wait for Capability "
         "Mapping Review, exactly like every other linkage row: until a person confirms them the item goes "
         "on resolving to its Group's approved bridge, so this tool changes no filter on its own. "
         "An empty list returns it to its Group's defaults, which needs no review. Needs the "
         "Administrator role and a reason.",
         "PUT", "/api/admin/scope-items/{si_id}/mapping",
         {"si_id": _SI, "sub_cap_ids": {"type": "array", "items": _STR, "maxItems": 40}, "reason": _STR},
         ("si_id", "sub_cap_ids", "reason"), writes=True, destructive=True),
    Tool("set_scope_item_classification",
         "PROPOSE that one Scope Item binds to no capability — SERVICE_ACTIVITY (sold as delivery work) or "
         "NO_CAPABILITY_LINK — or clear it with null. A NO_CAPABILITY_LINK is refused while the item still "
         "resolves to something. The row lands PROPOSED and waits for Capability Mapping Review, and "
         "re-proposing returns it to the queue rather than keeping an approval a reviewer gave the "
         "previous classification. Clearing takes effect at once. Needs the Administrator role and a reason.",
         "PUT", "/api/admin/scope-items/{si_id}/classification",
         {"si_id": _SI, "classification": {"type": ["string", "null"], "enum": ["SERVICE_ACTIVITY", "NO_CAPABILITY_LINK", None]},
          "reason": _STR},
         ("si_id", "reason"), writes=True, destructive=True),
    Tool("set_scope_item_lifecycle",
         "Retire a Scope Item (it leaves the catalogue and the rails; every estimate line keeps resolving) "
         "or restore it. Needs the Administrator role and a reason. Permanent deletion is not offered here.",
         "POST", "/api/admin/scope-items/{si_id}/lifecycle",
         {"si_id": _SI, "status": {"type": "string", "enum": ["PUBLISHED", "RETIRED"], "description": "PUBLISHED to restore, RETIRED to retire"}, "reason": _STR},
         ("si_id", "status", "reason"), writes=True, destructive=True),
    Tool("console_overview",
         "The Admin Console's overview: counts of the master, the queue, the users and the jobs' health. "
         "Needs the Administrator role.",
         "GET", "/api/admin/overview"),
    Tool("data_quality_view",
         "One data quality view, paged. Prefer this over data_quality when you know which view you want.",
         "GET", "/api/data-quality",
         {"view": _DQ_VIEW, "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50},
          "offset": {"type": "integer", "minimum": 0, "default": 0}}, ("view",)),
)

BY_NAME = {t.name: t for t in CATALOGUE}

# THE TOOLS A PERSON IS LISTED (PLAN.md §65): what building, changing and reading an estimate end to end takes,
# and nothing else. Everything else in the catalogue is still answered when called (the Estimator page calls the
# application through the pass-through, and a saved conversation may name an older tool), but it is not put in
# front of Claude or in front of the person to approve. Administration is done in the application.
# ESTIMATOR_MCP_TOOLS=all lists the whole catalogue again, without a release.
LISTED = (
    "whoami",
    "list_platforms", "vocabulary", "search_scope_items", "get_scope_item",          # the library
    "list_estimates", "get_estimate", "create_estimate", "create_revision",          # estimates and their revisions
    "get_revision", "edit_lines", "calculate_revision", "try_revision_settings", "explain_revision",
    "set_include_contingency", "set_staffing_adjustment", "clear_staffing_adjustments",
)
assert set(LISTED) <= set(BY_NAME), sorted(set(LISTED) - set(BY_NAME))


# WHEN A TOOL MAY BE CALLED, SAID ON THE TOOL ITSELF (PLAN.md §69). A model chooses a tool by reading that tool's
# description; the server's instructions are read once and are easily outweighed by a description that says only
# what the tool does. So every listed description opens with its condition. Reads and changes differ: a change also
# needs the person's agreement to what will change.
GATE_READ = ("USE ONLY when the person has named the Estimator, or asked about one of their estimates or for Scope "
             "Items from the library. NOT for a general Salesforce, scoping, effort or cost question, and never to "
             "gather context. ")
GATE_WRITE = ("USE ONLY when the person has asked for this change to one of their Estimator estimates and agreed to "
              "what will change. NEVER on your own initiative. ")


def listed_description(tool: "Tool") -> str:
    """A tool's description as `tools/list` gives it: the condition for calling it, then what it does."""
    return (GATE_WRITE if tool.writes else GATE_READ) + tool.description


def listed_names() -> tuple:
    """The names put in `tools/list`: the short list, or the whole catalogue where the environment asks for it."""
    import os
    from . import passthrough
    # THE SHORT LIST DEPENDS ON THE PASS-THROUGH. The Estimator page reaches every route that has no listed tool
    # through `api_read` and `api_request`; an environment that switches the pass-through off would leave the
    # page with seventeen tools and most of its screens with nothing to call. So without the pass-through the
    # whole catalogue is listed, as it was before the list was shortened: the two settings cannot combine into a
    # page that does not work.
    if os.environ.get("ESTIMATOR_MCP_TOOLS", "").strip().lower() == "all" or not passthrough.enabled():
        return tuple(t.name for t in CATALOGUE)
    return LISTED
