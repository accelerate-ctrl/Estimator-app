"""The custom-scope scout (PLAN.md §31.3, migration 0017).

Reads every custom line across every estimate — one voice per estimate, its
latest revision — clusters them by normalised (Platform, Group, Template) with
a trigram merge for near-duplicate names, and asks two questions of each
cluster: do enough DISTINCT estimates carry it, and do their descriptions and
scoping guidance describe the same work? A cluster that answers yes to both
becomes one SUBMITTED candidate in the library queue, built from its medoid
line (the member whose text is closest to all the others), with the evidence
beside it for the Administrator who decides. Everything else is WATCHING, with
the reason written down.

Deterministic and reproducible from the rows: the thresholds are printed into
every cluster's evidence, every merge is recorded, nothing is composed (a
blank stays blank), and the offering is only ever PREVIEWED here — the real
decision is made at publication by the same autolink the form uses.

What crosses from someone's estimate into the shared queue (D-A4): the
thirteen fields of the medoid line, counts, hours spread, and the training
view's keyed pseudonym for each owner (0014) — never an estimate name, client
or user id. owner ids are read to COUNT distinct owners and are not stored.

Runs on the jobs connection (estimator_sync), as a step of insight-nightly and
on demand from the console under the same lock. The caller owns the
transaction.
"""
from __future__ import annotations

import hashlib
import os
import statistics
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

from psycopg.types.json import Jsonb

from .. import config

ACTOR = "job:custom-scope-scout"
JOB_NAME = "custom-scope-scout"
SCOUT_VERSION = "SCOUT-v1"


# ---- settings (D-A1, D-A2): environment, with the plan's defaults -------------------

def _setting(name: str, default: float) -> float:
    raw = (os.environ.get(name) or "").strip()
    return float(raw) if raw else default


def settings() -> dict:
    return {
        "min_estimates": int(_setting("ESTIMATOR_SCOUT_MIN_ESTIMATES", 5)),
        # trigram similarity of the COMPACT keys (govern.scout_key) that merges two Templates
        # within one Platform and Group. 0.85 merges a plural ("Rollups", 0.89) and leaves a
        # different item ("Statement Archive", 0.21) alone — see BUILD_LOG v1.26.0
        "key_similarity": _setting("ESTIMATOR_SCOUT_KEY_SIMILARITY", 0.85),
        "medoid_floor": _setting("ESTIMATOR_SCOUT_MEDOID_FLOOR", 0.45),
        "pairwise_floor": _setting("ESTIMATOR_SCOUT_PAIRWISE_FLOOR", 0.55),
        "existing_template_similarity": _setting("ESTIMATOR_SCOUT_EXISTING_TEMPLATE", 0.85),
        "existing_description_similarity": _setting("ESTIMATOR_SCOUT_EXISTING_DESCRIPTION", 0.60),
    }


# ---- the one normalisation, as the database defines it -------------------------------
# govern.scout_norm / govern.scout_key are the definition; these mirror them so
# the clustering can run in memory. test_scout asserts the two agree.

def norm(text: str | None) -> str:
    import re
    import unicodedata
    s = unicodedata.normalize("NFKD", (text or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def compact(text: str | None) -> str:
    return norm(text).replace(" ", "")


def trigram_similarity(a: str, b: str) -> float:
    """pg_trgm's similarity for a single word: trigrams of '  w ' (two leading
    blanks, one trailing), |A ∩ B| / |A ∪ B|. Identical to the database for the
    compact keys, which carry no spaces or punctuation."""
    def grams(w: str) -> set[str]:
        if not w:
            return set()
        p = "  " + w + " "
        return {p[i:i + 3] for i in range(len(p) - 2)}
    ga, gb = grams(a), grams(b)
    if not ga and not gb:
        return 1.0
    return len(ga & gb) / len(ga | gb) if (ga | gb) else 0.0


def fingerprint(platform: str, group_norm: str, template_norm: str) -> str:
    return hashlib.sha256(f"{platform}|{group_norm}|{template_norm}".encode("utf-8")).hexdigest()


def quarter(value) -> Decimal:
    """Round to the quarter hour, half up, as a Decimal with two places."""
    d = Decimal(str(value))
    return (d * 4).quantize(Decimal("1"), rounding=ROUND_HALF_UP) / 4


# ---- step 1: the candidates --------------------------------------------------------------

def custom_lines(conn) -> list[dict]:
    """Every custom line (line_kind CUSTOM, si_id NULL) in the LATEST revision
    of each estimate, with its owner (for counting only) and the keyed
    pseudonym (for the record)."""
    pepper = config.dataset_pepper()
    return conn.execute(
        """
        SELECT l.line_id, e.estimate_id, e.owner_user_id, r.status AS revision_status, r.revision_id,
               CASE WHEN %(pepper)s::text IS NULL THEN NULL
                    ELSE encode(hmac(e.owner_user_id, %(pepper)s::text, 'sha256'), 'hex') END AS owner_hash,
               l.snap_platform, l.snap_group, l.snap_template_name, l.snap_description, l.snap_assumptions,
               l.snap_estimating_factor, l.snap_role, l.snap_level_1_hours, l.snap_level_2_hours, l.snap_level_3_hours,
               l.snap_scoping_guidance, l.snap_scoping_questions, l.selected_complexity, l.quantity,
               govern.scout_norm(l.snap_group) AS group_norm, govern.scout_norm(l.snap_template_name) AS template_norm,
               govern.scout_key(l.snap_template_name) AS template_key
          FROM estimate.estimate_line l
          JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
          JOIN estimate.estimate e ON e.estimate_id = r.estimate_id
         WHERE l.line_kind = 'CUSTOM' AND l.si_id IS NULL
           AND r.revision_id = (SELECT lr.revision_id FROM estimate.estimate_revision lr
                                 WHERE lr.estimate_id = e.estimate_id ORDER BY lr.revision_no DESC LIMIT 1)
         ORDER BY e.estimate_id, l.line_no
        """,
        {"pepper": pepper},
    ).fetchall()


# ---- step 2: clustering by key, with the trigram merge ----------------------------------

def cluster_lines(lines: list[dict], key_similarity: float) -> list[dict]:
    """Groups of lines sharing a Platform, a normalised Group and a Template
    whose compact keys are equal or near-duplicates (union-find over the
    distinct keys of one Platform/Group). Each group records its canonical
    key (the most frequent one) and every merge it made."""
    by_pg: dict[tuple, list[dict]] = {}
    for ln in lines:
        by_pg.setdefault((ln["snap_platform"], ln["group_norm"]), []).append(ln)
    out = []
    for (platform, group_norm), members in by_pg.items():
        keys = sorted({m["template_key"] for m in members})
        parent = {k: k for k in keys}

        def find(k):
            while parent[k] != k:
                parent[k] = parent[parent[k]]
                k = parent[k]
            return k

        merges = []
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                sim = trigram_similarity(a, b)
                if a != b and sim >= key_similarity:
                    ra, rb = find(a), find(b)
                    if ra != rb:
                        parent[rb] = ra
                        merges.append({"a": a, "b": b, "similarity": round(sim, 4)})
        groups: dict[str, list[dict]] = {}
        for m in members:
            groups.setdefault(find(m["template_key"]), []).append(m)
        for root, ms in groups.items():
            counts = Counter(m["template_key"] for m in ms)
            canonical_key = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
            # the spelling the cluster is named by: the most frequent one of that key,
            # ties by text — never the first member's by chance
            spellings = Counter(m["template_norm"] for m in ms if m["template_key"] == canonical_key)
            canonical_norm = sorted(spellings.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
            canonical = {"template_norm": canonical_norm}
            group_merges = [x for x in merges if find(x["a"]) == root]
            # spellings that normalise to one key ("Roll-up" / "rollup") are recorded too:
            # a merge the normalisation made, not the trigram test
            variants = sorted({m["template_norm"] for m in ms})
            out.append({"platform": platform, "group_norm": group_norm, "template_norm": canonical["template_norm"],
                        "template_key": canonical_key, "members": ms, "merges": group_merges,
                        "variants": variants if len(variants) > 1 else []})
    return out


# ---- step 3: the semantic check ----------------------------------------------------------

def _tfidf(docs: list[str]):
    """The autolinker's TF-IDF settings; None when the texts have no vocabulary
    at all (every word a stop word — sklearn raises rather than returning an
    empty matrix). The English stop list is dropped first, so a short phrase of
    common words still compares; only a truly empty vocabulary gives up."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    for stop in ("english", None):
        try:
            return TfidfVectorizer(stop_words=stop, ngram_range=(1, 2), sublinear_tf=True).fit_transform(docs)
        except ValueError:
            continue
    return None


def member_text(m: dict) -> str:
    return " ".join(x for x in (m.get("snap_description"), m.get("snap_scoping_guidance")) if x).strip()


def semantic(members: list[dict], medoid_floor: float, pairwise_floor: float, min_estimates: int) -> dict:
    """The medoid, each member's similarity to it, the agreeing members' mean
    pairwise similarity, and the verdict. Texts are description ‖ scoping
    guidance on the autolinker's TF-IDF settings. Members with no text at all
    cannot agree with anything and are held out as divergent."""
    texts = [member_text(m) for m in members]
    idx_with_text = [i for i, t in enumerate(texts) if t]
    result = {"medoid_index": None, "similarities": [1.0] * len(members), "agreeing": [], "diverging": [],
              "pairwise_mean": None, "consistent": False, "reason": None}
    if not idx_with_text:
        result["diverging"] = list(range(len(members)))
        result["reason"] = "no descriptions or scoping guidance to compare"
        return result
    if len(idx_with_text) == 1:
        i = idx_with_text[0]
        result.update(medoid_index=i, agreeing=[i], diverging=[j for j in range(len(members)) if j != i], pairwise_mean=1.0,
                      similarities=[1.0 if j == i else 0.0 for j in range(len(members))])
    else:
        from sklearn.metrics.pairwise import cosine_similarity
        docs = [texts[i] for i in idx_with_text]
        X = _tfidf(docs)
        if X is None:
            # texts made only of stop words carry no comparable word
            result["diverging"] = list(range(len(members)))
            result["similarities"] = [0.0] * len(members)
            result["reason"] = "the descriptions carry no comparable words"
            return result
        S = cosine_similarity(X)
        n = len(docs)
        means = [(S[i].sum() - 1.0) / (n - 1) for i in range(n)]
        mi = max(range(n), key=lambda i: (means[i], -i))
        medoid = idx_with_text[mi]
        sims = {idx_with_text[i]: float(S[mi][i]) for i in range(n)}
        agreeing = [j for j in idx_with_text if sims[j] >= medoid_floor]
        diverging = [j for j in range(len(members)) if j not in agreeing]
        ag_local = [idx_with_text.index(j) for j in agreeing]
        if len(ag_local) >= 2:
            pairs = [float(S[a][b]) for x, a in enumerate(ag_local) for b in ag_local[x + 1:]]
            pairwise = sum(pairs) / len(pairs)
        else:
            pairwise = 1.0
        result.update(medoid_index=medoid, agreeing=agreeing, diverging=diverging, pairwise_mean=round(pairwise, 4),
                      similarities=[round(sims.get(j, 0.0), 4) for j in range(len(members))])
    agreeing_estimates = {members[j]["estimate_id"] for j in result["agreeing"]}
    all_estimates = {m["estimate_id"] for m in members}
    if result["pairwise_mean"] is not None and result["pairwise_mean"] < pairwise_floor:
        result["reason"] = (f"{len(all_estimates)} estimates, descriptions agree at {result['pairwise_mean']:.2f} "
                            f"— below the {pairwise_floor:.2f} floor")
    elif len(agreeing_estimates) < min_estimates:
        result["reason"] = f"{len(agreeing_estimates)} of {len(all_estimates)} estimates agree; {min_estimates} needed"
    else:
        result["consistent"] = True
    return result


# ---- step 4: an existing home ------------------------------------------------------------

def existing_home(conn, platform: str, template_key: str, medoid_text: str, members: list[dict], s: dict) -> tuple[str | None, str | None, dict]:
    """(matched_si_id, possible_si_id, detail). A published item of the same
    Platform whose Template is a near-duplicate (trigram on compact keys) AND
    whose description agrees with the medoid's text is the cluster's home. A
    near-duplicate name whose description does not agree is only a 'possible'
    pointer, which the candidate carries as possible_existing_si_id."""
    rows = conn.execute(
        """
        SELECT si_id, template_name, description,
               similarity(govern.scout_key(template_name), %(key)s) AS template_similarity
          FROM gsim.scope_item
         WHERE platform_name = %(platform)s AND lifecycle_status = 'PUBLISHED'
           AND similarity(govern.scout_key(template_name), %(key)s) >= %(floor)s
         ORDER BY template_similarity DESC, si_id
         LIMIT 5
        """,
        {"key": template_key, "platform": platform, "floor": s["existing_template_similarity"]},
    ).fetchall()
    if not rows:
        return None, None, {"checked": 0}
    from sklearn.metrics.pairwise import cosine_similarity
    docs = [medoid_text] + [r["description"] or "" for r in rows] + [member_text(m) for m in members]
    X = _tfidf(docs)
    sims = cosine_similarity(X[0], X[1:1 + len(rows)])[0] if (medoid_text and X is not None) else [0.0] * len(rows)
    scored = [{"si_id": r["si_id"], "template_similarity": round(float(r["template_similarity"]), 4),
               "description_similarity": round(float(sims[i]), 4)} for i, r in enumerate(rows)]
    best = max(scored, key=lambda x: (x["description_similarity"], x["template_similarity"]))
    detail = {"checked": len(rows), "nearest": scored[:3]}
    if best["description_similarity"] >= s["existing_description_similarity"]:
        return best["si_id"], None, detail
    return None, scored[0]["si_id"], detail


def key_in_queue(conn, platform: str, group: str, template: str, own_candidate_id) -> dict | None:
    return conn.execute(
        """
        SELECT candidate_id, status, created_by FROM govern.scope_item_candidate
         WHERE platform_name = %s AND lower(group_name) = lower(%s) AND lower(template_name) = lower(%s)
           AND status NOT IN ('REJECTED','PUBLISHED')
           AND (%s::uuid IS NULL OR candidate_id <> %s::uuid)
         ORDER BY created_at LIMIT 1
        """,
        (platform, group, template, own_candidate_id, own_candidate_id),
    ).fetchone()


# ---- step 5: the proposal ------------------------------------------------------------------

def _mode(values):
    """The most frequent value; ties broken by text, a blank (None) losing to any
    text so a factor stated by some members is never out-voted by silence."""
    counted = Counter(values)
    if not counted:
        return None
    top = max(counted.values())
    return sorted((k for k, v in counted.items() if v == top), key=lambda k: (k is None, k or ""))[0]


def hours_profile(members: list[dict]) -> dict:
    prof = {}
    for tier in (1, 2, 3):
        vals = sorted(float(m[f"snap_level_{tier}_hours"]) for m in members)
        q = statistics.quantiles(vals, n=4) if len(vals) >= 2 else [vals[0], vals[0], vals[0]]
        prof[f"level_{tier}"] = {"median": float(quarter(statistics.median(vals))), "q1": round(q[0], 2), "q3": round(q[2], 2),
                                 "min": vals[0], "max": vals[-1]}
    return prof


def propose(conn, cluster_id, platform: str, medoid: dict, members: list[dict], prof: dict, possible_si_id: str | None, actor: str) -> dict:
    role = _mode(m["snap_role"] for m in members)
    factor = _mode(m["snap_estimating_factor"] for m in members)
    is_new_group = conn.execute(
        "SELECT 1 FROM gsim.scope_item_group WHERE platform_name = %s AND group_name = %s",
        (platform, medoid["snap_group"])).fetchone() is None
    h = [Decimal(str(prof[f"level_{t}"]["median"])) for t in (1, 2, 3)]
    row = conn.execute(
        """
        INSERT INTO govern.scope_item_candidate
          (origin_line_id, status, platform_name, group_name, template_name, description, assumptions,
           estimating_factor, role_name, level_1_hours, level_2_hours, level_3_hours,
           scoping_guidance, scoping_questions, is_new_group, duplicate_natural_key,
           possible_existing_si_id, created_by, designation, scout_cluster_id)
        VALUES (NULL, 'SUBMITTED', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, false, %s, %s, 'PLATFORM_BUILD', %s)
        RETURNING candidate_id
        """,
        (platform, medoid["snap_group"], medoid["snap_template_name"], medoid["snap_description"], medoid["snap_assumptions"],
         factor, role, h[0], h[1], h[2], medoid["snap_scoping_guidance"], medoid["snap_scoping_questions"],
         is_new_group, possible_si_id, actor, cluster_id),
    ).fetchone()
    conn.execute(
        "INSERT INTO audit.audit_event (actor, action, entity, entity_id, detail) VALUES (%s, 'SCOUT_PROPOSE_CANDIDATE', 'govern.scope_item_candidate', %s, %s::jsonb || jsonb_build_object('channel', 'job'))",
        (actor, str(row["candidate_id"]), Jsonb({"cluster_id": str(cluster_id), "template": medoid["snap_template_name"],
                                                 "estimates": len({m["estimate_id"] for m in members})})),
    )
    return {"candidate_id": row["candidate_id"], "role": role, "estimating_factor": factor, "hours": [str(x) for x in h],
            "is_new_group": is_new_group}


def autolink_preview(conn, platform: str, group: str, template: str, description: str | None) -> dict | None:
    """What the offering linker would say at publication — a preview for the
    drawer, never a write (the decision is made when the item exists)."""
    try:
        from ..offering_link import autolink
        sg = autolink.AutoLinker.from_db(conn).link(conn, platform, group, template, description)
        return sg.as_dict()
    except Exception as exc:  # noqa: BLE001 — a preview that cannot be made is recorded, not fatal
        return {"error": f"{type(exc).__name__}: {exc}"[:300]}


# ---- the run -----------------------------------------------------------------------------

def _existing_cluster(conn, platform: str, group_norm: str, keys: set[str], key_similarity: float):
    rows = conn.execute(
        "SELECT * FROM govern.scout_cluster WHERE platform_name = %s AND group_name_norm = %s ORDER BY first_seen_at",
        (platform, group_norm)).fetchall()
    for r in rows:
        rk = r["template_name_norm"].replace(" ", "")
        if any(k == rk or trigram_similarity(k, rk) >= key_similarity for k in keys):
            return r
    return None


def run_scout(conn, actor: str = ACTOR) -> dict:
    s = settings()
    lines = custom_lines(conn)
    groups = cluster_lines(lines, s["key_similarity"])
    summary = {"version": SCOUT_VERSION, "settings": s, "lines_considered": len(lines), "clusters": len(groups),
               "proposed": 0, "watching": 0, "matches_existing": 0, "blocked_duplicate": 0, "dismissed": 0,
               "published": 0, "proposed_already": 0}
    summary["skipped_unknown_platform"] = 0
    seen_cluster_ids = []
    platforms = {r["platform_name"] for r in conn.execute("SELECT platform_name FROM gsim.platform").fetchall()}
    for g in groups:
        if g["platform"] not in platforms:
            # a custom line whose Platform is not the GSIM's (an import's raw text):
            # nothing to cluster against and no row the FK would accept — counted, not written
            summary["skipped_unknown_platform"] += 1
            continue
        members = g["members"]
        keys = {m["template_key"] for m in members}
        existing = _existing_cluster(conn, g["platform"], g["group_norm"], keys, s["key_similarity"])
        if existing is not None and existing["cluster_id"] in seen_cluster_ids:
            # trigram similarity is not transitive: two groups of one run may both
            # be near one existing cluster; the second gets a cluster of its own
            existing = None
        estimates = {m["estimate_id"] for m in members}
        owners = {m["owner_user_id"] for m in members}
        sem = semantic(members, s["medoid_floor"], s["pairwise_floor"], s["min_estimates"])
        medoid = members[sem["medoid_index"]] if sem["medoid_index"] is not None else members[0]
        prof = hours_profile(members)
        roles = Counter(m["snap_role"] for m in members)
        factors = Counter(m["snap_estimating_factor"] or "(blank)" for m in members)
        evidence = {
            "version": SCOUT_VERSION, "settings": s,
            "estimates": len(estimates), "owners": len(owners), "lines": len(members),
            "revision_statuses": dict(Counter(m["revision_status"] for m in members)),
            "merged_keys": g["merges"], "spelling_variants": g["variants"],
            "semantic": {"pairwise_mean": sem["pairwise_mean"],
                         "agreeing_lines": len(sem["agreeing"]), "diverging_lines": len(sem["diverging"]),
                         "agreeing_estimates": len({members[j]["estimate_id"] for j in sem["agreeing"]})},
            "hours": prof,
            "role_agreement": {"role": roles.most_common(1)[0][0], "share": round(roles.most_common(1)[0][1] / len(members), 4)},
            "factor_agreement": {"factor": factors.most_common(1)[0][0], "share": round(factors.most_common(1)[0][1] / len(members), 4)},
        }
        if existing is not None:
            cluster_id = existing["cluster_id"]
            prior = existing["evidence"] or {}
            evidence = {**prior, **evidence}
            status = existing["status"]
        else:
            cluster_id = None
            status = "WATCHING"
        matched_si = existing["matched_si_id"] if existing is not None else None
        candidate_id = existing["candidate_id"] if existing is not None else None
        since_dismissal = existing["estimates_since_dismissal"] if existing is not None else 0
        decision_reason = None

        if status == "PUBLISHED":
            summary["published"] += 1
        elif status == "DISMISSED":
            at = int((existing["evidence"] or {}).get("estimates_at_dismissal", existing["estimates_count"]))
            since_dismissal = max(0, len(estimates) - at)
            decision_reason = f"dismissed by {existing['decided_by']}; +{since_dismissal} estimate(s) since"
            summary["dismissed"] += 1
        elif status == "PROPOSED" and candidate_id is not None:
            cand = conn.execute("SELECT status FROM govern.scope_item_candidate WHERE candidate_id = %s", (candidate_id,)).fetchone()
            if cand is not None and cand["status"] == "REJECTED":
                status = "DISMISSED"
                evidence["estimates_at_dismissal"] = len(estimates)
                decision_reason = "its candidate was rejected"
                summary["dismissed"] += 1
            elif cand is not None and cand["status"] == "PUBLISHED":
                status = "PUBLISHED"
                summary["published"] += 1
            else:
                decision_reason = f"candidate {cand['status'].lower() if cand else 'missing'}; counts refreshed"
                summary["proposed_already"] += 1
        else:
            # WATCHING, MATCHES_EXISTING, BLOCKED_DUPLICATE or new: decide afresh
            matched_si = None
            if len(estimates) < s["min_estimates"]:
                status = "WATCHING"
                decision_reason = f"{len(estimates)} estimate(s); {s['min_estimates']} distinct estimates needed"
            elif not sem["consistent"]:
                status = "WATCHING"
                decision_reason = sem["reason"]
            elif not medoid["snap_description"]:
                status = "WATCHING"
                decision_reason = "the medoid line has no Description, which a candidate requires; nothing is composed"
            else:
                exact = conn.execute(
                    "SELECT si_id FROM gsim.scope_item WHERE platform_name = %s AND lower(group_name) = lower(%s) AND lower(template_name) = lower(%s)",
                    (g["platform"], medoid["snap_group"], medoid["snap_template_name"])).fetchone()
                home, possible, home_detail = existing_home(conn, g["platform"], g["template_key"], member_text(medoid), members, s)
                if exact is not None:
                    home, home_detail = exact["si_id"], {**home_detail, "exact_natural_key": exact["si_id"]}
                evidence["existing_home"] = home_detail
                if home:
                    status, matched_si = "MATCHES_EXISTING", home
                    decision_reason = f"{len(estimates)} estimates re-typed {home}"
                else:
                    taken = key_in_queue(conn, g["platform"], medoid["snap_group"], medoid["snap_template_name"], None)
                    if taken:
                        status = "BLOCKED_DUPLICATE"
                        evidence["blocking_candidate"] = {"candidate_id": str(taken["candidate_id"]), "status": taken["status"], "created_by": taken["created_by"]}
                        decision_reason = f"its natural key is already in the queue ({taken['status']}, by {taken['created_by']})"
                    else:
                        evidence["autolink_preview"] = autolink_preview(conn, g["platform"], medoid["snap_group"], medoid["snap_template_name"], medoid["snap_description"])
                        if cluster_id is None:
                            cluster_id = conn.execute(
                                """INSERT INTO govern.scout_cluster (fingerprint, platform_name, group_name_norm, template_name_norm, evidence)
                                   VALUES (%s, %s, %s, %s, '{}'::jsonb) RETURNING cluster_id""",
                                (fingerprint(g["platform"], g["group_norm"], g["template_norm"]), g["platform"], g["group_norm"], g["template_norm"]),
                            ).fetchone()["cluster_id"]
                        made = propose(conn, cluster_id, g["platform"], medoid, members, prof, possible, actor)
                        candidate_id = made["candidate_id"]
                        evidence["proposal"] = {**{k: v for k, v in made.items() if k != "candidate_id"}, "candidate_id": str(candidate_id)}
                        status = "PROPOSED"
                        decision_reason = f"{len(estimates)} estimates by {len(owners)} builder(s) agree at {sem['pairwise_mean']:.2f}"
                        summary["proposed"] += 1
            if status == "WATCHING":
                summary["watching"] += 1
            elif status == "MATCHES_EXISTING":
                summary["matches_existing"] += 1
            elif status == "BLOCKED_DUPLICATE":
                summary["blocked_duplicate"] += 1
        evidence["reason"] = decision_reason

        if cluster_id is None:
            cluster_id = conn.execute(
                """INSERT INTO govern.scout_cluster (fingerprint, platform_name, group_name_norm, template_name_norm, evidence)
                   VALUES (%s, %s, %s, %s, '{}'::jsonb)
                   ON CONFLICT (fingerprint) DO UPDATE SET last_seen_at = now()
                   RETURNING cluster_id""",
                (fingerprint(g["platform"], g["group_norm"], g["template_norm"]), g["platform"], g["group_norm"], g["template_norm"]),
            ).fetchone()["cluster_id"]
        if status == "PUBLISHED" and existing is not None and existing["status"] == "PUBLISHED":
            # the record of the estimates that invented the item stands; the
            # lines still custom after publication (frozen copies) are counted beside it
            conn.execute(
                "UPDATE govern.scout_cluster SET last_seen_at = now(), evidence = evidence || %s WHERE cluster_id = %s",
                (Jsonb({"custom_lines_remaining": len(members), "reason": "published; founding record kept"}), cluster_id))
            seen_cluster_ids.append(cluster_id)
            continue
        conn.execute(
            """
            UPDATE govern.scout_cluster
               SET status = %(status)s, estimates_count = %(est)s, owners_count = %(own)s, lines_count = %(lines)s,
                   estimates_since_dismissal = %(since)s, medoid_line_id = %(medoid)s, matched_si_id = %(matched)s,
                   candidate_id = %(cand)s, evidence = %(evidence)s, last_seen_at = now()
             WHERE cluster_id = %(id)s
            """,
            {"status": status, "est": len(estimates), "own": len(owners), "lines": len(members), "since": since_dismissal,
             "medoid": medoid["line_id"], "matched": matched_si, "cand": candidate_id,
             "evidence": Jsonb(evidence), "id": cluster_id},
        )
        conn.execute("DELETE FROM govern.scout_cluster_line WHERE cluster_id = %s", (cluster_id,))
        for j, m in enumerate(members):
            conn.execute(
                """INSERT INTO govern.scout_cluster_line (cluster_id, line_id, estimate_id, owner_hash, similarity, diverges)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (cluster_id, m["line_id"], m["estimate_id"], m["owner_hash"], sem["similarities"][j], j in sem["diverging"]),
            )
        seen_cluster_ids.append(cluster_id)
    # a cluster whose lines have all gone (published elsewhere, removed, estimate
    # deleted) keeps its row and its history; it simply stops being refreshed
    summary["clusters_written"] = len(seen_cluster_ids)
    return summary


def main() -> int:
    import json
    import sys
    import psycopg
    from psycopg.rows import dict_row

    from . import _register as register
    from ._signals import stop_on_sigterm
    from . import insight_stats
    stop_on_sigterm()
    with psycopg.connect(config.conninfo(), row_factory=dict_row) as conn:
        conn.execute("SET ROLE estimator_sync")
        conn.commit()
        if not insight_stats.try_lock(conn):
            print("another insight run holds the lock; standing down", file=sys.stderr)
            return 0
        try:
            with register.recorded(conn, JOB_NAME, ACTOR) as run:
                result = run_scout(conn)
                run["summary"] = result
        finally:
            insight_stats.release_lock(conn)
    print(json.dumps(result, default=str, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
