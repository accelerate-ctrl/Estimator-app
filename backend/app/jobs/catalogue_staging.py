"""Staging and validation for catalogue synchronisation (flow F13).

Parsing mirrors the reference seed loader (seed/load_backend.py) expression by
expression, so a run over the same four files stages content identical to what
the seed loaded — the zero-change guarantee rests on that parity. Validation
checks what document 01 §14.3 names: identifiers well formed, parents present,
every effective-status cell holding a value, and the four copies of the
offering tab compared for drift.
"""
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

PILLARS = ("P1", "P2", "P3", "P4")

# canonical offering codes: the P1 edition is canonical (decision D-01)
XW = {"OFF-FSCP": "OFF-FSC-PLATFORM", "OFF-DMAI": "OFF-DATA-MOD", "OFF-PCE": "OFF-PERSONALIZED-ENGAGEMENT",
      "OFF-DAO": "OFF-DAO", "OFF-DLP": "OFF-DIGITAL-LENDING", "OFF-OCC": "OFF-CONTACT-CENTER",
      "OFF-AGW": "OFF-AGENTIC-WORKFORCE", "OFF-POG": "OFF-SF-OPT", "OFF-MMS": "OFF-MMS", "OFF-PMI": "OFF-PMI",
      "OFF-AIP": "OFF-API-INTEG", "OFF-FCP": "OFF-FRAUD-COMP", "OFF-CLR": "OFF-LOYALTY"}

L2_PATTERN = re.compile(r"^P[1-4]C[0-9]+\.[0-9]+\.([0-9]+|[A-Z]+[0-9]+)$")
L3_PATTERN = re.compile(r"^L3-[A-Z0-9\-]+$")

sha = lambda b: hashlib.sha256(b).hexdigest()  # noqa: E731 — loader idiom
nz = lambda v: None if (v is None or (isinstance(v, float) and pd.isna(v)) or (isinstance(v, str) and v.strip() == "")) else v  # noqa: E731


@dataclass
class Staged:
    release_label: str
    files: dict  # title -> sha256
    l1: list = field(default_factory=list)          # (l1_key, l1_name, category_code, category_name, pillar_code)
    l2: list = field(default_factory=list)          # (sub_cap_id, name, description, solution_type, tier, personas, l1_key, status, file, row_hash)
    l2_alias: list = field(default_factory=list)    # (sub_cap_id, prior_sub_cap_id, prior_version)
    l3: list = field(default_factory=list)          # (l3_id, vendor, platform_name, category, description, url, canonical_file)
    l3_variants: list = field(default_factory=list)
    l2_l3: list = field(default_factory=list)       # (sub_cap_id, l3_id)
    l4: list = field(default_factory=list)          # (l4_key, sub_cap_id, l3_id, feature_name, vendor, feature_type, cust, desc, path, patterns, url, suppl, status, file, ordinal, row_hash)
    offerings: list = field(default_factory=list)   # (offering_id, ...16 source cols..., canonical_file)
    offering_aliases: list = field(default_factory=list)  # (alias_code, alias_name, source_file, offering_id)
    offering_l2: list = field(default_factory=list)  # (offering_id, sub_cap_id, rationale, lift, caps, url, status, file)
    offering_l3: list = field(default_factory=list)  # (offering_id, l3_id, source_file) — Tab 10 L3_Platforms_Used, the platform-declared path (0003)
    issues: list = field(default_factory=list)      # (severity, entity, reference, detail)


def _discover_files(sources: Path) -> tuple[dict, dict, str]:
    """Find the four Pillar files whatever release they carry; the label comes
    from the actual filenames, never from a constant, so a new release's files
    stage and apply without a code change. Exactly one file per pillar and one
    label across the four are required."""
    paths, titles, labels = {}, {}, set()
    for p in PILLARS:
        matches = sorted(sources.glob(f"Pillar_{p[1]}_Comprehensive_Capability_Mapping_v*.xlsx"))
        if len(matches) != 1:
            raise FileNotFoundError(
                f"expected exactly one Pillar {p[1]} file in {sources}, found {[m.name for m in matches]}")
        paths[p] = matches[0]
        titles[p] = matches[0].name.replace("_", " ")  # the lineage naming the seed recorded
        labels.add("v" + re.search(r"v(\d+\.\d+)", matches[0].name).group(1))
    if len(labels) != 1:
        raise ValueError(f"the four Pillar files carry different release labels: {sorted(labels)}")
    return paths, titles, labels.pop()


def stage(sources_dir: str | Path) -> Staged:
    paths, PILLAR_TITLE, label = _discover_files(Path(sources_dir))
    staged = Staged(release_label=label,
                    files={PILLAR_TITLE[p]: sha(paths[p].read_bytes()) for p in PILLARS})
    rd = lambda p, s: pd.read_excel(paths[p], sheet_name=s, dtype=object)  # noqa: E731

    cm = pd.concat([rd(p, "2_Capability_Map").assign(_f=PILLAR_TITLE[p]) for p in PILLAR_TITLE])
    cm = cm[cm.Sub_Cap_ID.notna()]
    cm["l1_key"] = cm.Sub_Cap_ID.astype(str).str.extract(r"^(P\dC\d+\.\d+)\.")[0]
    for _, r in cm.drop_duplicates("l1_key").iterrows():
        staged.l1.append((r.l1_key, r.L1_Capability, re.match(r"^(P\dC\d+)", r.l1_key).group(1), r.Category, r.l1_key[:2]))
    for _, r in cm.iterrows():
        staged.l2.append((str(r.Sub_Cap_ID), r.Sub_Cap_Name, r.Description, nz(r.Solution_Type), nz(r.Tier),
                          nz(r.Personas), r.l1_key, r.Zennify_Status, r._f,
                          sha(json.dumps([str(r[c]) for c in ["Sub_Cap_ID", "Sub_Cap_Name", "Description", "L1_Capability", "Category", "Zennify_Status"]]).encode())))

    r1 = pd.concat([rd(p, "_R1_Source_Reference") for p in PILLAR_TITLE])
    r1 = r1[r1.iloc[:, 0].notna()]
    ren = r1[r1.iloc[:, 0].astype(str) != r1.iloc[:, 1].astype(str)]
    seen_alias = set()
    for a, b in zip(ren.iloc[:, 0], ren.iloc[:, 1]):
        key = (str(a), str(b))
        if key not in seen_alias:
            seen_alias.add(key)
            staged.l2_alias.append((str(a), str(b), "v5.0"))

    l3 = pd.concat([rd(p, "4_L3_Detailed").assign(_f=PILLAR_TITLE[p]) for p in PILLAR_TITLE])
    l3 = l3[l3.L3_ID.notna()]
    for _, r in l3.drop_duplicates("L3_ID").iterrows():
        staged.l3.append((r.L3_ID, r.Vendor, r.Platform_Name, nz(r.Category), nz(r.Description), nz(r.Reference_URL), r._f))
    for _, r in l3.iterrows():
        staged.l3_variants.append((r.L3_ID, r._f, r.Vendor, r.Platform_Name))

    pairs = set()
    for _, r in cm.iterrows():
        for l3id in re.findall(r"\[(L3-[A-Z0-9\-]+)\]", str(r.L3_Platforms_Addressing_SubCap)):
            pairs.add((str(r.Sub_Cap_ID), l3id))
    staged.l2_l3 = sorted(pairs)

    l4 = pd.concat([rd(p, "5_L4_Detailed_Features").assign(_f=PILLAR_TITLE[p]) for p in PILLAR_TITLE])
    l4 = l4[l4.Feature_Name.notna()]
    seen = {}
    for _, r in l4.iterrows():
        base = "L4-" + sha("|".join(str(r[c]) for c in ["Sub_Cap_ID", "L3_Platform_ID", "Feature_Name", "Feature_Type", "Detailed_Description"]).encode())[:20]
        seen[base] = seen.get(base, 0) + 1
        staged.l4.append((f"{base}-{seen[base]}", str(r.Sub_Cap_ID), str(r.L3_Platform_ID), r.Feature_Name,
                          nz(r.Vendor), nz(r.Feature_Type), nz(r.Customization_Level), nz(r.Detailed_Description),
                          nz(r.Configuration_Path), nz(r.Validated_Customization_Patterns), nz(r.Reference_URL),
                          None if nz(r.Is_Supplemental) is None else str(r.Is_Supplemental).strip().lower() == "yes",
                          str(r.Zennify_Effective_Status), r._f, seen[base],
                          sha(json.dumps([str(r[c]) for c in l4.columns if c != "_f"]).encode())))

    offs = {p: rd(p, "10_Productized_Offerings") for p in PILLAR_TITLE}
    cols = ["Offering_Name", "Category", "Wrap_Around", "Status", "Overview", "Industry_Challenge",
            "Outcomes (semicolon-separated)", "Core_Capabilities (capability: description)",
            "Tiers (tier - pricing - description)", "Primary_Vendors", "L3_Platforms_Used", "Target_Personas",
            "Reference_URL", "Source_Evidence", "Source_Doc_Section", "Zennify_Effective_Status"]
    for _, r in offs["P1"].iterrows():
        staged.offerings.append((r.Offering_ID, *[nz(r[c]) for c in cols[:-1]], r["Zennify_Effective_Status"], PILLAR_TITLE["P1"]))
    for p in PILLAR_TITLE:
        for _, r in offs[p].iterrows():
            staged.offering_aliases.append((r.Offering_ID, r.Offering_Name, PILLAR_TITLE[p], XW.get(r.Offering_ID, r.Offering_ID)))
    # Tab 10's L3_Platforms_Used is the second path from an item to an offering (0003,
    # offref.offering_l3_link). The seed loads it; until QA 2026-10-07 the sync did not, so
    # the first catalogue release after the seed emptied the platform-declared path
    # (PLAN.md §41 C1). Tokens verbatim; only an L3 the release knows is kept.
    known_l3 = {row[0] for row in staged.l3}
    seen_l3: set = set()
    for p in PILLAR_TITLE:
        for _, r in offs[p].iterrows():
            off = XW.get(r.Offering_ID, r.Offering_ID)
            for tok in re.split(r"[,;]", str(r["L3_Platforms_Used"] or "")):
                tok = tok.strip()
                if tok and tok in known_l3 and (off, tok) not in seen_l3:
                    seen_l3.add((off, tok))
                    staged.offering_l3.append((off, tok, PILLAR_TITLE[p]))
    mx = pd.concat([rd(p, "12_Offering_SubCap_Matrix").assign(_f=PILLAR_TITLE[p]) for p in PILLAR_TITLE])
    mx = mx[mx.Sub_Cap_ID.notna()]
    for _, r in mx.iterrows():
        staged.offering_l2.append((XW.get(r.Offering_ID, r.Offering_ID), str(r.Sub_Cap_ID), nz(r.iloc[4]), nz(r.iloc[5]),
                                   nz(r.Capabilities_Addressing_SubCap), nz(r.Reference_URL),
                                   str(r.Zennify_Effective_Status), r._f))

    _offering_drift_issues(staged, offs, PILLAR_TITLE)
    return staged


def _offering_drift_issues(staged: Staged, offs: dict, PILLAR_TITLE: dict) -> None:
    """The offering tab exists in all four files; report drift, P1 canonical."""
    base = {XW.get(r.Offering_ID, r.Offering_ID): (r.Offering_Name, str(r.Zennify_Effective_Status))
            for _, r in offs["P1"].iterrows()}
    for p in ("P2", "P3", "P4"):
        for _, r in offs[p].iterrows():
            canon = XW.get(r.Offering_ID, r.Offering_ID)
            if canon not in base:
                staged.issues.append(("WARNING", "offering drift", f"{PILLAR_TITLE[p]}:{r.Offering_ID}",
                                      "offering not present in the canonical Pillar 1 edition"))
                continue
            name, status = base[canon]
            if str(r.Zennify_Effective_Status) != status:
                staged.issues.append(("WARNING", "offering drift", f"{PILLAR_TITLE[p]}:{r.Offering_ID}",
                                      f"status '{r.Zennify_Effective_Status}' differs from canonical '{status}'"))
            if str(r.Offering_Name) != str(name):
                staged.issues.append(("INFO", "offering drift", f"{PILLAR_TITLE[p]}:{r.Offering_ID}",
                                      f"name '{r.Offering_Name}' differs from canonical '{name}'"))


def validate(staged: Staged) -> list:
    """ERROR issues block application; WARNING/INFO are reported."""
    issues = list(staged.issues)
    l2_ids = {row[0] for row in staged.l2}
    l3_ids = {row[0] for row in staged.l3}
    pair_set = set(staged.l2_l3)

    for row in staged.l2:
        sub_cap_id, status, l1_key = row[0], row[7], row[6]
        if not L2_PATTERN.fullmatch(sub_cap_id):
            issues.append(("ERROR", "L2 identifier", sub_cap_id, "malformed Sub_Cap_ID"))
        if nz(status) is None:
            issues.append(("ERROR", "missing cached status", sub_cap_id, "Zennify_Status cell is empty"))
        if not l1_key or not isinstance(l1_key, str):
            issues.append(("ERROR", "L1 parent", sub_cap_id, "no L1 key derivable from the Sub_Cap_ID"))
    for row in staged.l3:
        if not L3_PATTERN.fullmatch(str(row[0])):
            issues.append(("ERROR", "L3 identifier", str(row[0]), "malformed L3_ID"))
    for row in staged.l4:
        l4_key, sub_cap_id, l3_id, status = row[0], row[1], row[2], row[12]
        if sub_cap_id not in l2_ids:
            issues.append(("ERROR", "L4 parent", l4_key, f"unknown Sub_Cap_ID {sub_cap_id}"))
        elif l3_id not in l3_ids:
            issues.append(("ERROR", "L4 parent", l4_key, f"unknown L3_ID {l3_id}"))
        elif (sub_cap_id, l3_id) not in pair_set:
            issues.append(("ERROR", "L4 parent", l4_key, f"({sub_cap_id}, {l3_id}) is not a Tab-2 pair"))
        if nz(status) is None:
            issues.append(("ERROR", "missing cached status", l4_key, "Zennify_Effective_Status cell is empty"))
    for row in staged.offering_l2:
        offering_id, sub_cap_id, status = row[0], row[1], row[6]
        if sub_cap_id not in l2_ids:
            issues.append(("ERROR", "offering link parent", f"{offering_id}/{sub_cap_id}", "unknown Sub_Cap_ID"))
        if nz(status) is None:
            issues.append(("ERROR", "offering link status", f"{offering_id}/{sub_cap_id}", "status cell is empty"))
    alias_targets = {row[3] for row in staged.offering_aliases}
    offering_ids = {row[0] for row in staged.offerings}
    for missing in alias_targets - offering_ids:
        issues.append(("ERROR", "offering alias", missing, "alias resolves to no canonical offering"))
    return issues
