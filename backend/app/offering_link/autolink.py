"""The auto-linker: status, service type, offering and TARGET for a new Scope Item
(PLAN.md §31.2.4, §31.2.8 d; §32.4; re-based on schema offering, v5.5, in §33.5).

A port of the mapping contract's autolink.py, reading its precedent and its
rules from the database instead of CSVs. A TARGET is what distinguishes a
productised item: one of the 49 GTM capabilities of the seven offerings, or
one of the 21 data-product offerings of Data Modernization, which all sit
under its one capability OFF-DMOD.C01 (offering.v_target). Decision order,
deterministic for the same inputs, the same rules and the same approved
precedent set:

  1. Registry        the Platform must be registered (one offering.platform_alias
                     row, or a practice label), else REVIEW with no offering
  1a. Precedent      the Platform must have at least one approved decision, else
                     REVIEW ("first scope item on this platform")
  1b. Service rules  offering.detect_service(): a delivery service (training,
                     testing, discovery, ...) never gets an offering — it is
                     DELIVERY_SERVICE with its type, confidence 0.95, AUTO_LINK.
                     PRODUCTISED_SERVICE is the GTM-sold exception and forces
                     the productised path.
  2. Offering        offering.route_offering() — the rule, never the model.
  3. Status          PRODUCTISED / ENABLING / GAP / DELIVERY_SERVICE from the five
                     nearest linked items (weighted by similarity, scaled by how
                     close the nearest is) plus how the text reads against the
                     target descriptions inside the routed offering, the gap
                     findings, the enabling definition and the service definition.
                     A topic-specific routing rule (one with a Group or Template
                     pattern) is evidence of a named target.
  4. Target          the best target WITHIN the routed offering, by the same
                     precedent-plus-text vote: a capability, or for Data
                     Modernization a data product (capability OFF-DMOD.C01 follows)
  4a. Stack          the routed offering must have the Platform in its GTM tech
                     stack (offering.platform_in_stack), else REVIEW
  4b. Cold start     a target no approved item delivers yet goes to REVIEW
                     ("first scope item for ... currently not estimable");
                     approving it makes the target estimable
  4c. Companions     offering.propose_companions(): secondary links to PROPOSE
                     for a reviewer; never approved by code
  5. Action          confidence >= AUTO_THRESHOLD      AUTO_LINK
                     OFFERING_THRESHOLD..AUTO          AUTO_OFFERING_CONFIRM_CAPABILITY (productised:
                                                       "confirm the capability", or for Data
                                                       Modernization "confirm the data product")
                                                       or AUTO_LINK (enabling / gap / service)
                     below OFFERING_THRESHOLD          REVIEW, suggestion pre-filled

The hold-out gates the contract ships (0 auto-links to a wrong offering;
>= 97 % / >= 95 % auto-saved precision; >= 95 % full auto-link precision at
>= 35 % auto-saved) were measured against exactly this algorithm with
scikit-learn's TF-IDF; qa/offering_map/holdout.py re-measures it here.

`apply` writes the DECISION row (offering.scope_item_mapping); the database
writes the primary link through (0016 sync_primary_link). AUTO_LINK rows (a
service match included) are APPROVED with origin AUTOLINK and reviewed_by
'autolink', listed in the review screen's "Auto-approved — confirm" queue;
AUTO_OFFERING_CONFIRM_CAPABILITY rows are APPROVED with capability_confirmed =
false; REVIEW writes a PROPOSED row carrying the suggestion, which reaches no
rail. Companion proposals land PROPOSED, origin AUTOLINK, whatever the action.
"""
from __future__ import annotations

import os
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from . import routing, services

AUTOLINK_ACTOR = "autolink"
LINKER_VERSION = "AUTOLINK-v3"
K_NEAREST = 5
SERVICE_CONFIDENCE = 0.95
DMOD = services.DMOD

# The enabling definition the contract uses: the vocabulary of platform set-up.
ENABLING_DEF = (
    "setup configuration provisioning account setup org setup business unit user access permission sets permission set groups "
    "profiles roles sharing rules single sign-on SSO license edition readiness verification installation environment deployment "
    "model runtime network VPN private space certificate TLS gateway policy monitoring logging testing MUnit performance load "
    "training data kit sender authentication domain IP warming home pages lightning apps mobile app duplicate rules files activity"
)
# The service definition: the vocabulary of engagement work with no capability binding.
SERVICE_DEF = (
    "discovery workshop sessions requirements solution design architecture recommend roadmap blueprint strategy ideation prioritization "
    "assessment readiness readout training trainer instructor-led material testing test UAT regression integration testing performance "
    "load deployment activation release migration migrate inventory transition change management stakeholder communication adoption "
    "hypercare consulting guidance coordination advisory oversight runbooks handoff documentation knowledge transfer"
)


def auto_threshold() -> float:
    return float(os.environ.get("ESTIMATOR_AUTOLINK_AUTO_THRESHOLD") or 0.75)


def offering_threshold() -> float:
    return float(os.environ.get("ESTIMATOR_AUTOLINK_OFFERING_THRESHOLD") or 0.60)


def _text(platform, group, template, description) -> str:
    return f"{platform} | {group} | {template} | {template} | {str(description or '')[:500]}"


def target_key(offering_id: str | None, sub_offering_id: str | None, capability_id: str | None) -> str | None:
    """The target an item delivers: the data product for Data Modernization, else the capability."""
    return sub_offering_id or capability_id


@dataclass
class Suggestion:
    platform: str
    template: str
    status: str | None
    offering_id: str | None
    capability_id: str | None
    gap_cluster_id: str | None
    rule_id: str | None
    confidence: float
    action: str
    reason: str
    sub_offering_id: str | None = None             # the data-product offering (Data Modernization only)
    target_id: str | None = None                   # sub_offering_id or capability_id
    service_type: str | None = None
    routed_offering_id: str | None = None          # what the rule says, kept as context when the status is not productised
    proposed_secondaries: list[dict] = field(default_factory=list)
    nearest_si_id: str | None = None
    nearest_similarity: float = 0.0

    def as_dict(self) -> dict:
        return {
            "status": self.status, "offering_id": self.offering_id, "sub_offering_id": self.sub_offering_id,
            "data_product_offering_id": self.sub_offering_id, "capability_id": self.capability_id, "target_id": self.target_id,
            "gap_cluster_id": self.gap_cluster_id, "service_type": self.service_type, "rule_id": self.rule_id,
            "confidence": self.confidence, "action": self.action, "reason": self.reason,
            "nearest_si_id": self.nearest_si_id, "routed_offering_id": self.routed_offering_id, "proposed_secondaries": list(self.proposed_secondaries),
        }


class AutoLinker:
    """Fit once over the precedent set; `link` many times. Build with
    `from_db(db)` for the approved precedent, or pass the frames directly (the
    hold-out does, with one item held out)."""

    def __init__(self, ref: list[dict], targets: list[dict], gaps: list[dict], service_types: list[dict] | None = None,
                 target_count: dict[str, int] | None = None, specific_rules: set[str] | None = None, k: int = K_NEAREST):
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.ref, self.targets, self.gaps, self.k = list(ref), list(targets), list(gaps), k
        self.service_types = list(service_types or [])
        self.target_count = dict(target_count or {})
        self.specific_rules = set(specific_rules or ())
        self.platforms = {r["platform"] for r in self.ref}
        self.ref_platform = np.array([r["platform"] for r in self.ref])
        self.ref_status_label = [("GAP:" + r["gap_cluster_id"]) if r["status"] == "GAP" else r["status"] for r in self.ref]
        self.ref_target = [target_key(r.get("offering_id"), r.get("sub_offering_id"), r.get("capability_id")) for r in self.ref]
        docs_ref = [_text(r["platform"], r["group_name"], r["template_name"], r["description"]) for r in self.ref]
        self.target_docs = [f"{t['target_name']} {t['target_name']} {t['description']}" for t in self.targets]
        self.gap_docs = [f"{g['candidate_offering']} {g['candidate_offering']} {g['finding']}" for g in self.gaps]
        self.svc_docs = [f"{t['service_type'].replace('_', ' ')} {t['definition']}" for t in self.service_types]
        self.vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True).fit(
            docs_ref + self.target_docs + self.gap_docs + [ENABLING_DEF, SERVICE_DEF] + self.svc_docs)
        self.X = self.vec.transform(docs_ref) if docs_ref else None
        self.C = self.vec.transform(self.target_docs)
        self.G = self.vec.transform(self.gap_docs)
        self.E = self.vec.transform([ENABLING_DEF])
        self.V = self.vec.transform([SERVICE_DEF])
        self.VT = self.vec.transform(self.svc_docs) if self.svc_docs else None
        self.target_offering = np.array([t["offering_id"] for t in self.targets])
        self.target_ids = [t["target_id"] for t in self.targets]
        self.target_by_id = {t["target_id"]: t for t in self.targets}

    # ---- building the precedent ---------------------------------------------------
    @staticmethod
    def precedent_rows(db, statuses=("APPROVED",), exclude_si_id: str | None = None) -> list[dict]:
        return db.execute(
            """
            SELECT m.si_id, s.platform_name AS platform, s.group_name, s.template_name, s.description,
                   m.status, m.offering_id, m.sub_offering_id, m.capability_id, m.gap_cluster_id, m.service_type
              FROM offering.scope_item_mapping m
              JOIN gsim.scope_item s ON s.si_id = m.si_id
             WHERE m.mapping_status = ANY(%s) AND s.lifecycle_status = 'PUBLISHED'
               AND (%s::text IS NULL OR m.si_id <> %s)
             ORDER BY m.si_id
            """,
            (list(statuses), exclude_si_id, exclude_si_id),
        ).fetchall()

    @staticmethod
    def target_rows(db) -> list[dict]:
        return services.targets(db)

    @staticmethod
    def gap_rows(db) -> list[dict]:
        # a retired cluster is history: never suggested for a new decision (D-M3)
        return db.execute(
            "SELECT gap_cluster_id, candidate_offering, finding FROM offering.gap_cluster WHERE is_active ORDER BY gap_cluster_id"
        ).fetchall()

    @staticmethod
    def target_precedent_counts(db, statuses=("APPROVED",), exclude_si_id: str | None = None) -> dict[str, int]:
        """How many approved items deliver each target (primary or secondary
        DELIVERS link): zero means the target is not estimable yet (cold start)."""
        rows = db.execute(
            """
            SELECT coalesce(l.sub_offering_id, l.capability_id) AS target_id, count(DISTINCT l.si_id) AS n
              FROM offering.scope_item_link l
             WHERE l.link_type = 'DELIVERS' AND l.mapping_status = ANY(%(st)s) AND (%(ex)s::text IS NULL OR l.si_id <> %(ex)s)
             GROUP BY 1
            """,
            {"st": list(statuses), "ex": exclude_si_id},
        ).fetchall()
        return {r["target_id"]: r["n"] for r in rows}

    @staticmethod
    def specific_rule_ids(db) -> set[str]:
        return {r["rule_id"] for r in db.execute(
            "SELECT rule_id FROM offering.routing_rule WHERE is_active AND (group_regex IS NOT NULL OR template_regex IS NOT NULL)"
        ).fetchall()}

    @classmethod
    def from_db(cls, db, statuses=("APPROVED",), exclude_si_id: str | None = None) -> "AutoLinker":
        return cls(cls.precedent_rows(db, statuses, exclude_si_id), cls.target_rows(db), cls.gap_rows(db),
                   services.service_types(db), cls.target_precedent_counts(db, statuses, exclude_si_id),
                   cls.specific_rule_ids(db))

    # ---- the decision ---------------------------------------------------------------
    def link(self, db, platform, group, template, description,
             offering_threshold: float | None = None, auto_threshold: float | None = None) -> Suggestion:
        from sklearn.metrics.pairwise import cosine_similarity

        ot = offering_threshold if offering_threshold is not None else offering_threshold_default()
        at = auto_threshold if auto_threshold is not None else auto_threshold_default()
        out = Suggestion(platform=platform, template=template, status=None, offering_id=None, capability_id=None,
                         gap_cluster_id=None, rule_id=None, confidence=0.0, action="REVIEW", reason="")
        if not services.platform_registered(db, platform):
            out.reason = ("Platform not registered — an Administrator registers it under Access → Platforms (one alias row), "
                          "then a routing rule and a new-item case follow")
            return out
        if platform not in self.platforms or self.X is None:
            out.reason = "First scope item on this platform — needs an SME and a routing rule before auto-linking"
            return out
        svc, srule = services.detect_service(db, platform, group, template)
        if svc and svc != services.PRODUCTISED_SERVICE:
            out.status, out.service_type, out.rule_id = "DELIVERY_SERVICE", svc, srule
            out.confidence, out.action = SERVICE_CONFIDENCE, "AUTO_LINK"
            out.reason = f"service rule {srule}: delivery service, no offering"
            return out
        offering, rule = routing.route(db, platform, group, template)
        out.offering_id, out.rule_id, out.routed_offering_id = offering, rule, offering

        q = self.vec.transform([_text(platform, group, template, description)])
        s = cosine_similarity(q, self.X).ravel() * np.where(self.ref_platform == platform, 1.0, 0.6)
        top = np.argsort(-s)[: self.k]
        closeness = min(1.0, float(s[top[0]]) / 0.35)
        out.nearest_si_id, out.nearest_similarity = self.ref[int(top[0])]["si_id"], float(s[top[0]])

        # status: precedent votes + definition similarity
        sv: dict[str, float] = defaultdict(float)
        denom = max(float(s[top].sum()), 1e-9)
        for j in top:
            sv[self.ref_status_label[int(j)]] += 0.7 * float(s[j]) / denom * closeness
        cs = cosine_similarity(q, self.C).ravel()
        in_off = (self.target_offering == offering) if offering else np.zeros(len(self.targets), bool)
        gs = cosine_similarity(q, self.G).ravel()
        es = float(cosine_similarity(q, self.E).ravel()[0])
        vs = float(cosine_similarity(q, self.V).ravel()[0])
        mx = max(float(cs.max()), float(gs.max()) if len(gs) else 0.0, es, vs, 1e-9)
        sv["DELIVERY_SERVICE"] += 0.3 * vs / mx
        sv["PRODUCTISED"] += 0.3 * (float(cs[in_off].max()) / mx if in_off.any() else 0.0)
        sv["ENABLING"] += 0.3 * es / mx
        if len(gs):
            gbest = int(np.argmax(gs))
            sv["GAP:" + self.gaps[gbest]["gap_cluster_id"]] += 0.3 * float(gs[gbest]) / mx
        if svc == services.PRODUCTISED_SERVICE:      # the GTM sells this activity
            sv.pop("DELIVERY_SERVICE", None)
            sv["PRODUCTISED"] += 1.0
        if rule in self.specific_rules:               # a topic-specific rule is evidence of a named target
            sv["PRODUCTISED"] += 0.3
        ranked = sorted(sv.items(), key=lambda kv: -kv[1])
        lab, v1 = ranked[0]
        v2 = ranked[1][1] if len(ranked) > 1 else 0.0
        status_conf = min(1.0, v1 * 2) * (v1 - v2) / max(v1, 1e-9)

        if lab == "DELIVERY_SERVICE":
            out.status, out.offering_id = "DELIVERY_SERVICE", None
            if self.VT is not None:
                vt = cosine_similarity(q, self.VT).ravel()
                out.service_type = self.service_types[int(np.argmax(vt))]["service_type"]
            conf = status_conf
        elif lab.startswith("GAP:"):
            out.status, out.gap_cluster_id, out.offering_id = "GAP", lab[4:], None
            conf = status_conf
        elif lab == "ENABLING":
            out.status = "ENABLING"
            out.offering_id = None   # the routed offering is context, not a decision, for set-up work
            conf = status_conf
        else:
            out.status = "PRODUCTISED"
            if not offering:
                out.reason = "Productised work but no routing rule decides the offering"
                out.confidence = round(status_conf, 3)
                return out
            # the target WITHIN the routed offering: for Data Modernization the
            # data products, for every other offering its capabilities
            cv: dict[str, float] = defaultdict(float)
            cand = {self.target_ids[i] for i in range(len(self.targets)) if in_off[i]}
            for j in top:
                t = self.ref_target[int(j)]
                if isinstance(t, str) and t in cand:
                    cv[t] += 0.7 * float(s[j]) / denom * closeness
            cmx = max(float(cs[in_off].max()), 1e-9)
            for i in range(len(self.targets)):
                if in_off[i]:
                    cv[self.target_ids[i]] += 0.3 * float(cs[i]) / cmx
            cr = sorted(cv.items(), key=lambda kv: -kv[1])
            t1, w1 = cr[0]
            w2 = cr[1][1] if len(cr) > 1 else 0.0
            tgt = self.target_by_id[t1]
            out.target_id, out.capability_id, out.sub_offering_id = t1, tgt["capability_id"], tgt["sub_offering_id"]
            conf = status_conf * (0.5 + 0.5 * (w1 - w2) / max(w1, 1e-9))

        out.confidence = round(float(conf), 3)
        if out.status == "PRODUCTISED" and out.target_id:
            out.proposed_secondaries = services.propose_companions(db, out.target_id, platform, f"{template} {description or ''}")
            if not services.platform_in_stack(db, platform, out.offering_id):
                out.action = "REVIEW"
                out.reason = f"routed offering {out.offering_id} is not in the GTM tech stack for {platform}"
                return out
            if self.target_count.get(out.target_id, 0) == 0:
                out.action = "REVIEW"
                kind = "data product" if out.sub_offering_id else "capability"
                out.reason = (f"first scope item for {out.target_id} (currently not estimable) — an SME confirms; "
                              f"confirming makes the {kind} estimable")
                return out
        if conf >= at:
            out.action = "AUTO_LINK"
        elif conf >= ot:
            out.action = "AUTO_OFFERING_CONFIRM_CAPABILITY" if out.status == "PRODUCTISED" else "AUTO_LINK"
        else:
            out.action = "REVIEW"
        out.reason = f"rule {rule}; nearest {out.nearest_si_id} ({out.nearest_similarity:.2f}); confidence {out.confidence}"
        return out


def offering_threshold_default() -> float:
    return offering_threshold()


def auto_threshold_default() -> float:
    return auto_threshold()


def confidence_band(confidence: float) -> str:
    if confidence >= auto_threshold():
        return "H"
    if confidence >= offering_threshold():
        return "M"
    return "L"


def reference_version(db) -> str:
    row = db.execute(
        "SELECT max(mapping_version) AS v FROM offering.scope_item_mapping WHERE origin = 'REFERENCE'"
    ).fetchone()
    return row["v"] or "none"


def ensure_enables(db, si_id: str, actor: str, nearest_si_id: str | None = None, version: str | None = None,
                   mapping_status: str = "APPROVED", reviewed_by: str | None = None, fallback_offering_id: str | None = None) -> int:
    """An ENABLING decision must have at least one ENABLES link (0015
    v_relationship_violations). The links of the kind that no longer fit were
    already removed by the database when the decision was written; this adds
    what an enabling item enables when it has none of its own: what its
    nearest enabling precedent enables (the set-up work is the same work, for
    the same offerings), else the routed offering as context, when the item's
    Platform is in its stack. Returns the rows written."""
    has = db.execute(
        "SELECT 1 FROM offering.scope_item_link WHERE si_id = %s AND link_type = 'ENABLES' AND mapping_status <> 'REJECTED'", (si_id,)).fetchone()
    if has is not None:
        return 0
    ver = version or f"{LINKER_VERSION}@{reference_version(db)}"
    n = 0
    if nearest_si_id:
        n = db.execute(
            """
            INSERT INTO offering.scope_item_link
              (si_id, offering_id, sub_offering_id, capability_id, link_type, confidence, is_primary, mapping_version, mapping_status, origin, proposed_by, reviewed_by, reviewed_at, rationale)
            SELECT %(si)s, x.offering_id, NULL, NULL, 'ENABLES', x.confidence, false, %(ver)s, %(status)s, 'AUTOLINK', %(actor)s,
                   %(rev)s, CASE WHEN %(rev)s::text IS NULL THEN NULL ELSE now() END, 'enables what ' || %(nearest)s || ' enables'
              FROM offering.scope_item_link x
             WHERE x.si_id = %(nearest)s AND x.link_type = 'ENABLES' AND x.mapping_status = 'APPROVED'
               AND offering.platform_in_stack((SELECT platform_name FROM gsim.scope_item WHERE si_id = %(si)s), x.offering_id)
            ON CONFLICT (si_id, offering_id, COALESCE(sub_offering_id, ''), COALESCE(capability_id, ''), link_type) DO UPDATE
               SET mapping_status = EXCLUDED.mapping_status, reviewed_by = EXCLUDED.reviewed_by, reviewed_at = EXCLUDED.reviewed_at
            """,
            {"si": si_id, "ver": ver, "status": mapping_status, "actor": actor, "rev": reviewed_by, "nearest": nearest_si_id},
        ).rowcount
    if n == 0 and fallback_offering_id and services.platform_in_stack(
            db, db.execute("SELECT platform_name FROM gsim.scope_item WHERE si_id = %s", (si_id,)).fetchone()["platform_name"], fallback_offering_id):
        n = db.execute(
            """
            INSERT INTO offering.scope_item_link
              (si_id, offering_id, link_type, confidence, is_primary, mapping_version, mapping_status, origin, proposed_by, reviewed_by, reviewed_at, rationale)
            VALUES (%(si)s, %(off)s, 'ENABLES', 'M', false, %(ver)s, %(status)s, 'AUTOLINK', %(actor)s,
                    %(rev)s, CASE WHEN %(rev)s::text IS NULL THEN NULL ELSE now() END, 'set-up work on the offering the routing rule names')
            ON CONFLICT (si_id, offering_id, COALESCE(sub_offering_id, ''), COALESCE(capability_id, ''), link_type) DO UPDATE
               SET mapping_status = EXCLUDED.mapping_status, reviewed_by = EXCLUDED.reviewed_by, reviewed_at = EXCLUDED.reviewed_at
            """,
            {"si": si_id, "off": fallback_offering_id, "ver": ver, "status": mapping_status, "actor": actor, "rev": reviewed_by},
        ).rowcount
    return n


def write_companion_proposals(db, si_id: str, proposals: list[dict], version: str, actor: str = AUTOLINK_ACTOR) -> list[str]:
    """Companion rules propose; a reviewer decides (AC-M11). Always PROPOSED,
    origin AUTOLINK, confidence M; a row that already exists is left alone."""
    written = []
    for p in proposals:
        row = db.execute(
            """
            INSERT INTO offering.scope_item_link
              (si_id, offering_id, sub_offering_id, capability_id, link_type, confidence, is_primary, mapping_version, mapping_status, origin, proposed_by, rationale)
            VALUES (%s, %s, %s, %s, 'DELIVERS', 'M', false, %s, 'PROPOSED', 'AUTOLINK', %s, %s)
            ON CONFLICT (si_id, offering_id, COALESCE(sub_offering_id, ''), COALESCE(capability_id, ''), link_type) DO NOTHING
            RETURNING coalesce(sub_offering_id, capability_id) AS target_id
            """,
            (si_id, p["offering_id"], p.get("sub_offering_id"), p["capability_id"], version, actor, f"companion rule {p['rule_id']}"),
        ).fetchone()
        if row:
            written.append(row["target_id"])
    return written


_LINKER_CACHE: dict = {}


def cached_linker(db) -> AutoLinker:
    """A fitted linker over the APPROVED decisions, refitted only when they
    change (count or latest review). preview_link is called per keystroke."""
    key = db.execute(
        "SELECT count(*) AS n, max(reviewed_at) AS t FROM offering.scope_item_mapping WHERE mapping_status = 'APPROVED'"
    ).fetchone()
    k = (key["n"], str(key["t"]))
    if _LINKER_CACHE.get("key") != k:
        _LINKER_CACHE["key"], _LINKER_CACHE["linker"] = k, AutoLinker.from_db(db)
    return _LINKER_CACHE["linker"]


def write_policy(action: str) -> tuple[str, str | None, bool]:
    """(mapping_status, reviewed_by, capability_confirmed) for an action —
    the one place the pinned policy of PLAN.md §32.4 lives."""
    if action == "REVIEW":
        return "PROPOSED", None, True
    if action == "AUTO_OFFERING_CONFIRM_CAPABILITY":
        return "APPROVED", AUTOLINK_ACTOR, False
    return "APPROVED", AUTOLINK_ACTOR, True


def apply(db, si_id: str, actor: str, linker: AutoLinker | None = None) -> dict:
    """Link one published Scope Item that has no decision yet. Returns what was
    written (or why nothing was). Never overwrites an existing row: a person's
    or the reference's decision stands."""
    existing = db.execute("SELECT si_id FROM offering.scope_item_mapping WHERE si_id = %s", (si_id,)).fetchone()
    if existing:
        return {"si_id": si_id, "action": "ALREADY_LINKED", "written": False}
    item = db.execute(
        "SELECT platform_name, group_name, template_name, description FROM gsim.scope_item WHERE si_id = %s", (si_id,)
    ).fetchone()
    if item is None:
        return {"si_id": si_id, "action": "NO_SUCH_ITEM", "written": False}
    linker = linker or AutoLinker.from_db(db)
    sg = linker.link(db, item["platform_name"], item["group_name"], item["template_name"], item["description"])
    version = f"{LINKER_VERSION}@{reference_version(db)}"
    outcome = {**sg.as_dict(), "si_id": si_id, "written": False}
    if sg.action == "REVIEW" and sg.reason and "not in the GTM tech stack" in sg.reason:
        # the routed offering is outside the Platform's stack: trg_check_mapping would refuse the
        # row and take the whole publication down with it. The item stays on the worklist
        # (offering.v_dq_items_without_decision) for a person (QA 2026-10-07, PLAN.md §41 O7).
        outcome["reason"] = sg.reason
        return outcome
    if sg.status is None or (sg.status == "PRODUCTISED" and not sg.offering_id):
        # an unregistered or unprecedented Platform, or productised work no
        # rule routes: nothing to write (a productised row needs an offering),
        # and the item is listed under offering.v_dq_items_without_decision
        # until a person decides
        outcome["reason"] = sg.reason or outcome.get("reason")
        return outcome
    status, reviewed_by, confirmed = write_policy(sg.action)
    db.execute(
        """
        INSERT INTO offering.scope_item_mapping
          (si_id, status, offering_id, sub_offering_id, capability_id, gap_cluster_id, service_type, confidence, method, rule_id,
           decision_status, mapping_version, rationale, capability_confirmed, mapping_status, origin, proposed_by, reviewed_by, reviewed_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'FINAL', %s, %s, %s, %s, 'AUTOLINK', %s, %s,
                CASE WHEN %s::text IS NULL THEN NULL ELSE now() END)
        """,
        (si_id, sg.status, sg.offering_id, sg.sub_offering_id, sg.capability_id, sg.gap_cluster_id, sg.service_type,
         confidence_band(sg.confidence), sg.action if sg.action != "REVIEW" else "AUTO_LINK", None, version, sg.reason,
         confirmed, status, AUTOLINK_ACTOR, reviewed_by, reviewed_by),
    )
    # an enabling item enables what its nearest enabling precedent enables
    if sg.status == "ENABLING":
        outcome["enables_written"] = ensure_enables(db, si_id, AUTOLINK_ACTOR, nearest_si_id=sg.nearest_si_id, version=version,
                                                    mapping_status=status, reviewed_by=reviewed_by, fallback_offering_id=sg.routed_offering_id)
        if outcome["enables_written"] == 0:
            # an enabling decision with nothing it enables cannot stand (R-rules); the item goes to a person
            db.execute("DELETE FROM offering.scope_item_mapping WHERE si_id = %s", (si_id,))
            outcome["reason"] = f"{sg.reason}; enabling, but no offering to enable could be found for a person to confirm"
            outcome["action"] = "REVIEW"
            return outcome
    # companion proposals: a reviewer's worklist, never a rail
    if sg.proposed_secondaries:
        outcome["companions_proposed"] = write_companion_proposals(db, si_id, sg.proposed_secondaries, version)
    outcome["written"] = True
    outcome["mapping_status"] = status
    return outcome
