"""Builds data/*.csv from the mapping database and the Offering Master.

v5.4: Data Modernization is one of the 8 productised offerings. It houses 21 data-product offerings (offering_level =
DATA_PRODUCT_OFFERING, parent_offering_id = OFF-DMOD), so the offering can be filtered down to the data products it offers.
At capability level every data product falls under ONE capability, OFF-DMOD.C01 "Data Modernization"; the data products
are told apart by their own descriptions. A Data Modernization item carries offering_id = OFF-DMOD, sub_offering_id =
OFF-DMOD-Dnn and capability_id = OFF-DMOD.C01. The other seven offerings keep their GTM capabilities.
"""
import sqlite3
import pandas as pd

D = "data/"
TR = sqlite3.connect("/home/claude/out/offering_traceability.db")
OM = sqlite3.connect("/home/claude/om/out/offering_master.db")
VERSION = "MAP-2026-10-06-v5.4"
DMOD_CAP = "OFF-DMOD.C01"

leg = dict(OM.execute("SELECT legacy_id, capability_id FROM om_capability").fetchall())        # FSCP-01 -> OFF-FSCP.C01, DM-01 -> OFF-DMOD.D01
code2off = dict(OM.execute("SELECT short_code, offering_id FROM om_offering").fetchall())
dp_to_sub = lambda c: c.replace("OFF-DMOD.D", "OFF-DMOD-D") if isinstance(c, str) and c.startswith("OFF-DMOD.D") else None

# ---------- offerings: 8 productised offerings + 21 data-product offerings under Data Modernization
top = pd.read_sql("""SELECT offering_id, offering_name, short_code, overview AS description FROM om_offering
                     WHERE lifecycle_status='PRODUCTISED' ORDER BY offering_id""", OM)
top["parent_offering_id"] = None; top["offering_level"] = "OFFERING"; top["category"] = None
dps = pd.read_sql("""SELECT capability_id, capability_name, data_product_category, description FROM om_capability
                     WHERE capability_type='DATA_PRODUCT' ORDER BY capability_id""", OM)
sub = pd.DataFrame({"offering_id": dps.capability_id.map(dp_to_sub), "offering_name": dps.capability_name,
                    "short_code": dps.capability_id.map(dp_to_sub).str.replace("OFF-", "", regex=False),
                    "description": dps.description, "parent_offering_id": "OFF-DMOD",
                    "offering_level": "DATA_PRODUCT_OFFERING", "category": dps.data_product_category})
offerings = pd.concat([top, sub], ignore_index=True)[["offering_id", "offering_name", "short_code", "parent_offering_id",
                                                     "offering_level", "category", "description"]]
offerings["source"] = "Productized Offerings_GTM Positioning (Data Products table for DATA_PRODUCT_OFFERING rows)"
offerings.to_csv(D + "offerings.csv", index=False)

# ---------- capabilities: the GTM capabilities of the seven offerings (49) + the single Data Modernization capability (1)
caps = pd.read_sql("""SELECT capability_id, offering_id, capability_name, description FROM om_capability
                      WHERE capability_type='L2_CAPABILITY' ORDER BY capability_id""", OM)
dmod_overview = OM.execute("SELECT overview FROM om_offering WHERE offering_id='OFF-DMOD'").fetchone()[0]
caps = pd.concat([caps, pd.DataFrame([dict(capability_id=DMOD_CAP, offering_id="OFF-DMOD", capability_name="Data Modernization",
                  description=dmod_overview)])], ignore_index=True).sort_values("capability_id")
caps.to_csv(D + "capabilities.csv", index=False)

# ---------- links
L = pd.read_sql("""SELECT m.si_id, o.code, m.capability_id, m.link_type, m.confidence, m.is_primary
                   FROM si_offering_map m JOIN productised_offering o USING(offering_id)""", TR)
L["offering_id"] = L.code.map(code2off)
L["target"] = L.capability_id.map(leg)
L["sub_offering_id"] = L.target.map(dp_to_sub)
L["capability_id"] = [DMOD_CAP if isinstance(s, str) else t for t, s in L[["target", "sub_offering_id"]].values]
L = L[["si_id", "offering_id", "sub_offering_id", "capability_id", "link_type", "confidence", "is_primary"]]
L.to_csv(D + "links.csv", index=False)

# ---------- one decision row per scope item
st = pd.read_sql("SELECT si_id, status, gap_cluster, service_type FROM v_si_status", TR)
rows = []
for s in st.itertuples():
    prim = L[(L.si_id == s.si_id) & (L.link_type == "DELIVERS") & (L.is_primary == 1)]
    if s.status.startswith("PRODUCTISED"):
        p = prim.iloc[0]
        rows.append((s.si_id, "PRODUCTISED", p.offering_id, p.sub_offering_id, p.capability_id, None, None, p.confidence))
    elif s.status == "NOT_PRODUCTISED":
        rows.append((s.si_id, "GAP", None, None, None, s.gap_cluster, None, "H"))
    elif s.status == "DELIVERY_SERVICE":
        rows.append((s.si_id, "DELIVERY_SERVICE", None, None, None, None, s.service_type, "H"))
    else:
        e = L[(L.si_id == s.si_id) & (L.link_type == "ENABLES")]
        rows.append((s.si_id, "ENABLING", None, None, None, None, None, "L" if (e.confidence == "L").all() else "M"))
pd.DataFrame(rows, columns=["si_id", "status", "offering_id", "sub_offering_id", "capability_id", "gap_cluster_id",
                            "service_type", "confidence"]).sort_values("si_id").to_csv(D + "mapping.csv", index=False)

# ---------- companion rules: targets are a capability OR a data-product offering
cr = pd.read_csv(D + "companion_rules.csv")
if "primary_capability" in cr.columns:
    conv = lambda c: dp_to_sub(c) or c
    cr = cr.rename(columns={"primary_capability": "primary_target", "companion_capability": "companion_target"})
    cr["primary_target"] = cr.primary_target.map(conv); cr["companion_target"] = cr.companion_target.map(conv)
    cr.to_csv(D + "companion_rules.csv", index=False)

# ---------- traceability crosswalks
pd.DataFrame([("OFF-FSCP", "OFF-FSC-PLATFORM"), ("OFF-PCE", "OFF-PERSONALIZED-ENGAGEMENT"), ("OFF-DAO", "OFF-DAO"),
              ("OFF-DLP", "OFF-DIGITAL-LENDING"), ("OFF-CCM", "OFF-CONTACT-CENTER"), ("OFF-SPOG", "OFF-SF-OPT"),
              ("OFF-AGW", "OFF-AGENTIC-WORKFORCE"), ("OFF-DMOD", "OFF-DATA-MOD")],
             columns=["offering_id", "catalogue_offering_id"]).to_csv(D + "offering_catalogue_crosswalk.csv", index=False)
xw = pd.read_sql("""SELECT x.capability_id, x.draft_offering_id, o.offering_name AS draft_offering_name, x.note
                    FROM om_dataproduct_crosswalk x JOIN om_offering o ON o.offering_id = x.draft_offering_id""", OM)
xw["offering_id"] = xw.capability_id.map(dp_to_sub); xw["draft_status"] = "DRAFT - data practice catalogue, not ratified"
xw[["offering_id", "draft_offering_id", "draft_offering_name", "draft_status", "note"]].sort_values("offering_id") \
  .to_csv(D + "data_product_draft_crosswalk.csv", index=False)
print("offerings", len(offerings), "| capabilities", len(caps), "| links", len(L), "| DMOD links with sub-offering",
      int(L.sub_offering_id.notna().sum()), "| leftover OFF-DMOD.D in capability_id:",
      int(L.capability_id.fillna("").str.startswith("OFF-DMOD.D").sum()))
