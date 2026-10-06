-- Scope Item <-> Productised Offering foundation (PostgreSQL 14+). Version MAP-2026-10-06-v5.5.
-- ISOLATION: every object below lives in its own schema, "offering". It READS gsim.scope_item and gsim.platform (foreign keys
-- only) and never creates, alters or writes anything in gsim, capref, mapping, offref, estimate or any other existing schema.
-- The GSIM -> Capability Catalogue mapping is untouched. Seed each table from the CSV named in its comment. Load order = order below.
CREATE SCHEMA IF NOT EXISTS offering;
SET search_path = offering;
-- Offerings are a two-level hierarchy: the 8 productised offerings, and the 21 data-product offerings Data Modernization houses,
-- so Data Modernization can be filtered down to the data products it offers. Capabilities stay a separate dimension: the seven
-- other offerings keep their GTM capabilities, and every data product falls under the one Data Modernization capability.
-- RELATIONSHIP RULES (enforced by the composite keys below, not by application code):
--   R1 any "offering_id" column names a PRODUCTISED offering (offering_level = 'OFFERING');
--   R2 any "sub_offering_id" names a DATA_PRODUCT_OFFERING whose parent is that row's offering_id (only Data Modernization has them);
--   R3 any "capability_id" names a capability OF that row's offering_id;
--   R4 a capability, tech-stack row or catalogue crosswalk row hangs off a productised offering, never a data product.
CREATE TABLE offering (offering_id TEXT PRIMARY KEY, offering_name TEXT NOT NULL UNIQUE, short_code TEXT NOT NULL UNIQUE,
  parent_offering_id TEXT,
  offering_level TEXT NOT NULL CHECK (offering_level IN ('OFFERING','DATA_PRODUCT_OFFERING')),
  category TEXT, description TEXT, source TEXT NOT NULL,
  parent_level TEXT GENERATED ALWAYS AS (CASE WHEN parent_offering_id IS NOT NULL THEN 'OFFERING' END) STORED,
  CHECK ((offering_level = 'OFFERING' AND parent_offering_id IS NULL AND category IS NULL)
      OR (offering_level = 'DATA_PRODUCT_OFFERING' AND parent_offering_id = 'OFF-DMOD' AND category IS NOT NULL)),
  UNIQUE (offering_id, offering_level),
  UNIQUE (offering_id, offering_level, parent_offering_id),
  FOREIGN KEY (parent_offering_id, parent_level) REFERENCES offering (offering_id, offering_level));
CREATE TABLE offering_capability (capability_id TEXT PRIMARY KEY, offering_id TEXT NOT NULL,
  capability_name TEXT NOT NULL, description TEXT NOT NULL,
  offering_level TEXT NOT NULL DEFAULT 'OFFERING' CHECK (offering_level = 'OFFERING'),
  UNIQUE (capability_id, offering_id),
  FOREIGN KEY (offering_id, offering_level) REFERENCES offering (offering_id, offering_level));
-- offering_capability = the GTM capabilities of the offerings (data/capabilities.csv, 50 rows: 49 + OFF-DMOD.C01 "Data Modernization").
-- Not the Capability Catalogue: catalogue capabilities live in capref/mapping and are not referenced here.
CREATE UNIQUE INDEX one_dmod_capability ON offering_capability (offering_id) WHERE offering_id = 'OFF-DMOD';
-- Traceability back to the capability catalogue is at offering level, through this crosswalk only (never by string).
CREATE TABLE offering_catalogue_crosswalk (offering_id TEXT PRIMARY KEY, catalogue_offering_id TEXT NOT NULL UNIQUE,
  offering_level TEXT NOT NULL DEFAULT 'OFFERING' CHECK (offering_level = 'OFFERING'),
  FOREIGN KEY (offering_id, offering_level) REFERENCES offering (offering_id, offering_level));
-- Reference only: where each data-product offering lands in the data practice's DRAFT catalogue (not ratified).
CREATE TABLE data_product_draft_crosswalk (offering_id TEXT PRIMARY KEY, draft_offering_id TEXT NOT NULL,
  draft_offering_name TEXT NOT NULL, draft_status TEXT NOT NULL, note TEXT,
  offering_level TEXT NOT NULL DEFAULT 'DATA_PRODUCT_OFFERING' CHECK (offering_level = 'DATA_PRODUCT_OFFERING'),
  FOREIGN KEY (offering_id, offering_level) REFERENCES offering (offering_id, offering_level));
CREATE TABLE gap_cluster (gap_cluster_id TEXT PRIMARY KEY, candidate_offering TEXT NOT NULL, finding TEXT NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT true);          -- retired clusters stay, inactive; new GAP decisions may only name an active one
-- Platform registry: canonical GTM platforms (incl. the 10 not yet in GSIM), each offering's GTM stack, and the GSIM aliases.
CREATE TABLE platform_registry (platform_id TEXT PRIMARY KEY, platform_name TEXT NOT NULL UNIQUE, in_gsim BOOLEAN NOT NULL);
CREATE TABLE offering_platform_stack (offering_id TEXT NOT NULL, platform_id TEXT NOT NULL REFERENCES platform_registry,
  offering_level TEXT NOT NULL DEFAULT 'OFFERING' CHECK (offering_level = 'OFFERING'),
  PRIMARY KEY (offering_id, platform_id),
  FOREIGN KEY (offering_id, offering_level) REFERENCES offering (offering_id, offering_level));            -- data/offering_platform_stack.csv: 51 rows
CREATE TABLE platform_alias (gsim_platform TEXT NOT NULL REFERENCES gsim.platform (platform_name), platform_id TEXT NOT NULL REFERENCES platform_registry,
  PRIMARY KEY (gsim_platform, platform_id));          -- data/platform_alias.csv: 13 rows. A new GSIM platform = one alias row.
-- The 31 current pairs are DERIVED, never maintained by hand (data/offering_tech_stack.csv is the expected result).
CREATE VIEW offering_tech_stack AS
SELECT DISTINCT s.offering_id, a.gsim_platform FROM offering_platform_stack s JOIN platform_alias a ON a.platform_id = s.platform_id;
CREATE TABLE service_type (service_type TEXT PRIMARY KEY, definition TEXT NOT NULL);
CREATE TABLE scope_item_mapping (                              -- one row per scope item (data/final_mapping.csv)
  si_id TEXT PRIMARY KEY REFERENCES gsim.scope_item (si_id),
  status TEXT NOT NULL CHECK (status IN ('PRODUCTISED','ENABLING','GAP','DELIVERY_SERVICE')),
  offering_id TEXT,                                    -- R1: a productised offering
  sub_offering_id TEXT,                                -- R2: a data-product offering under offering_id (Data Modernization only)
  capability_id TEXT,                                  -- R3: a capability of offering_id
  gap_cluster_id TEXT REFERENCES gap_cluster, service_type TEXT REFERENCES service_type,
  confidence TEXT NOT NULL CHECK (confidence IN ('H','M','L')),
  decision_status TEXT NOT NULL CHECK (decision_status IN ('FINAL','PENDING_RULING')), ruling_id TEXT, sme_check TEXT,
  rationale TEXT NOT NULL, mapping_version TEXT NOT NULL,
  method TEXT NOT NULL DEFAULT 'REFERENCE' CHECK (method IN ('REFERENCE','AUTO_LINK','AUTO_OFFERING_CONFIRM_CAPABILITY','SME')),
  override_reason TEXT, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  offering_level TEXT NOT NULL DEFAULT 'OFFERING' CHECK (offering_level = 'OFFERING'),
  sub_offering_level TEXT GENERATED ALWAYS AS (CASE WHEN sub_offering_id IS NOT NULL THEN 'DATA_PRODUCT_OFFERING' END) STORED,
  CHECK ((status='PRODUCTISED' AND offering_id IS NOT NULL AND capability_id IS NOT NULL
            AND gap_cluster_id IS NULL AND service_type IS NULL)
      OR (status='GAP' AND gap_cluster_id IS NOT NULL AND offering_id IS NULL AND capability_id IS NULL AND sub_offering_id IS NULL AND service_type IS NULL)
      OR (status='DELIVERY_SERVICE' AND service_type IS NOT NULL AND offering_id IS NULL AND capability_id IS NULL AND sub_offering_id IS NULL AND gap_cluster_id IS NULL)
      OR (status='ENABLING' AND offering_id IS NULL AND capability_id IS NULL AND sub_offering_id IS NULL AND gap_cluster_id IS NULL AND service_type IS NULL)),
  CHECK ((offering_id = 'OFF-DMOD' AND status = 'PRODUCTISED') = (sub_offering_id IS NOT NULL)),
  CHECK ((decision_status='PENDING_RULING') = (ruling_id IS NOT NULL)),
  FOREIGN KEY (offering_id, offering_level) REFERENCES offering (offering_id, offering_level),
  FOREIGN KEY (sub_offering_id, sub_offering_level, offering_id) REFERENCES offering (offering_id, offering_level, parent_offering_id),
  FOREIGN KEY (capability_id, offering_id) REFERENCES offering_capability (capability_id, offering_id));
CREATE TABLE scope_item_link (                                 -- primary + secondary links (data/links.csv)
  si_id TEXT NOT NULL REFERENCES gsim.scope_item (si_id), offering_id TEXT NOT NULL,     -- R1
  sub_offering_id TEXT, capability_id TEXT,                                 -- R2, R3
  link_type TEXT NOT NULL CHECK (link_type IN ('DELIVERS','ENABLES')), confidence TEXT NOT NULL CHECK (confidence IN ('H','M','L')),
  is_primary BOOLEAN NOT NULL,
  offering_level TEXT NOT NULL DEFAULT 'OFFERING' CHECK (offering_level = 'OFFERING'),
  sub_offering_level TEXT GENERATED ALWAYS AS (CASE WHEN sub_offering_id IS NOT NULL THEN 'DATA_PRODUCT_OFFERING' END) STORED,
  -- DELIVERS always names a capability; a Data Modernization DELIVERS link also names its data-product offering. ENABLES names neither.
  CHECK ((link_type='DELIVERS' AND capability_id IS NOT NULL AND ((offering_id = 'OFF-DMOD') = (sub_offering_id IS NOT NULL)))
      OR (link_type='ENABLES' AND capability_id IS NULL AND sub_offering_id IS NULL)),
  CHECK (NOT is_primary OR link_type = 'DELIVERS'),        -- only a DELIVERS link can be the primary
  FOREIGN KEY (offering_id, offering_level) REFERENCES offering (offering_id, offering_level),
  FOREIGN KEY (sub_offering_id, sub_offering_level, offering_id) REFERENCES offering (offering_id, offering_level, parent_offering_id),
  FOREIGN KEY (capability_id, offering_id) REFERENCES offering_capability (capability_id, offering_id));
-- NULLs are distinct in a plain UNIQUE, so de-duplicate on COALESCE (ENABLES rows have NULL sub-offering and capability)
CREATE UNIQUE INDEX one_link_per_target ON scope_item_link (si_id, offering_id, COALESCE(sub_offering_id, ''), COALESCE(capability_id, ''), link_type);
CREATE UNIQUE INDEX one_primary_per_item ON scope_item_link (si_id) WHERE is_primary;
-- Every link, primary or secondary, DELIVERS or ENABLES, must sit inside its offering's GTM tech stack.
-- 'Change Management' and 'Data Migration' are GSIM practice labels, not technologies, and are exempt.
CREATE FUNCTION trg_link_inside_tech_stack() RETURNS trigger LANGUAGE plpgsql SET search_path = offering, pg_catalog AS $$
DECLARE v_platform text;
BEGIN
  SELECT platform_name INTO v_platform FROM gsim.scope_item WHERE si_id = NEW.si_id;
  IF v_platform IN ('Change Management','Data Migration') THEN RETURN NEW; END IF;
  IF NOT EXISTS (SELECT 1 FROM offering_tech_stack t WHERE t.offering_id = NEW.offering_id AND t.gsim_platform = v_platform) THEN
    RAISE EXCEPTION 'Link % -> % rejected: % is not in the offering tech stack', NEW.si_id, NEW.offering_id, v_platform;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER link_inside_tech_stack BEFORE INSERT OR UPDATE ON scope_item_link FOR EACH ROW EXECUTE FUNCTION trg_link_inside_tech_stack();
-- One scope item may serve many offerings. Membership = every link; the primary is attribution default + sort order only.
CREATE VIEW v_offering_membership AS
SELECT l.offering_id, l.sub_offering_id, l.si_id, l.link_type, l.capability_id, l.is_primary FROM scope_item_link l;
CREATE TABLE routing_rule (rule_id TEXT PRIMARY KEY, priority INT NOT NULL UNIQUE, platform_regex TEXT NOT NULL, group_regex TEXT,
  template_regex TEXT, offering_id TEXT NOT NULL REFERENCES offering, rationale TEXT NOT NULL);
CREATE TABLE companion_rule (rule_id TEXT PRIMARY KEY, primary_target TEXT NOT NULL, platform_regex TEXT, text_regex TEXT,
  companion_target TEXT NOT NULL,                       -- a capability_id or a data-product offering_id
  origin TEXT NOT NULL CHECK (origin IN ('DERIVED','CURATED')),
  evidence TEXT NOT NULL, active BOOLEAN NOT NULL DEFAULT true);   -- proposes secondary links; a proposal is never auto-approved
CREATE TABLE service_rule (rule_id TEXT PRIMARY KEY, priority INT NOT NULL UNIQUE, platform_regex TEXT, group_regex TEXT, template_regex TEXT,
  exclude_regex TEXT, service_type TEXT NOT NULL, rationale TEXT NOT NULL);   -- service_type may be PRODUCTISED_SERVICE (GTM-sold exception)
-- Not estimable is DERIVED, never stored: a capability leaves this view the moment any DELIVERS link to it is approved.
CREATE VIEW v_not_estimable AS          -- 10 capabilities + 13 data-product offerings today
SELECT c.capability_id AS target_id, 'CAPABILITY' AS target_type, c.offering_id, c.capability_name AS target_name FROM offering_capability c
WHERE c.offering_id <> 'OFF-DMOD' AND NOT EXISTS (SELECT 1 FROM scope_item_link l WHERE l.capability_id = c.capability_id AND l.link_type = 'DELIVERS')
UNION ALL
SELECT o.offering_id, 'DATA_PRODUCT_OFFERING', o.parent_offering_id, o.offering_name FROM offering o
WHERE o.offering_level = 'DATA_PRODUCT_OFFERING'
  AND NOT EXISTS (SELECT 1 FROM scope_item_link l WHERE l.sub_offering_id = o.offering_id AND l.link_type = 'DELIVERS');
-- Traceability: scope item -> productised offering (-> data-product offering for Data Modernization) + capability
-- -> capability-catalogue offering. Offering and capability are separate columns and never stand in for each other.
CREATE VIEW v_scope_item_offering_trace AS
SELECT l.si_id, s.template_name, l.is_primary, l.link_type,
       l.offering_id, o.offering_name, l.sub_offering_id AS data_product_offering_id, so.offering_name AS data_product_offering_name,
       l.capability_id, c.capability_name, x.catalogue_offering_id
FROM scope_item_link l JOIN gsim.scope_item s USING (si_id) JOIN offering o ON o.offering_id = l.offering_id
LEFT JOIN offering so ON so.offering_id = l.sub_offering_id LEFT JOIN offering_capability c ON c.capability_id = l.capability_id
LEFT JOIN offering_catalogue_crosswalk x ON x.offering_id = l.offering_id;
-- Integrity view the app should keep empty: primary link must agree with the mapping row.
CREATE VIEW v_mapping_link_mismatch AS
SELECT m.si_id FROM scope_item_mapping m LEFT JOIN scope_item_link l ON l.si_id=m.si_id AND l.is_primary
WHERE (m.status='PRODUCTISED' AND (l.capability_id IS DISTINCT FROM m.capability_id OR l.sub_offering_id IS DISTINCT FROM m.sub_offering_id))
   OR (m.status<>'PRODUCTISED' AND l.si_id IS NOT NULL);

-- Cross-table relationship rules that a row constraint cannot express. MUST return zero rows (gate on every load and save).
CREATE VIEW v_relationship_violations AS
SELECT m.si_id, 'productised decision has no primary DELIVERS link' AS violation FROM scope_item_mapping m
 WHERE m.status = 'PRODUCTISED' AND NOT EXISTS (SELECT 1 FROM scope_item_link l WHERE l.si_id = m.si_id AND l.is_primary AND l.link_type = 'DELIVERS')
UNION ALL
SELECT m.si_id, 'primary link disagrees with the decision row' FROM scope_item_mapping m JOIN scope_item_link l ON l.si_id = m.si_id AND l.is_primary
 WHERE l.offering_id <> m.offering_id OR l.capability_id IS DISTINCT FROM m.capability_id OR l.sub_offering_id IS DISTINCT FROM m.sub_offering_id
UNION ALL
SELECT DISTINCT m.si_id, 'non-productised item has a DELIVERS link' FROM scope_item_mapping m JOIN scope_item_link l ON l.si_id = m.si_id
 WHERE m.status <> 'PRODUCTISED' AND l.link_type = 'DELIVERS'
UNION ALL
SELECT m.si_id, 'enabling item has no ENABLES link' FROM scope_item_mapping m
 WHERE m.status = 'ENABLING' AND NOT EXISTS (SELECT 1 FROM scope_item_link l WHERE l.si_id = m.si_id AND l.link_type = 'ENABLES')
UNION ALL
SELECT DISTINCT m.si_id, 'delivery service or gap has a link' FROM scope_item_mapping m JOIN scope_item_link l ON l.si_id = m.si_id
 WHERE m.status IN ('DELIVERY_SERVICE','GAP')
UNION ALL
SELECT s.si_id, 'published scope item has no offering decision' FROM gsim.scope_item s WHERE s.lifecycle_status = 'PUBLISHED' AND NOT EXISTS (SELECT 1 FROM scope_item_mapping m WHERE m.si_id = s.si_id);

-- Delivery services: the offering layer keeps its OWN list (scope_item_mapping.status = DELIVERY_SERVICE). The capability side's
-- SERVICE_ACTIVITY classification is never written from here; this read-only view only REPORTS where the two lists disagree.
CREATE VIEW v_delivery_service_disagreement AS
SELECT COALESCE(o.si_id, c.si_id) AS si_id,
       (o.si_id IS NOT NULL) AS offering_side_delivery_service,
       (c.si_id IS NOT NULL) AS capability_side_service_activity,
       c.mapping_status AS capability_side_status                    -- PROPOSED or APPROVED; read only
FROM (SELECT si_id FROM scope_item_mapping WHERE status = 'DELIVERY_SERVICE') o
FULL JOIN (SELECT si_id, mapping_status::text AS mapping_status FROM mapping.scope_item_classification
           WHERE domain = 'CAPABILITY' AND classification = 'SERVICE_ACTIVITY') c USING (si_id)
WHERE o.si_id IS NULL OR c.si_id IS NULL;
RESET search_path;
