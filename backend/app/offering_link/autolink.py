"""The auto-linker: status and capability for a new Scope Item (PLAN.md §31.2.4, §31.2.8 d).

A port of the mapping contract's autolink.py, reading its precedent from the
database instead of a CSV. Decision order, deterministic for the same inputs
and the same approved precedent set:

  1. Platform guard   the Platform must exist in the precedent set, else REVIEW
                      with no offering (publication already refuses a Platform
                      the master does not have; this is the second fence).
  2. Offering         mapping.route_offering() — the rule, never the model.
  3. Status           PRODUCTISED / ENABLING / GAP from the five nearest linked
                      items (weighted by similarity, scaled by how close the
                      nearest is) plus how the text reads against the capability
                      descriptions inside the routed offering, the gap findings
                      and the enabling definition.
  4. Capability       the best capability WITHIN the routed offering, by the
                      same precedent-plus-text vote.
  5. Action           confidence >= AUTO_THRESHOLD      AUTO_LINK
                      OFFERING_THRESHOLD..AUTO          AUTO_OFFERING_CONFIRM_CAPABILITY (productised)
                                                        or AUTO_LINK (enabling / gap)
                      below OFFERING_THRESHOLD          REVIEW, suggestion pre-filled

The hold-out gates the contract ships (0 auto-links to a wrong offering;
>= 97 % / >= 95 % auto-saved precision; >= 95 % full auto-link precision at
>= 35 % auto-saved) were measured against exactly this algorithm with
scikit-learn's TF-IDF; qa/offering_map/holdout.py re-measures it here.

`apply` writes the row the action calls for (PLAN.md §31.6 D-B1, approved):
AUTO_LINK rows are APPROVED with origin AUTOLINK and reviewed_by 'autolink' so
a person can confirm or overturn them; AUTO_OFFERING_CONFIRM_CAPABILITY rows
are APPROVED with capability_confirmed = false; REVIEW writes a PROPOSED row
carrying the suggestion, which reaches no rail.
"""
from __future__ import annotations

import os
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from . import routing

AUTOLINK_ACTOR = "autolink"
LINKER_VERSION = "AUTOLINK-v1"
K_NEAREST = 5

# The enabling definition the contract uses: the vocabulary of platform set-up.
ENABLING_DEF = (
    "setup configuration provisioning account setup org setup business unit user access permission sets permission set groups "
    "profiles roles sharing rules single sign-on SSO license edition readiness verification installation environment deployment "
    "model runtime network VPN private space certificate TLS gateway policy monitoring logging testing MUnit performance load "
    "training data kit sender authentication domain IP warming home pages lightning apps mobile app duplicate rules files activity"
)


def auto_threshold() -> float:
    return float(os.environ.get("ESTIMATOR_AUTOLINK_AUTO_THRESHOLD") or 0.75)


def offering_threshold() -> float:
    return float(os.environ.get("ESTIMATOR_AUTOLINK_OFFERING_THRESHOLD") or 0.60)


def _text(platform, group, template, description) -> str:
    return f"{platform} | {group} | {template} | {template} | {str(description or '')[:500]}"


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
    nearest_si_id: str | None = None
    nearest_similarity: float = 0.0

    def as_dict(self) -> dict:
        return {
            "status": self.status, "offering_id": self.offering_id, "capability_id": self.capability_id,
            "gap_cluster_id": self.gap_cluster_id, "rule_id": self.rule_id, "confidence": self.confidence,
            "action": self.action, "reason": self.reason, "nearest_si_id": self.nearest_si_id,
        }


class AutoLinker:
    """Fit once over the precedent set; `link` many times. Build with
    `from_db(db)` for the approved precedent, or pass the frames directly (the
    hold-out does, with one item held out)."""

    def __init__(self, ref: list[dict], caps: list[dict], gaps: list[dict], k: int = K_NEAREST):
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.ref, self.caps, self.gaps, self.k = list(ref), list(caps), list(gaps), k
        self.platforms = {r["platform"] for r in self.ref}
        self.ref_platform = np.array([r["platform"] for r in self.ref])
        self.ref_status_label = [("GAP:" + r["gap_cluster_id"]) if r["status"] == "GAP" else r["status"] for r in self.ref]
        docs_ref = [_text(r["platform"], r["group_name"], r["template_name"], r["description"]) for r in self.ref]
        self.cap_docs = [f"{c['capability_name']} {c['capability_name']} {c['description']}" for c in self.caps]
        self.gap_docs = [f"{g['candidate_offering']} {g['candidate_offering']} {g['finding']}" for g in self.gaps]
        self.vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True).fit(
            docs_ref + self.cap_docs + self.gap_docs + [ENABLING_DEF])
        self.X = self.vec.transform(docs_ref) if docs_ref else None
        self.C = self.vec.transform(self.cap_docs)
        self.G = self.vec.transform(self.gap_docs)
        self.E = self.vec.transform([ENABLING_DEF])
        self.cap_offering = np.array([c["gtm_offering_id"] for c in self.caps])
        self.cap_ids = [c["capability_id"] for c in self.caps]

    # ---- building the precedent ---------------------------------------------------
    @staticmethod
    def precedent_rows(db, statuses=("APPROVED",), exclude_si_id: str | None = None) -> list[dict]:
        return db.execute(
            """
            SELECT l.si_id, s.platform_name AS platform, s.group_name, s.template_name, s.description,
                   l.link_status AS status, l.gtm_offering_id AS offering_id, l.capability_id, l.gap_cluster_id
              FROM mapping.scope_item_offering_link l
              JOIN gsim.scope_item s ON s.si_id = l.si_id
             WHERE l.mapping_status::text = ANY(%s) AND s.lifecycle_status = 'PUBLISHED'
               AND (%s::text IS NULL OR l.si_id <> %s)
             ORDER BY l.si_id
            """,
            (list(statuses), exclude_si_id, exclude_si_id),
        ).fetchall()

    @staticmethod
    def capability_rows(db) -> list[dict]:
        return db.execute(
            "SELECT capability_id, gtm_offering_id, capability_name, description FROM offref.gtm_offering_capability ORDER BY capability_id"
        ).fetchall()

    @staticmethod
    def gap_rows(db) -> list[dict]:
        return db.execute(
            "SELECT gap_cluster_id, candidate_offering, finding FROM mapping.offering_gap_cluster ORDER BY gap_cluster_id"
        ).fetchall()

    @classmethod
    def from_db(cls, db, statuses=("APPROVED",), exclude_si_id: str | None = None) -> "AutoLinker":
        return cls(cls.precedent_rows(db, statuses, exclude_si_id), cls.capability_rows(db), cls.gap_rows(db))

    # ---- the decision ---------------------------------------------------------------
    def link(self, db, platform, group, template, description,
             offering_threshold: float | None = None, auto_threshold: float | None = None) -> Suggestion:
        from sklearn.metrics.pairwise import cosine_similarity

        ot = offering_threshold if offering_threshold is not None else offering_threshold_default()
        at = auto_threshold if auto_threshold is not None else auto_threshold_default()
        out = Suggestion(platform=platform, template=template, status=None, offering_id=None, capability_id=None,
                         gap_cluster_id=None, rule_id=None, confidence=0.0, action="REVIEW", reason="")
        if platform not in self.platforms or self.X is None:
            out.reason = "Platform not in the linked library — needs a person, and possibly a new routing rule"
            return out
        offering, rule = routing.route(db, platform, group, template)
        out.offering_id, out.rule_id = offering, rule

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
        in_off = (self.cap_offering == offering) if offering else np.zeros(len(self.caps), bool)
        gs = cosine_similarity(q, self.G).ravel()
        es = float(cosine_similarity(q, self.E).ravel()[0])
        mx = max(float(cs.max()), float(gs.max()), es, 1e-9)
        sv["PRODUCTISED"] += 0.3 * (float(cs[in_off].max()) / mx if in_off.any() else 0.0)
        sv["ENABLING"] += 0.3 * es / mx
        gbest = int(np.argmax(gs))
        sv["GAP:" + self.gaps[gbest]["gap_cluster_id"]] += 0.3 * float(gs[gbest]) / mx
        ranked = sorted(sv.items(), key=lambda kv: -kv[1])
        lab, v1 = ranked[0]
        v2 = ranked[1][1] if len(ranked) > 1 else 0.0
        status_conf = min(1.0, v1 * 2) * (v1 - v2) / max(v1, 1e-9)

        if lab.startswith("GAP:"):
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
            cv: dict[str, float] = defaultdict(float)
            cand = [self.cap_ids[i] for i in range(len(self.caps)) if in_off[i]]
            for j in top:
                c = self.ref[int(j)]["capability_id"]
                if isinstance(c, str) and c in cand:
                    cv[c] += 0.7 * float(s[j]) / denom * closeness
            cmx = max(float(cs[in_off].max()), 1e-9)
            for i in range(len(self.caps)):
                if in_off[i]:
                    cv[self.cap_ids[i]] += 0.3 * float(cs[i]) / cmx
            cr = sorted(cv.items(), key=lambda kv: -kv[1])
            c1, w1 = cr[0]
            w2 = cr[1][1] if len(cr) > 1 else 0.0
            out.capability_id = c1
            conf = status_conf * (0.5 + 0.5 * (w1 - w2) / max(w1, 1e-9))

        out.confidence = round(float(conf), 3)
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
        "SELECT max(mapping_version) AS v FROM mapping.scope_item_offering_link WHERE origin = 'REFERENCE'"
    ).fetchone()
    return row["v"] or "none"


def sync_secondary(db, si_id: str, link_status: str, actor: str, nearest_si_id: str | None = None,
                   version: str | None = None, mapping_status: str = "APPROVED", reviewed_by: str | None = None) -> None:
    """Make the secondary rows fit a decision that was just (re)written.
    Secondary DELIVERS rows belong to a PRODUCTISED decision and ENABLES rows
    to an ENABLING one; the rows of the other kind are REJECTED, never deleted,
    so the history keeps them. An ENABLING decision with no ENABLES rows of its
    own inherits them from its nearest enabling precedent, as apply() does."""
    stale = {"PRODUCTISED": ["ENABLES"], "ENABLING": ["DELIVERS"], "GAP": ["DELIVERS", "ENABLES"]}[link_status]
    db.execute(
        """
        UPDATE mapping.scope_item_offering_link_secondary
           SET mapping_status = 'REJECTED', reviewed_by = %s, reviewed_at = now()
         WHERE si_id = %s AND link_type = ANY(%s) AND mapping_status <> 'REJECTED'
        """,
        (actor, si_id, stale),
    )
    if link_status == "ENABLING" and nearest_si_id:
        has = db.execute(
            "SELECT 1 FROM mapping.scope_item_offering_link_secondary WHERE si_id = %s AND link_type = 'ENABLES' AND mapping_status <> 'REJECTED'",
            (si_id,)).fetchone()
        if has is None:
            db.execute(
                """
                INSERT INTO mapping.scope_item_offering_link_secondary
                  (si_id, gtm_offering_id, capability_id, link_type, confidence, mapping_version, mapping_status, origin, proposed_by, reviewed_by, reviewed_at)
                SELECT %(si)s, x.gtm_offering_id, NULL, 'ENABLES', x.confidence, %(ver)s, %(status)s, 'AUTOLINK', %(actor)s,
                       %(rev)s, CASE WHEN %(rev)s::text IS NULL THEN NULL ELSE now() END
                  FROM mapping.scope_item_offering_link_secondary x
                 WHERE x.si_id = %(nearest)s AND x.link_type = 'ENABLES' AND x.mapping_status = 'APPROVED'
                ON CONFLICT (si_id, gtm_offering_id, link_type, coalesce(capability_id, '')) DO UPDATE
                   SET mapping_status = EXCLUDED.mapping_status, reviewed_by = EXCLUDED.reviewed_by, reviewed_at = EXCLUDED.reviewed_at
                """,
                {"si": si_id, "ver": version or f"{LINKER_VERSION}@{reference_version(db)}", "status": mapping_status,
                 "actor": actor, "rev": reviewed_by, "nearest": nearest_si_id},
            )


_LINKER_CACHE: dict = {}


def cached_linker(db) -> AutoLinker:
    """A fitted linker over the APPROVED decisions, refitted only when they
    change (count or latest review). preview_link is called per keystroke."""
    key = db.execute(
        "SELECT count(*) AS n, max(reviewed_at) AS t FROM mapping.scope_item_offering_link WHERE mapping_status = 'APPROVED'"
    ).fetchone()
    k = (key["n"], str(key["t"]))
    if _LINKER_CACHE.get("key") != k:
        _LINKER_CACHE["key"], _LINKER_CACHE["linker"] = k, AutoLinker.from_db(db)
    return _LINKER_CACHE["linker"]


def apply(db, si_id: str, actor: str, linker: AutoLinker | None = None) -> dict:
    """Link one published Scope Item that has no decision yet. Returns what was
    written (or why nothing was). Never overwrites an existing row: a person's
    or the reference's decision stands."""
    existing = db.execute("SELECT si_id FROM mapping.scope_item_offering_link WHERE si_id = %s", (si_id,)).fetchone()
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
    if sg.status is None or (sg.status == "PRODUCTISED" and not sg.offering_id):
        # no precedent for the Platform, or productised work no rule routes:
        # nothing to write (a productised row needs an offering), and the item
        # is listed under dq.v_items_without_offering_link until a person decides
        outcome["reason"] = sg.reason or outcome.get("reason")
        return outcome
    if sg.action == "REVIEW":
        status, reviewed_by, confirmed = "PROPOSED", None, True
    elif sg.action == "AUTO_OFFERING_CONFIRM_CAPABILITY":
        status, reviewed_by, confirmed = "APPROVED", AUTOLINK_ACTOR, False
    else:
        status, reviewed_by, confirmed = "APPROVED", AUTOLINK_ACTOR, True
    db.execute(
        """
        INSERT INTO mapping.scope_item_offering_link
          (si_id, link_status, gtm_offering_id, capability_id, gap_cluster_id, confidence, method, rule_id,
           mapping_version, rationale, capability_confirmed, mapping_status, origin, proposed_by, reviewed_by, reviewed_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'AUTOLINK', %s, %s,
                CASE WHEN %s::text IS NULL THEN NULL ELSE now() END)
        """,
        (si_id, sg.status, sg.offering_id, sg.capability_id, sg.gap_cluster_id, confidence_band(sg.confidence),
         sg.action if sg.action != "REVIEW" else "AUTO_LINK", None, version, sg.reason, confirmed, status,
         AUTOLINK_ACTOR, reviewed_by, reviewed_by),
    )
    # an enabling item enables what its nearest enabling precedent enables:
    # the set-up work is the same work, for the same offerings
    if sg.status == "ENABLING":
        db.execute(
            """
            INSERT INTO mapping.scope_item_offering_link_secondary
              (si_id, gtm_offering_id, capability_id, link_type, confidence, mapping_version, mapping_status, origin, proposed_by, reviewed_by, reviewed_at)
            SELECT %(si)s, x.gtm_offering_id, NULL, 'ENABLES', x.confidence, %(ver)s, %(status)s, 'AUTOLINK', %(actor)s,
                   %(rev)s, CASE WHEN %(rev)s::text IS NULL THEN NULL ELSE now() END
              FROM mapping.scope_item_offering_link_secondary x
             WHERE x.si_id = %(nearest)s AND x.link_type = 'ENABLES' AND x.mapping_status = 'APPROVED'
            ON CONFLICT DO NOTHING
            """,
            {"si": si_id, "ver": version, "status": status, "actor": AUTOLINK_ACTOR, "rev": reviewed_by, "nearest": sg.nearest_si_id},
        )
    outcome["written"] = True
    outcome["mapping_status"] = status
    return outcome
