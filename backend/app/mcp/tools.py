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

    @property
    def path_params(self) -> list[str]:
        return PATH_PARAM.findall(self.path)

    def schema(self) -> dict:
        return {"type": "object", "properties": self.properties,
                "required": list(self.required), "additionalProperties": False}

    def annotations(self) -> dict:
        return {"readOnlyHint": not self.writes,
                "destructiveHint": self.destructive,
                "idempotentHint": self.method in ("GET", "PUT", "DELETE")}

    def split(self, args: dict) -> tuple[str, dict, dict | None]:
        """(url, query, body) for these arguments."""
        args = {k: v for k, v in args.items() if v is not None}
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

CATALOGUE: tuple[Tool, ...] = (
    # ------------------------------------------------------------- who and what
    Tool("whoami",
         "The signed-in person this connector acts for, and the roles the database currently gives them. "
         "Roles decide which of these tools will succeed, so start here when a call is refused.",
         "GET", "/api/me"),
    Tool("current_release",
         "The Capability Catalogue release the application is reading — its label and identifier. "
         "Every capability, offering and bridge below belongs to this release.",
         "GET", "/api/reference/release"),

    # ------------------------------------------------------------- scope items
    Tool("search_scope_items",
         "Search the Global Scope Item Master (387 items). Filter by ONE rail only: platform/group, "
         "or capability (l1/l2), or offering, or delivery_service. Combining rails is refused, because "
         "the three rails are different questions and an item can answer them differently. "
         "`q` matches the template name and description.",
         "GET", "/api/scope-items",
         {"platform": _STR, "group": _STR, "l1": {"type": "string", "description": "L1 capability key."},
          "l2": {"type": "string", "description": "L2 sub-capability id, e.g. P4C1.4.2."},
          "offering": {"type": "string", "description": "Productised Offering id."},
          "delivery_service": {"type": "boolean", "description": "Only items classified as delivery/service activities."},
          "q": {"type": "string", "description": "Free text over template name and description."},
          "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50},
          "offset": {"type": "integer", "minimum": 0, "default": 0}}),
    Tool("get_scope_item",
         "One Scope Item with all 13 supplied fields. Blank Assumptions, Estimating Factor, Scoping "
         "Guidance or Scoping Questions are blank in the source workbook and are never filled in.",
         "GET", "/api/scope-items/{si_id}", {"si_id": _SI}, ("si_id",)),
    Tool("scope_item_capabilities",
         "The capability trace for one item: its L4 features and the L2, L1 and L3 they roll up to, "
         "with the evidence each link rests on.",
         "GET", "/api/scope-items/{si_id}/capabilities", {"si_id": _SI}, ("si_id",)),
    Tool("scope_item_offerings",
         "The Productised Offerings one item belongs to, and on what basis — CATALOGUE_L2 (through its "
         "capabilities), CATALOGUE_L3 (declared by its Platform's approved bridge) or a reviewed "
         "COMMERCIAL_EXCEPTION.",
         "GET", "/api/scope-items/{si_id}/offerings", {"si_id": _SI}, ("si_id",)),
    Tool("list_platforms",
         "The GSIM Platforms and their Scope Item Groups, with item counts.",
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
         "The Productised Offerings, with their category and whether each is a wrap-around.",
         "GET", "/api/offerings"),
    Tool("scope_items_for_offering",
         "Every Scope Item in one Productised Offering, with the basis of each membership.",
         "GET", "/api/offerings/{offering_id}/scope-items", {"offering_id": _STR}, ("offering_id",)),

    # -------------------------------------------------------------- estimates
    Tool("list_estimates",
         "Estimates you can see. scope='mine' (default) or 'all' — 'all' needs the Administrator role.",
         "GET", "/api/estimates",
         {"scope": {"type": "string", "enum": ["mine", "all"], "default": "mine"},
          "include_archived": {"type": "boolean", "default": False}}),
    Tool("get_estimate",
         "One estimate with its revisions.",
         "GET", "/api/estimates/{estimate_id}", {"estimate_id": _STR}, ("estimate_id",)),
    Tool("create_estimate",
         "Create an estimate. It starts with revision 1 in DRAFT, owned by you.",
         "POST", "/api/estimates",
         {"estimate_name": {"type": "string", "minLength": 1},
          "client_name": _STR}, ("estimate_name",), writes=True),
    Tool("get_revision",
         "One revision in full: its settings, its lines with their 13-field snapshots, and the resolved "
         "hours from the last calculation run. A superseded revision is readable and never editable.",
         "GET", "/api/revisions/{revision_id}", {"revision_id": _STR}, ("revision_id",)),
    Tool("create_revision",
         "Open a new revision of an estimate, copying the current one. The previous revision becomes "
         "superseded and can no longer be changed.",
         "POST", "/api/estimates/{estimate_id}/revisions", {"estimate_id": _STR}, ("estimate_id",), writes=True),
    Tool("set_revision_settings",
         "Set the five deal settings that drive the complexity factors. All five are required together.",
         "PUT", "/api/revisions/{revision_id}/settings",
         {"revision_id": _STR,
          "overall_complexity": {"type": "string", "enum": ["Low", "Medium", "High"]},
          "overall_size": {"type": "string", "enum": ["Small", "Medium", "Large"]},
          "risk_level": {"type": "string", "enum": ["Low", "Medium", "High"]},
          "new_logo": {"type": "boolean"},
          "delivery_location": {"type": "string", "enum": ["Onshore", "Nearshore", "Offshore"]}},
         ("revision_id", "overall_complexity", "overall_size", "risk_level", "new_logo", "delivery_location"),
         writes=True),
    Tool("add_line",
         "Add a Scope Item to a revision. The line stores its own 13-field snapshot and frozen "
         "attribution at this moment; it is never re-read from the master afterwards.",
         "POST", "/api/revisions/{revision_id}/lines",
         {"revision_id": _STR, "si_id": _SI,
          "selected_complexity": {"type": "integer", "minimum": 1, "maximum": 3, "default": 2,
                                  "description": "1, 2 or 3 — which of the item's three hour levels applies."},
          "quantity": {"type": "number", "exclusiveMinimum": 0, "default": 1},
          "deal_assumptions": _STR, "story_name": _STR},
         ("revision_id", "si_id"), writes=True),
    Tool("update_line",
         "Change a line. To override the resolved hours set BOTH adjusted_hours and adjustment_reason — "
         "an override without a reason is refused by the database, not by this tool. "
         "Set clear_override to remove an existing override.",
         "PATCH", "/api/lines/{line_id}",
         {"line_id": _STR,
          "selected_complexity": {"type": "integer", "minimum": 1, "maximum": 3},
          "quantity": {"type": "number", "exclusiveMinimum": 0},
          "deal_assumptions": _STR,
          "adjusted_hours": {"type": "number", "minimum": 0},
          "adjustment_reason": {"type": "string", "description": "Required whenever adjusted_hours is set."},
          "story_name": _STR,
          "clear_override": {"type": "boolean", "default": False}},
         ("line_id",), writes=True),
    Tool("remove_line",
         "Remove a line from a revision.",
         "DELETE", "/api/lines/{line_id}", {"line_id": _STR}, ("line_id",), writes=True, destructive=True),
    Tool("validate_revision",
         "Check a revision without changing it: what would stop it calculating, and why.",
         "POST", "/api/revisions/{revision_id}/validate", {"revision_id": _STR}, ("revision_id",)),
    Tool("calculate_revision",
         "Run the hours calculation over a revision and store the result. Version 1 resolves HOURS ONLY "
         "— there is no rate card, no timeline, and no revenue, cost or margin anywhere in this system.",
         "POST", "/api/revisions/{revision_id}/calculate", {"revision_id": _STR}, ("revision_id",), writes=True),

    # ----------------------------------------------------------------- review
    Tool("review_queue",
         "Everything awaiting a review decision, across Platform bridges, Group bridges, item narrowing "
         "and classifications.",
         "GET", "/api/mapping/pending"),
    Tool("list_platform_links",
         "Platform-to-L3 bridges, with each one's origin, status, reviewer and the rationale the "
         "catalogue computed for it. A rationale beginning 'Needs review:' means the catalogue could "
         "corroborate nothing: no L3 names that Platform and no Group of it uses an L4 beneath that L3.",
         "GET", "/api/mapping/platform-links", {"platform": _STR, "status": _STATUS}),
    Tool("decide_platform_link",
         "Approve or reject one Platform-to-L3 bridge. Needs the Reviewer role. Approving one makes it "
         "feed the Capability and Offering filters, so read its rationale first — and be aware that "
         "approving a bridge the catalogue cannot corroborate is a judgement only a person should make.",
         "POST", "/api/mapping/platform-links/{platform_name}/{l3_id}/decision",
         {"platform_name": _STR, "l3_id": _STR, "decision": _DECISION},
         ("platform_name", "l3_id", "decision"), writes=True, destructive=True),
    Tool("list_group_links",
         "Group-to-L4 bridges — the level where a Scope Item Group is matched to catalogue features.",
         "GET", "/api/mapping/group-links", {"platform": _STR, "group": _STR, "status": _STATUS}),
    Tool("decide_group_link",
         "Approve or reject one Group-to-L4 bridge. Needs the Reviewer role. A Group bridge cannot be "
         "approved before the Platform bridge its L4 sits on.",
         "POST", "/api/mapping/group-links/{platform_name}/{group_name}/{l4_key}/decision",
         {"platform_name": _STR, "group_name": _STR, "l4_key": _STR, "decision": _DECISION},
         ("platform_name", "group_name", "l4_key", "decision"), writes=True, destructive=True),
    Tool("list_item_links",
         "Per-item narrowing rows: where one Scope Item keeps a subset of its Group's L4 features.",
         "GET", "/api/mapping/item-links", {"si_id": _SI, "status": _STATUS}),
    Tool("decide_item_link",
         "Approve or reject one item-level narrowing row. Needs the Reviewer role.",
         "POST", "/api/mapping/item-links/{si_id}/{l4_key}/decision",
         {"si_id": _SI, "l4_key": _STR, "decision": _DECISION},
         ("si_id", "l4_key", "decision"), writes=True, destructive=True),
    Tool("decide_capability_classification",
         "Approve or reject the capability classification of one item — the record that it needs no "
         "capability binding at all, such as a delivery or service activity. Needs the Reviewer role.",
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
         "Derived offering membership for review. Set unlinked_only to list the items that reach no "
         "offering at all.",
         "GET", "/api/offering-review/items", {"si_id": _SI, "unlinked_only": {"type": "boolean", "default": False}}),
    Tool("decide_offering_exception",
         "Approve or reject one commercial exception — an item deliberately included in or excluded "
         "from an offering against the catalogue. Needs the Reviewer role.",
         "POST", "/api/mapping/offering-exceptions/{si_id}/{offering_id}/decision",
         {"si_id": _SI, "offering_id": _STR, "decision": _DECISION},
         ("si_id", "offering_id", "decision"), writes=True, destructive=True),
    Tool("decide_offering_classification",
         "Approve or reject the offering classification of one item — that it has no current offering, "
         "or is not commercially packaged. Needs the Reviewer role.",
         "POST", "/api/mapping/offering-classifications/{si_id}/decision",
         {"si_id": _SI, "decision": _DECISION}, ("si_id", "decision"), writes=True, destructive=True),

    # ------------------------------------------------------------- governance
    Tool("data_quality",
         "The data quality views: contradictions, gaps and anything the linkage cannot currently "
         "justify. This is the honest picture of the catalogue's state.",
         "GET", "/api/data-quality"),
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
         "(Platform must be one of the ten GSIM Platforms; Role one of the six); leave Assumptions, "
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
                          "description": "L2 sub-capability ids inside the legal set (see the legal-set endpoint on the Add form)."}},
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
          "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50},
          "offset": {"type": "integer", "minimum": 0, "default": 0}}),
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
         "Map one Scope Item by hand onto sub-capabilities INSIDE its Group's approved bridge (an item is "
         "never linked wider than its Group). An empty list returns it to its Group's defaults. Needs the "
         "Administrator role and a reason.",
         "PUT", "/api/admin/scope-items/{si_id}/mapping",
         {"si_id": _SI, "sub_cap_ids": {"type": "array", "items": _STR, "maxItems": 40}, "reason": _STR},
         ("si_id", "sub_cap_ids", "reason"), writes=True, destructive=True),
    Tool("set_scope_item_classification",
         "Record that one Scope Item binds to no capability — SERVICE_ACTIVITY (sold as delivery work) or "
         "NO_CAPABILITY_LINK — or clear it with null. A NO_CAPABILITY_LINK is refused while the item still "
         "resolves to something. Needs the Administrator role and a reason.",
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
         "One data quality view, paged: v_blank_estimating_factor, v_items_without_capability, "
         "v_items_without_offering, v_classification_overrides_bridge, v_pending_review and the rest.",
         "GET", "/api/data-quality",
         {"view": _STR, "limit": {"type": "integer", "minimum": 1, "maximum": 500, "default": 50},
          "offset": {"type": "integer", "minimum": 0, "default": 0}}, ("view",)),
)

BY_NAME = {t.name: t for t in CATALOGUE}
