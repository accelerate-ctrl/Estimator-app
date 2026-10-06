-- Scope Item <-> Productised Offering foundation (PostgreSQL 14+). Version MAP-2026-10-06-v5.2.
-- Seed every table from the CSV of the same name in data/. Load order = order below.
CREATE TABLE offering (offering_id TEXT PRIMARY KEY, offering_name TEXT NOT NULL UNIQUE, short_code TEXT NOT NULL UNIQUE);
CREATE TABLE capability (capability_id TEXT PRIMARY KEY, offering_id TEXT NOT NULL REFERENCES offering,
  capability_name TEXT NOT NULL, capability_type TEXT NOT NULL CHECK (capability_type IN ('L2_CAPABILITY','DATA_PRODUCT')), description TEXT NOT NULL);
CREATE TABLE gap_cluster (gap_cluster_id TEXT PRIMARY KEY, candidate_offering TEXT NOT NULL, finding TEXT NOT NULL,
  is_active BOOLEAN NOT NULL DEFAULT true);          -- retired clusters stay, inactive; new GAP decisions may only name an active one
-- Platform registry: canonical GTM platforms (incl. the 10 not yet in GSIM), each offering's GTM stack, and the GSIM aliases.
CREATE TABLE platform_registry (platform_id TEXT PRIMARY KEY, platform_name TEXT NOT NULL UNIQUE, in_gsim BOOLEAN NOT NULL);
CREATE TABLE offering_platform_stack (offering_id TEXT NOT NULL REFERENCES offering, platform_id TEXT NOT NULL REFERENCES platform_registry,
  PRIMARY KEY (offering_id, platform_id));            -- data/offering_platform_stack.csv: 51 rows
CREATE TABLE platform_alias (gsim_platform TEXT NOT NULL, platform_id TEXT NOT NULL REFERENCES platform_registry,
  PRIMARY KEY (gsim_platform, platform_id));          -- data/platform_alias.csv: 13 rows. A new GSIM platform = one alias row.
-- The 31 current pairs are DERIVED, never maintained by hand (data/offering_tech_stack.csv is the expected result).
CREATE VIEW offering_tech_stack AS
SELECT DISTINCT s.offering_id, a.gsim_platform FROM offering_platform_stack s JOIN platform_alias a ON a.platform_id = s.platform_id;
CREATE TABLE service_type (service_type TEXT PRIMARY KEY, definition TEXT NOT NULL);
CREATE TABLE scope_item (si_id TEXT PRIMARY KEY, platform TEXT NOT NULL, group_name TEXT NOT NULL, template_name TEXT NOT NULL,
  description TEXT, role TEXT, estimating_factor TEXT, hours_l1 NUMERIC, hours_l2 NUMERIC, hours_l3 NUMERIC,
  UNIQUE (platform, group_name, template_name));
CREATE TABLE scope_item_mapping (                              -- one row per scope item (data/final_mapping.csv)
  si_id TEXT PRIMARY KEY REFERENCES scope_item,
  status TEXT NOT NULL CHECK (status IN ('PRODUCTISED','ENABLING','GAP','DELIVERY_SERVICE')),
  offering_id TEXT REFERENCES offering, capability_id TEXT REFERENCES capability,
  gap_cluster_id TEXT REFERENCES gap_cluster, service_type TEXT REFERENCES service_type,
  confidence TEXT NOT NULL CHECK (confidence IN ('H','M','L')),
  decision_status TEXT NOT NULL CHECK (decision_status IN ('FINAL','PENDING_RULING')), ruling_id TEXT, sme_check TEXT,
  rationale TEXT NOT NULL, mapping_version TEXT NOT NULL,
  method TEXT NOT NULL DEFAULT 'REFERENCE' CHECK (method IN ('REFERENCE','AUTO_LINK','AUTO_OFFERING_CONFIRM_CAPABILITY','SME')),
  override_reason TEXT, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK ((status='PRODUCTISED' AND offering_id IS NOT NULL AND capability_id IS NOT NULL AND gap_cluster_id IS NULL AND service_type IS NULL)
      OR (status='GAP' AND gap_cluster_id IS NOT NULL AND offering_id IS NULL AND capability_id IS NULL AND service_type IS NULL)
      OR (status='DELIVERY_SERVICE' AND service_type IS NOT NULL AND offering_id IS NULL AND capability_id IS NULL AND gap_cluster_id IS NULL)
      OR (status='ENABLING' AND offering_id IS NULL AND capability_id IS NULL AND gap_cluster_id IS NULL AND service_type IS NULL)),
  CHECK ((decision_status='PENDING_RULING') = (ruling_id IS NOT NULL)));
CREATE TABLE scope_item_link (                                 -- primary + secondary links (data/links.csv)
  si_id TEXT NOT NULL REFERENCES scope_item, offering_id TEXT NOT NULL REFERENCES offering, capability_id TEXT REFERENCES capability,
  link_type TEXT NOT NULL CHECK (link_type IN ('DELIVERS','ENABLES')), confidence TEXT NOT NULL CHECK (confidence IN ('H','M','L')),
  is_primary BOOLEAN NOT NULL,
  CHECK ((link_type='DELIVERS') = (capability_id IS NOT NULL)), UNIQUE (si_id, offering_id, capability_id, link_type));
CREATE UNIQUE INDEX one_primary_per_item ON scope_item_link (si_id) WHERE is_primary;
-- Every link, primary or secondary, DELIVERS or ENABLES, must sit inside its offering's GTM tech stack.
-- 'Change Management' and 'Data Migration' are GSIM practice labels, not technologies, and are exempt.
CREATE FUNCTION trg_link_inside_tech_stack() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_platform text;
BEGIN
  SELECT platform INTO v_platform FROM scope_item WHERE si_id = NEW.si_id;
  IF v_platform IN ('Change Management','Data Migration') THEN RETURN NEW; END IF;
  IF NOT EXISTS (SELECT 1 FROM offering_tech_stack t WHERE t.offering_id = NEW.offering_id AND t.gsim_platform = v_platform) THEN
    RAISE EXCEPTION 'Link % -> % rejected: % is not in the offering tech stack', NEW.si_id, NEW.offering_id, v_platform;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER link_inside_tech_stack BEFORE INSERT OR UPDATE ON scope_item_link FOR EACH ROW EXECUTE FUNCTION trg_link_inside_tech_stack();
-- One scope item may serve many offerings. Membership = every link; the primary is attribution default + sort order only.
CREATE VIEW v_offering_membership AS
SELECT l.offering_id, l.si_id, l.link_type, l.capability_id, l.is_primary FROM scope_item_link l;
CREATE TABLE routing_rule (rule_id TEXT PRIMARY KEY, priority INT NOT NULL UNIQUE, platform_regex TEXT NOT NULL, group_regex TEXT,
  template_regex TEXT, offering_id TEXT NOT NULL REFERENCES offering, rationale TEXT NOT NULL);
CREATE TABLE companion_rule (rule_id TEXT PRIMARY KEY, primary_capability TEXT NOT NULL, platform_regex TEXT, text_regex TEXT,
  companion_capability TEXT NOT NULL REFERENCES capability, origin TEXT NOT NULL CHECK (origin IN ('DERIVED','CURATED')),
  evidence TEXT NOT NULL, active BOOLEAN NOT NULL DEFAULT true);   -- proposes secondary links; a proposal is never auto-approved
CREATE TABLE service_rule (rule_id TEXT PRIMARY KEY, priority INT NOT NULL UNIQUE, platform_regex TEXT, group_regex TEXT, template_regex TEXT,
  exclude_regex TEXT, service_type TEXT NOT NULL, rationale TEXT NOT NULL);   -- service_type may be PRODUCTISED_SERVICE (GTM-sold exception)
-- Not estimable is DERIVED, never stored: a capability leaves this view the moment any DELIVERS link to it is approved.
CREATE VIEW v_capability_not_estimable AS
SELECT c.capability_id, c.offering_id, c.capability_name FROM capability c
WHERE NOT EXISTS (SELECT 1 FROM scope_item_link l WHERE l.capability_id = c.capability_id AND l.link_type = 'DELIVERS');
-- Integrity view the app should keep empty: primary link must agree with the mapping row.
CREATE VIEW v_mapping_link_mismatch AS
SELECT m.si_id FROM scope_item_mapping m LEFT JOIN scope_item_link l ON l.si_id=m.si_id AND l.is_primary
WHERE (m.status='PRODUCTISED' AND (l.capability_id IS DISTINCT FROM m.capability_id)) OR (m.status<>'PRODUCTISED' AND l.si_id IS NOT NULL);
