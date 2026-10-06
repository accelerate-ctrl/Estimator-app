"""Auto-linker v2 for new scope items.

Decision order (deterministic for the same inputs and reference data):
  1. Platform guard  - platform must exist in the reference library, else REVIEW.
  1b. Service rules  - service_rules.csv: delivery services (training, testing, discovery, ...) never get an offering.
  2. Offering        - routing_rules.csv (first matching rule). The model never chooses the offering.
  3. Status          - PRODUCTISED / ENABLING / GAP from precedent (similar mapped items) + definitions.
  4. Capability      - best capability WITHIN the routed offering (precedent + capability description).
  5. Action          - >= 0.75 AUTO_LINK; 0.60-0.75 AUTO_OFFERING_CONFIRM_CAPABILITY (productised) or AUTO_LINK (enabling/gap);
                       < 0.60 REVIEW with the suggestion pre-filled. Unknown platform or no rule for productised work -> REVIEW.
"""
from collections import defaultdict
from pathlib import Path
import re
import numpy as np, pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from router import route
from services import detect_service

DATA = Path(__file__).parent / "data"
OFFERING_THRESHOLD = 0.60    # status + offering auto-saved at or above this
CAPABILITY_THRESHOLD = 0.75  # capability also auto-saved at or above this
ENABLING_DEF = ("setup configuration provisioning account setup org setup business unit user access permission sets permission set groups "
                "profiles roles sharing rules single sign-on SSO license edition readiness verification installation environment deployment "
                "model runtime network VPN private space certificate TLS gateway policy monitoring logging testing MUnit performance load "
                "training data kit sender authentication domain IP warming home pages lightning apps mobile app duplicate rules files activity")

def load():
    si = pd.read_csv(DATA / "scope_items.csv"); mp = pd.read_csv(DATA / "mapping.csv")
    caps = load_targets(); gaps = pd.read_csv(DATA / "gap_clusters.csv")
    ref = si.merge(mp, on="si_id")
    ref["target_id"] = ref.sub_offering_id.fillna(ref.capability_id)   # data product for DMOD, else GTM capability
    ref["status_label"] = [("GAP:" + g) if s == "GAP" else s for s, g in ref[["status", "gap_cluster_id"]].values]
    return ref, caps, gaps

SERVICES = pd.read_csv(DATA / "service_types.csv")
COMPANIONS = pd.read_csv(DATA / "companion_rules.csv").fillna("")
ALIAS = pd.read_csv(DATA / "platform_alias.csv"); STACK = pd.read_csv(DATA / "offering_platform_stack.csv")
ROUTING = pd.read_csv(DATA / "routing_rules.csv").fillna("")
SPECIFIC_RULES = set(ROUTING[(ROUTING.group_regex != "") | (ROUTING.template_regex != "")].rule_id)

def in_stack(offering_id, gsim_platform):
    """Platform guard through the registry: the item's GSIM platform -> canonical platform(s) -> offering stack."""
    if gsim_platform in ("Change Management", "Data Migration"): return True
    pids = set(ALIAS[ALIAS.gsim_platform == gsim_platform].platform_id)
    return bool(pids & set(STACK[STACK.offering_id == offering_id].platform_id))

def platform_registered(gsim_platform):
    return gsim_platform in ("Change Management", "Data Migration") or gsim_platform in set(ALIAS.gsim_platform)

def propose_companions(primary_target, platform, text):
    """Secondary links to PROPOSE (never auto-approved): companion rules whose companion offering runs on the platform."""
    out = []
    for r in COMPANIONS[COMPANIONS.active == 1].itertuples():
        pc = r.primary_target
        if not (pc == primary_target or (pc.endswith("*") and primary_target.startswith(pc[:-1]))): continue
        if r.platform_regex and not re.search(r.platform_regex, platform): continue
        if r.text_regex and not re.search(r.text_regex, text, re.I): continue
        off = target_offering(r.companion_target)
        if r.companion_target != primary_target and in_stack(off, platform):
            out.append(dict(**target_fields(r.companion_target), offering_id=off, rule_id=r.rule_id))
    return out
SERVICE_DEF = ("discovery workshop sessions requirements solution design architecture recommend roadmap blueprint strategy ideation prioritization "
               "assessment readiness readout training trainer instructor-led material testing test UAT regression integration testing performance "
               "load deployment activation release migration migrate inventory transition change management stakeholder communication adoption "
               "hypercare consulting guidance coordination advisory oversight runbooks handoff documentation knowledge transfer")

def load_targets():
    """What distinguishes a productised item: a GTM capability for the seven offerings, or - for Data Modernization -
    the data-product offering (all of which sit under the single Data Modernization capability). Columns: target_id, offering_id (the top-level offering), target_name, description, target_type."""
    caps = pd.read_csv(DATA / "capabilities.csv"); caps = caps[caps.offering_id != "OFF-DMOD"]   # DMOD items are told apart by data product
    offs = pd.read_csv(DATA / "offerings.csv"); dpo = offs[offs.offering_level == "DATA_PRODUCT_OFFERING"]
    a = pd.DataFrame({"target_id": caps.capability_id, "offering_id": caps.offering_id, "target_name": caps.capability_name,
                      "description": caps.description, "target_type": "CAPABILITY"})
    b = pd.DataFrame({"target_id": dpo.offering_id, "offering_id": dpo.parent_offering_id, "target_name": dpo.offering_name,
                      "description": dpo.description.fillna(""), "target_type": "DATA_PRODUCT_OFFERING"})
    return pd.concat([a, b], ignore_index=True)

DMOD_CAPABILITY = "OFF-DMOD.C01"   # every Data Modernization data product falls under this one capability

def target_fields(target_id):
    """Split a target into the explicit output fields."""
    if isinstance(target_id, str) and target_id.startswith("OFF-DMOD-D"): return dict(capability_id=DMOD_CAPABILITY, sub_offering_id=target_id)
    return dict(capability_id=target_id, sub_offering_id=None)

def target_offering(target_id):
    return "OFF-DMOD" if target_id.startswith("OFF-DMOD-D") else target_id.split(".")[0]

def _text(platform, group, template, description):
    return f"{platform} | {group} | {template} | {template} | {str(description or '')[:500]}"

class AutoLinker:
    def __init__(self, ref=None, caps=None, gaps=None, k=5):
        if ref is None: ref, caps, gaps = load()
        self.ref, self.caps, self.gaps, self.k = ref.reset_index(drop=True), caps, gaps, k
        self.platforms = set(self.ref.platform)
        links = pd.read_csv(DATA / "links.csv"); links = links[links.si_id.isin(set(self.ref.si_id)) & (links.link_type == "DELIVERS")]
        links = links.assign(target_id=links.sub_offering_id.fillna(links.capability_id))
        self.cap_count = links.groupby("target_id").si_id.nunique().to_dict()     # precedent per target in THIS library
        docs_ref = [_text(*r) for r in self.ref[["platform", "group_name", "template_name", "description"]].values]
        self.cap_docs = (caps.target_name + " " + caps.target_name + " " + caps.description).tolist()
        self.gap_docs = (gaps.candidate_offering + " " + gaps.candidate_offering + " " + gaps.finding).tolist()
        self.svc_docs = (SERVICES.service_type.str.replace("_", " ") + " " + SERVICES.definition).tolist()
        self.vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True).fit(docs_ref + self.cap_docs + self.gap_docs + [ENABLING_DEF, SERVICE_DEF] + self.svc_docs)
        self.X = self.vec.transform(docs_ref); self.C = self.vec.transform(self.cap_docs)
        self.G = self.vec.transform(self.gap_docs); self.E = self.vec.transform([ENABLING_DEF])
        self.V = self.vec.transform([SERVICE_DEF]); self.VT = self.vec.transform(self.svc_docs)

    def link(self, platform, group, template, description, offering_threshold=None, capability_threshold=None):
        ot = OFFERING_THRESHOLD if offering_threshold is None else offering_threshold
        ct = CAPABILITY_THRESHOLD if capability_threshold is None else capability_threshold
        out = dict(platform=platform, template=template, status=None, offering_id=None, capability_id=None, sub_offering_id=None,
                   gap_cluster_id=None, service_type=None, proposed_secondaries=[], rule_id=None, confidence=0.0, action="REVIEW", reason="")
        if not platform_registered(platform):
            out["reason"] = "Platform not registered - add a platform_alias row, then a routing rule and a new-item test case"; return out
        if platform not in self.platforms:
            out["reason"] = "First scope item on this platform - needs an SME and a routing rule before auto-linking"; return out
        svc, srule = detect_service(platform, group, template)
        if svc and svc != "PRODUCTISED_SERVICE":
            out.update(status="DELIVERY_SERVICE", service_type=svc, rule_id=srule, confidence=0.95, action="AUTO_LINK",
                       reason=f"service rule {srule}: delivery service, no offering")
            return out
        offering, rule = route(platform, group, template); out["offering_id"], out["rule_id"] = offering, rule
        q = self.vec.transform([_text(platform, group, template, description)])
        s = cosine_similarity(q, self.X).ravel() * np.where(self.ref.platform.values == platform, 1.0, 0.6)
        top = np.argsort(-s)[: self.k]; closeness = min(1.0, s[top[0]] / 0.35)
        # ---- status: precedent votes + definition similarity
        sv = defaultdict(float)
        for j in top: sv[self.ref.status_label[j]] += 0.7 * s[j] / max(s[top].sum(), 1e-9) * closeness
        cs = cosine_similarity(q, self.C).ravel()
        in_off = (self.caps.offering_id == offering).values if offering else np.zeros(len(self.caps), bool)
        gs = cosine_similarity(q, self.G).ravel(); es = cosine_similarity(q, self.E).ravel()[0]
        vs = cosine_similarity(q, self.V).ravel()[0]
        mx = max(cs.max(), gs.max(), es, vs, 1e-9)
        sv["DELIVERY_SERVICE"] += 0.3 * vs / mx
        sv["PRODUCTISED"] += 0.3 * (cs[in_off].max() / mx if in_off.any() else 0)
        sv["ENABLING"] += 0.3 * es / mx
        gbest = int(np.argmax(gs)); sv["GAP:" + self.gaps.gap_cluster_id[gbest]] += 0.3 * gs[gbest] / mx
        if svc == "PRODUCTISED_SERVICE": sv.pop("DELIVERY_SERVICE", None); sv["PRODUCTISED"] += 1.0   # GTM sells this activity
        if rule in SPECIFIC_RULES: sv["PRODUCTISED"] += 0.3      # a topic-specific routing rule is evidence of a named capability
        ranked = sorted(sv.items(), key=lambda kv: -kv[1]); lab, v1 = ranked[0]; v2 = ranked[1][1] if len(ranked) > 1 else 0
        status_conf = min(1.0, v1 * 2) * (v1 - v2) / max(v1, 1e-9)
        if lab == "DELIVERY_SERVICE":
            st = self.ref[self.ref.status == "DELIVERY_SERVICE"]
            vt = cosine_similarity(q, self.VT).ravel()
            out.update(status="DELIVERY_SERVICE", offering_id=None, service_type=SERVICES.service_type[int(np.argmax(vt))])
            conf = status_conf
        elif lab.startswith("GAP:"):
            out.update(status="GAP", gap_cluster_id=lab[4:], offering_id=None)
            conf = status_conf
        elif lab == "ENABLING":
            out["status"] = "ENABLING"; conf = status_conf
        else:
            out["status"] = "PRODUCTISED"
            if not offering:
                out["reason"] = "Productised work but no routing rule decides the offering"; out["confidence"] = round(status_conf, 3); return out
            # ---- capability within the routed offering
            cv = defaultdict(float); cand = self.caps.target_id[in_off].tolist()
            for j in top:
                c = self.ref.target_id[j]
                if isinstance(c, str) and c in cand: cv[c] += 0.7 * s[j] / max(s[top].sum(), 1e-9) * closeness
            cmx = max(cs[in_off].max(), 1e-9)
            for c, v in zip(self.caps.target_id[in_off], cs[in_off]): cv[c] += 0.3 * v / cmx
            cr = sorted(cv.items(), key=lambda kv: -kv[1]); c1, w1 = cr[0]; w2 = cr[1][1] if len(cr) > 1 else 0
            out.update(target_fields(c1))
            conf = status_conf * (0.5 + 0.5 * (w1 - w2) / max(w1, 1e-9))
        out["confidence"] = round(float(conf), 3)
        tgt = out["sub_offering_id"] or out["capability_id"]
        if out["status"] == "PRODUCTISED" and tgt:
            text = f"{template} {description or ''}"
            out["proposed_secondaries"] = propose_companions(tgt, platform, text)
            if not in_stack(out["offering_id"], platform):
                out.update(action="REVIEW", reason=f"routed offering {out['offering_id']} is not in the tech stack for {platform}"); return out
            if self.cap_count.get(tgt, 0) == 0:
                out.update(action="REVIEW", reason=f"first scope item for {tgt} (currently not estimable) - an SME confirms; confirming makes it estimable"); return out
        out["action"] = "AUTO_LINK" if conf >= ct else ("AUTO_OFFERING_CONFIRM_CAPABILITY" if (conf >= ot and out["status"] == "PRODUCTISED") else ("AUTO_LINK" if conf >= ot else "REVIEW"))
        out["reason"] = f"rule {rule}; nearest {self.ref.si_id[top[0]]} ({s[top[0]]:.2f})"
        return out
