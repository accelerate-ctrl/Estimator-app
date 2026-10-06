-- 0016 — governance for the offering layer, inside schema "offering" only (PLAN.md §33.2–33.3).
--
-- 0015 is the mapping contract's schema.sql byte for byte (MAP-2026-10-06-v5.5):
-- the offerings (8 productised + 21 data-product offerings under Data
-- Modernization), 50 capabilities, the registry, the rules, one decision per
-- Scope Item, every link, and the relationship rules R1–R4 as composite
-- foreign keys. This migration adds what the application needs to REVIEW
-- those rows and nothing that loosens a constraint 0015 wrote:
--
--   S60  review columns on the decision and the link (status, origin, who, when)
--   S61  provenance and activity on the rules, the clusters and the aliases;
--        the two relationships 0015 leaves to the loader, closed in DDL
--   S62  what a deleted link leaves behind (history, never silence)
--   S63  the functions the screens, the loader and the triggers share
--   S64  the decision validator and the primary link kept in step
--   S65  the sync ledger: a later reference proposes, never overwrites
--   S66  what the application reads: decision, membership, rail, trace, filters
--   S67  the estimate side: the deal's offerings and one resolution per line
--   S68  the overview and the data-quality views
--   S69  grants (conditional; roles.sql runs after the migrations on a fresh database)
--
-- ISOLATION: every object here is in schema offering. The GSIM, the Capability
-- Catalogue mapping, capref, offref, estimate, dq and mapping are read where
-- named and never created, altered or written.

-- ---------------------------------------------------------------------------
-- S60  review columns
-- ---------------------------------------------------------------------------
ALTER TABLE offering.scope_item_mapping
  ADD COLUMN IF NOT EXISTS mapping_status       text NOT NULL DEFAULT 'PROPOSED'
    CHECK (mapping_status IN ('PROPOSED','IN_REVIEW','APPROVED','REJECTED','STALE','RETIRED')),
  ADD COLUMN IF NOT EXISTS origin               text NOT NULL DEFAULT 'REFERENCE'
    CHECK (origin IN ('REFERENCE','AUTOLINK','USER','SYNC')),
  ADD COLUMN IF NOT EXISTS proposed_by          text NOT NULL DEFAULT 'reference',
  ADD COLUMN IF NOT EXISTS proposed_at          timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN IF NOT EXISTS reviewed_by          text,
  ADD COLUMN IF NOT EXISTS reviewed_at          timestamptz,
  ADD COLUMN IF NOT EXISTS capability_confirmed boolean NOT NULL DEFAULT true,
  ADD COLUMN IF NOT EXISTS rule_id              text REFERENCES offering.routing_rule(rule_id);
COMMENT ON COLUMN offering.scope_item_mapping.mapping_status IS 'PROPOSED until a person approves; only APPROVED decisions reach the Offering rail, the cards, the trace and a new estimate line.';
COMMENT ON COLUMN offering.scope_item_mapping.origin IS 'REFERENCE (the mapping workbook), AUTOLINK (the linker at publication), USER (a reviewer''s decision or ruling), SYNC.';
COMMENT ON COLUMN offering.scope_item_mapping.capability_confirmed IS 'False while the linker has placed the offering (AUTO_OFFERING_CONFIRM_CAPABILITY) and a person has yet to confirm the capability — or, for Data Modernization, the data-product offering.';
COMMENT ON COLUMN offering.scope_item_mapping.rule_id IS 'The routing rule that decided the offering; filled by the validator when the caller left it blank.';
CREATE INDEX IF NOT EXISTS scope_item_mapping_status_idx ON offering.scope_item_mapping (mapping_status, status);
CREATE INDEX IF NOT EXISTS scope_item_mapping_offering_idx ON offering.scope_item_mapping (offering_id, mapping_status);

ALTER TABLE offering.scope_item_link
  ADD COLUMN IF NOT EXISTS link_id        bigint GENERATED ALWAYS AS IDENTITY,
  ADD COLUMN IF NOT EXISTS mapping_status text NOT NULL DEFAULT 'PROPOSED'
    CHECK (mapping_status IN ('PROPOSED','IN_REVIEW','APPROVED','REJECTED','STALE','RETIRED')),
  ADD COLUMN IF NOT EXISTS origin         text NOT NULL DEFAULT 'REFERENCE'
    CHECK (origin IN ('REFERENCE','AUTOLINK','USER','SYNC')),
  ADD COLUMN IF NOT EXISTS proposed_by    text NOT NULL DEFAULT 'reference',
  ADD COLUMN IF NOT EXISTS proposed_at    timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN IF NOT EXISTS reviewed_by    text,
  ADD COLUMN IF NOT EXISTS reviewed_at    timestamptz,
  ADD COLUMN IF NOT EXISTS mapping_version text,
  ADD COLUMN IF NOT EXISTS rationale      text;
CREATE UNIQUE INDEX IF NOT EXISTS scope_item_link_link_id_key ON offering.scope_item_link (link_id);
CREATE INDEX IF NOT EXISTS scope_item_link_offering_idx ON offering.scope_item_link (offering_id, link_type, mapping_status);
CREATE INDEX IF NOT EXISTS scope_item_link_sub_offering_idx ON offering.scope_item_link (sub_offering_id) WHERE sub_offering_id IS NOT NULL;
COMMENT ON COLUMN offering.scope_item_link.mapping_status IS 'The primary row carries its decision''s status (kept in step by trigger); a secondary row is approved or rejected on its own. Only APPROVED rows are membership.';
COMMENT ON COLUMN offering.scope_item_link.rationale IS 'Why the link exists: "companion rule C01", a reviewer''s words, or the reference version.';

-- ---------------------------------------------------------------------------
-- S61  provenance and activity on the reference tables; two relationships closed
-- ---------------------------------------------------------------------------
ALTER TABLE offering.routing_rule
  ADD COLUMN IF NOT EXISTS is_active      boolean NOT NULL DEFAULT true,
  ADD COLUMN IF NOT EXISTS source_version text,
  -- R1 on routing rules too: 0015's plain FK would accept a data-product offering here
  ADD COLUMN IF NOT EXISTS offering_level text NOT NULL DEFAULT 'OFFERING' CHECK (offering_level = 'OFFERING');
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'routing_rule_offering_is_productised') THEN
    ALTER TABLE offering.routing_rule ADD CONSTRAINT routing_rule_offering_is_productised
      FOREIGN KEY (offering_id, offering_level) REFERENCES offering.offering (offering_id, offering_level);
  END IF;
END $$;
ALTER TABLE offering.service_rule
  ADD COLUMN IF NOT EXISTS is_active      boolean NOT NULL DEFAULT true,
  ADD COLUMN IF NOT EXISTS source_version text;
ALTER TABLE offering.companion_rule ADD COLUMN IF NOT EXISTS source_version text;
ALTER TABLE offering.gap_cluster
  ADD COLUMN IF NOT EXISTS retired_version text,
  ADD COLUMN IF NOT EXISTS source_version  text;
ALTER TABLE offering.platform_registry ADD COLUMN IF NOT EXISTS source_version text;
ALTER TABLE offering.offering_platform_stack ADD COLUMN IF NOT EXISTS source_version text;
ALTER TABLE offering.platform_alias
  ADD COLUMN IF NOT EXISTS registered_by  text NOT NULL DEFAULT 'reference',
  ADD COLUMN IF NOT EXISTS registered_at  timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN IF NOT EXISTS source_version text;
COMMENT ON COLUMN offering.routing_rule.is_active IS 'An Administrator may retire or restore a rule; the guard below refuses a change that stops the active rules reproducing the reference. Never added or deleted from a screen.';
COMMENT ON COLUMN offering.gap_cluster.retired_version IS 'The contract version that dropped the cluster. A retired cluster stays, inactive: a frozen resolution may name it; a new GAP decision may not.';

-- a companion target is a capability or a data-product offering: 0015 keeps it as text, so the kind is checked here
CREATE OR REPLACE FUNCTION offering.target_exists(p_target text) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT p_target IS NOT NULL AND (
         EXISTS (SELECT 1 FROM offering.offering_capability c WHERE c.capability_id = p_target)
      OR EXISTS (SELECT 1 FROM offering.offering o WHERE o.offering_id = p_target AND o.offering_level = 'DATA_PRODUCT_OFFERING'))
$$;
CREATE OR REPLACE FUNCTION offering.trg_check_companion_target() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT offering.target_exists(NEW.companion_target) THEN
    RAISE EXCEPTION 'Companion rule %: % is neither a capability nor a data-product offering', NEW.rule_id, NEW.companion_target USING ERRCODE = 'foreign_key_violation';
  END IF;
  IF right(NEW.primary_target, 1) <> '*' AND NOT offering.target_exists(NEW.primary_target) THEN
    RAISE EXCEPTION 'Companion rule %: primary target % is neither a capability nor a data-product offering', NEW.rule_id, NEW.primary_target USING ERRCODE = 'foreign_key_violation';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS check_companion_target ON offering.companion_rule;
CREATE TRIGGER check_companion_target BEFORE INSERT OR UPDATE ON offering.companion_rule
  FOR EACH ROW EXECUTE FUNCTION offering.trg_check_companion_target();

-- ---------------------------------------------------------------------------
-- S62  what a deleted link leaves behind
-- ---------------------------------------------------------------------------
-- 0015's v_relationship_violations counts a DELIVERS link on a non-productised
-- item, and any link on a gap or a delivery service, whatever its status — so
-- a link that no longer fits its item's decision cannot be kept as REJECTED
-- history in the link table. It is removed, and this table keeps every removed
-- row with who removed it and why: never deleted silently.
CREATE TABLE IF NOT EXISTS offering.scope_item_link_history (
  history_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  link_id         bigint,
  si_id           text NOT NULL,
  offering_id     text NOT NULL,
  sub_offering_id text,
  capability_id   text,
  link_type       text NOT NULL,
  confidence      text,
  is_primary      boolean,
  mapping_status  text,
  origin          text,
  mapping_version text,
  rationale       text,
  removed_at      timestamptz NOT NULL DEFAULT now(),
  removed_by      text NOT NULL,
  reason          text
);
COMMENT ON TABLE offering.scope_item_link_history IS 'Every link row ever removed from offering.scope_item_link, with who removed it and why. The link table holds only what fits each item''s decision (0015''s v_relationship_violations); this holds what no longer did.';
CREATE OR REPLACE FUNCTION offering.trg_link_history() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  INSERT INTO offering.scope_item_link_history
    (link_id, si_id, offering_id, sub_offering_id, capability_id, link_type, confidence, is_primary, mapping_status, origin, mapping_version, rationale, removed_by, reason)
  VALUES (OLD.link_id, OLD.si_id, OLD.offering_id, OLD.sub_offering_id, OLD.capability_id, OLD.link_type, OLD.confidence, OLD.is_primary,
          OLD.mapping_status, OLD.origin, OLD.mapping_version, OLD.rationale,
          coalesce(nullif(current_setting('offering.actor', true), ''), current_user),
          nullif(current_setting('offering.reason', true), ''));
  RETURN OLD;
END $$;
DROP TRIGGER IF EXISTS link_history ON offering.scope_item_link;
CREATE TRIGGER link_history AFTER DELETE ON offering.scope_item_link FOR EACH ROW EXECUTE FUNCTION offering.trg_link_history();

-- ---------------------------------------------------------------------------
-- S63  the functions the screens, the loader and the triggers share
-- ---------------------------------------------------------------------------
-- The routing rules, first active rule by priority. Patterns are PostgreSQL ARE
-- (the loader rewrites Python's \b as \y); platform case-sensitive, group and
-- template case-insensitive, as the contract's router.
CREATE OR REPLACE FUNCTION offering.route_offering(p_platform text, p_group text, p_template text)
RETURNS TABLE (offering_id text, rule_id text) LANGUAGE sql STABLE AS $$
  SELECT r.offering_id, r.rule_id FROM (
    SELECT r.offering_id, r.rule_id FROM offering.routing_rule r
     WHERE r.is_active
       AND coalesce(p_platform, '') ~ r.platform_regex
       AND (r.group_regex    IS NULL OR coalesce(p_group, '')    ~* r.group_regex)
       AND (r.template_regex IS NULL OR coalesce(p_template, '') ~* r.template_regex)
     ORDER BY r.priority LIMIT 1
  ) r
  UNION ALL
  SELECT NULL::text, 'NO_RULE'::text
   WHERE NOT EXISTS (
    SELECT 1 FROM offering.routing_rule r
     WHERE r.is_active
       AND coalesce(p_platform, '') ~ r.platform_regex
       AND (r.group_regex    IS NULL OR coalesce(p_group, '')    ~* r.group_regex)
       AND (r.template_regex IS NULL OR coalesce(p_template, '') ~* r.template_regex))
$$;
COMMENT ON FUNCTION offering.route_offering(text, text, text) IS 'The contract''s router: (offering_id, rule_id), or (NULL, NO_RULE) when no active rule matches.';

-- The service rules, run BEFORE routing: the first active rule whose patterns
-- match (and whose exclusion does not) names the delivery-service type;
-- PRODUCTISED_SERVICE is the GTM-sold exception (the productised path).
CREATE OR REPLACE FUNCTION offering.detect_service(p_platform text, p_group text, p_template text)
RETURNS TABLE (service_type text, rule_id text) LANGUAGE sql STABLE AS $$
  SELECT r.service_type, r.rule_id FROM offering.service_rule r
   WHERE r.is_active
     AND (r.platform_regex IS NULL OR coalesce(p_platform, '') ~  r.platform_regex)
     AND (r.group_regex    IS NULL OR coalesce(p_group, '')    ~* r.group_regex)
     AND (r.template_regex IS NULL OR coalesce(p_template, '') ~* r.template_regex)
     AND (r.exclude_regex  IS NULL OR NOT (coalesce(p_template, '') ~* r.exclude_regex))
   ORDER BY r.priority LIMIT 1
$$;

-- The GSIM Platform is in the offering's GTM stack (the registry × the aliases);
-- Change Management and Data Migration are practice labels and pass everywhere.
CREATE OR REPLACE FUNCTION offering.platform_in_stack(p_platform text, p_offering text) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT p_platform IN ('Change Management','Data Migration')
      OR EXISTS (SELECT 1 FROM offering.offering_tech_stack t WHERE t.offering_id = p_offering AND t.gsim_platform = p_platform)
$$;
-- The platform guard, DERIVED from the active routing rules (D-N3): an offering
-- may be a PRIMARY offering for a Platform when some active rule routes that
-- Platform to it. Secondary links need only the stack.
CREATE OR REPLACE FUNCTION offering.platform_allowed(p_platform text, p_offering text) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM offering.routing_rule r
                  WHERE r.is_active AND r.offering_id = p_offering AND coalesce(p_platform, '') ~ r.platform_regex)
$$;
CREATE OR REPLACE VIEW offering.v_platform_guard AS
SELECT DISTINCT p.platform_name, r.offering_id
  FROM gsim.platform p JOIN offering.routing_rule r ON r.is_active AND p.platform_name ~ r.platform_regex;
COMMENT ON VIEW offering.v_platform_guard IS 'Which offerings may be a PRIMARY offering for which GSIM Platform — derived from the active routing rules, never maintained by hand (18 pairs in v5.5).';

-- What a target is: a capability of one of the seven offerings, or a
-- data-product offering of Data Modernization (under its one capability).
CREATE OR REPLACE VIEW offering.v_target AS
SELECT c.capability_id AS target_id, 'CAPABILITY'::text AS target_type, c.offering_id, NULL::text AS sub_offering_id, c.capability_id,
       c.capability_name AS target_name, c.description
  FROM offering.offering_capability c WHERE c.offering_id <> 'OFF-DMOD'
UNION ALL
SELECT o.offering_id, 'DATA_PRODUCT_OFFERING', o.parent_offering_id, o.offering_id,
       (SELECT k.capability_id FROM offering.offering_capability k WHERE k.offering_id = o.parent_offering_id),
       o.offering_name, coalesce(o.description, '')
  FROM offering.offering o WHERE o.offering_level = 'DATA_PRODUCT_OFFERING';
COMMENT ON VIEW offering.v_target IS 'What distinguishes a productised item: a GTM capability (seven offerings) or a data-product offering (Data Modernization, whose data products all sit under OFF-DMOD.C01). 70 rows in v5.5.';

-- Companion rules propose secondary links (never approved by code): the rules
-- whose primary target matches (exactly, or by prefix with *), whose patterns
-- match the Platform and the text, and whose companion offering runs on the Platform.
CREATE OR REPLACE FUNCTION offering.propose_companions(p_primary_target text, p_platform text, p_text text)
RETURNS TABLE (target_id text, target_type text, offering_id text, sub_offering_id text, capability_id text, rule_id text) LANGUAGE sql STABLE AS $$
  SELECT t.target_id, t.target_type, t.offering_id, t.sub_offering_id, t.capability_id, c.rule_id
    FROM offering.companion_rule c
    JOIN offering.v_target t ON t.target_id = c.companion_target
   WHERE c.active
     AND (c.primary_target = p_primary_target
          OR (right(c.primary_target, 1) = '*' AND left(p_primary_target, length(c.primary_target) - 1) = left(c.primary_target, length(c.primary_target) - 1)))
     AND (c.platform_regex IS NULL OR coalesce(p_platform, '') ~ c.platform_regex)
     AND (c.text_regex IS NULL OR coalesce(p_text, '') ~* c.text_regex)
     AND c.companion_target <> p_primary_target
     AND offering.platform_in_stack(p_platform, t.offering_id)
   ORDER BY c.rule_id
$$;

-- Retiring or changing a rule is guarded like loading one: over the REFERENCE
-- decisions, the active routing rules must reproduce every productised
-- offering and the active service rules every delivery service with its type
-- and no other item.
CREATE OR REPLACE FUNCTION offering.rules_reproduce_reference()
RETURNS TABLE (routing_ok integer, routing_total integer, service_ok integer, service_total integer, service_false_positives integer)
LANGUAGE sql STABLE AS $$
  WITH ref AS (
    SELECT m.si_id, m.status, m.offering_id, m.service_type, s.platform_name, s.group_name, s.template_name
      FROM offering.scope_item_mapping m JOIN gsim.scope_item s ON s.si_id = m.si_id
     WHERE m.origin = 'REFERENCE'
  ), routed AS (
    SELECT r.status, r.offering_id, r.service_type, ro.offering_id AS routed, sv.service_type AS detected
      FROM ref r
      LEFT JOIN LATERAL offering.route_offering(r.platform_name, r.group_name, r.template_name) ro ON true
      LEFT JOIN LATERAL offering.detect_service(r.platform_name, r.group_name, r.template_name) sv ON true
  )
  SELECT count(*) FILTER (WHERE status = 'PRODUCTISED' AND routed = offering_id)::integer,
         count(*) FILTER (WHERE status = 'PRODUCTISED')::integer,
         count(*) FILTER (WHERE status = 'DELIVERY_SERVICE' AND detected = service_type)::integer,
         count(*) FILTER (WHERE status = 'DELIVERY_SERVICE')::integer,
         count(*) FILTER (WHERE status <> 'DELIVERY_SERVICE' AND detected IS NOT NULL AND detected <> 'PRODUCTISED_SERVICE')::integer
    FROM routed
$$;
CREATE OR REPLACE FUNCTION offering.trg_guard_rule_change() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r record;
BEGIN
  SELECT * INTO r FROM offering.rules_reproduce_reference();
  IF r.routing_ok <> r.routing_total OR r.service_ok <> r.service_total OR r.service_false_positives <> 0 THEN
    RAISE EXCEPTION 'Rule change refused: the active rules would reproduce % of % productised offerings and % of % delivery services with % false positive(s); the reference must still be reproduced',
      r.routing_ok, r.routing_total, r.service_ok, r.service_total, r.service_false_positives USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS guard_routing_rule_change ON offering.routing_rule;
CREATE TRIGGER guard_routing_rule_change
  AFTER UPDATE OF is_active, priority, platform_regex, group_regex, template_regex, offering_id ON offering.routing_rule
  FOR EACH ROW EXECUTE FUNCTION offering.trg_guard_rule_change();
DROP TRIGGER IF EXISTS guard_service_rule_change ON offering.service_rule;
CREATE TRIGGER guard_service_rule_change
  AFTER UPDATE OF is_active, priority, platform_regex, group_regex, template_regex, exclude_regex, service_type ON offering.service_rule
  FOR EACH ROW EXECUTE FUNCTION offering.trg_guard_rule_change();

-- ---------------------------------------------------------------------------
-- S64  the decision validator, and the primary link kept in step
-- ---------------------------------------------------------------------------
-- 0015's CHECKs and composite keys hold the shape of a decision (R1–R3, the
-- four statuses). This validator holds the RULES: a GAP names an active
-- cluster; a delivery service is not the GTM-sold exception; a productised
-- offering is allowed as a primary offering for the Platform, sits in the
-- offering's stack, and agrees with the routing rule unless an override reason
-- is stated; the deciding rule is recorded when the caller left it blank. A
-- review (status, reviewer, confirmation) is not a new decision and is not
-- re-validated against rules that may have changed since.
CREATE OR REPLACE FUNCTION offering.trg_check_mapping() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_platform text; v_group text; v_template text; v_routed text; v_rule text;
BEGIN
  IF TG_OP = 'UPDATE'
     AND NEW.si_id = OLD.si_id
     AND NEW.status = OLD.status
     AND NEW.offering_id IS NOT DISTINCT FROM OLD.offering_id
     AND NEW.sub_offering_id IS NOT DISTINCT FROM OLD.sub_offering_id
     AND NEW.capability_id IS NOT DISTINCT FROM OLD.capability_id
     AND NEW.gap_cluster_id IS NOT DISTINCT FROM OLD.gap_cluster_id
     AND NEW.service_type IS NOT DISTINCT FROM OLD.service_type
     AND NEW.override_reason IS NOT DISTINCT FROM OLD.override_reason THEN
    RETURN NEW;
  END IF;
  IF NEW.status = 'GAP' THEN
    IF NEW.gap_cluster_id IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM offering.gap_cluster g WHERE g.gap_cluster_id = NEW.gap_cluster_id AND g.is_active) THEN
      RAISE EXCEPTION 'Gap cluster % is retired; a new gap decision names an active cluster', NEW.gap_cluster_id USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.status = 'DELIVERY_SERVICE' THEN
    IF NEW.service_type = 'PRODUCTISED_SERVICE' THEN
      RAISE EXCEPTION 'PRODUCTISED_SERVICE is the GTM-sold exception, not a delivery-service type' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.status <> 'PRODUCTISED' THEN
    RETURN NEW;
  END IF;
  SELECT s.platform_name, s.group_name, s.template_name INTO v_platform, v_group, v_template FROM gsim.scope_item s WHERE s.si_id = NEW.si_id;
  IF NOT offering.platform_allowed(v_platform, NEW.offering_id) THEN
    RAISE EXCEPTION 'Offering % is not allowed for platform %', NEW.offering_id, v_platform USING ERRCODE = 'check_violation';
  END IF;
  IF NOT offering.platform_in_stack(v_platform, NEW.offering_id) THEN
    RAISE EXCEPTION 'Link % -> % rejected: % is not in the offering tech stack', NEW.si_id, NEW.offering_id, v_platform USING ERRCODE = 'check_violation';
  END IF;
  SELECT r.offering_id, r.rule_id INTO v_routed, v_rule FROM offering.route_offering(v_platform, v_group, v_template) r;
  IF v_routed IS DISTINCT FROM NEW.offering_id AND (NEW.override_reason IS NULL OR length(trim(NEW.override_reason)) = 0) THEN
    RAISE EXCEPTION 'Offering % disagrees with routing rule % (%); an override reason is required',
      NEW.offering_id, v_rule, coalesce(v_routed, 'no offering') USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.rule_id IS NULL AND v_routed IS NOT NULL THEN
    NEW.rule_id := v_rule;
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS check_mapping ON offering.scope_item_mapping;
CREATE TRIGGER check_mapping BEFORE INSERT OR UPDATE ON offering.scope_item_mapping
  FOR EACH ROW EXECUTE FUNCTION offering.trg_check_mapping();

-- The primary link is a ROW in scope_item_link (0015: is_primary, one per item,
-- required by v_relationship_violations to match the decision). The decision
-- row is what a person approves; this trigger writes the primary row through:
-- a PRODUCTISED decision has exactly one primary DELIVERS row mirroring it (same
-- offering, data product, capability, confidence, status, origin, reviewer);
-- when a decision leaves PRODUCTISED, the DELIVERS rows no longer fit and are
-- removed (to history); a GAP or a DELIVERY_SERVICE keeps no link at all.
CREATE OR REPLACE FUNCTION offering.trg_sync_primary_link() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_existing bigint;
BEGIN
  IF NEW.status = 'PRODUCTISED' THEN
    -- a non-primary row already naming the same target becomes the primary row
    SELECT l.link_id INTO v_existing FROM offering.scope_item_link l
     WHERE l.si_id = NEW.si_id AND l.link_type = 'DELIVERS' AND l.offering_id = NEW.offering_id
       AND l.sub_offering_id IS NOT DISTINCT FROM NEW.sub_offering_id AND l.capability_id IS NOT DISTINCT FROM NEW.capability_id;
    UPDATE offering.scope_item_link SET is_primary = false WHERE si_id = NEW.si_id AND is_primary AND (v_existing IS NULL OR link_id <> v_existing);
    IF v_existing IS NOT NULL THEN
      UPDATE offering.scope_item_link
         SET is_primary = true, confidence = NEW.confidence, mapping_status = NEW.mapping_status, origin = NEW.origin,
             proposed_by = NEW.proposed_by, proposed_at = NEW.proposed_at, reviewed_by = NEW.reviewed_by, reviewed_at = NEW.reviewed_at,
             mapping_version = NEW.mapping_version
       WHERE link_id = v_existing;
    ELSE
      INSERT INTO offering.scope_item_link
        (si_id, offering_id, sub_offering_id, capability_id, link_type, confidence, is_primary, mapping_status, origin,
         proposed_by, proposed_at, reviewed_by, reviewed_at, mapping_version, rationale)
      VALUES (NEW.si_id, NEW.offering_id, NEW.sub_offering_id, NEW.capability_id, 'DELIVERS', NEW.confidence, true, NEW.mapping_status, NEW.origin,
              NEW.proposed_by, NEW.proposed_at, NEW.reviewed_by, NEW.reviewed_at, NEW.mapping_version, 'the decision''s primary link');
    END IF;
    -- a former primary that now names a different target is no longer the decision: it goes to history
    DELETE FROM offering.scope_item_link WHERE si_id = NEW.si_id AND link_type = 'DELIVERS' AND NOT is_primary AND rationale = 'the decision''s primary link';
  ELSIF NEW.status = 'ENABLING' THEN
    DELETE FROM offering.scope_item_link WHERE si_id = NEW.si_id AND link_type = 'DELIVERS';
  ELSE
    DELETE FROM offering.scope_item_link WHERE si_id = NEW.si_id;
  END IF;
  RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS sync_primary_link ON offering.scope_item_mapping;
CREATE TRIGGER sync_primary_link AFTER INSERT OR UPDATE ON offering.scope_item_mapping
  FOR EACH ROW EXECUTE FUNCTION offering.trg_sync_primary_link();
-- a decision removed takes its links with it (to history); the loader and the
-- permanent-delete path are the only callers
CREATE OR REPLACE FUNCTION offering.trg_mapping_deleted() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  DELETE FROM offering.scope_item_link WHERE si_id = OLD.si_id;
  RETURN OLD;
END $$;
DROP TRIGGER IF EXISTS mapping_deleted ON offering.scope_item_mapping;
CREATE TRIGGER mapping_deleted AFTER DELETE ON offering.scope_item_mapping FOR EACH ROW EXECUTE FUNCTION offering.trg_mapping_deleted();

-- ---------------------------------------------------------------------------
-- S65  the sync ledger: a later reference proposes, never overwrites (D-M4)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS offering.reference_change (
  change_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  si_id           text NOT NULL REFERENCES gsim.scope_item(si_id) ON DELETE CASCADE,   -- a permanently deleted item takes its ledger rows (recorded in the deletion record); the app role never deletes here
  source_version  text NOT NULL,
  field_changes   text[] NOT NULL,
  previous        jsonb NOT NULL,
  proposed        jsonb NOT NULL,
  status          text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','APPLIED','DECLINED','SUPERSEDED')),
  created_at      timestamptz NOT NULL DEFAULT now(),
  decided_by      text,
  decided_at      timestamptz,
  note            text,
  CHECK ((status = 'PENDING') = (decided_at IS NULL))
);
CREATE INDEX IF NOT EXISTS reference_change_pending_idx ON offering.reference_change (si_id) WHERE status = 'PENDING';
COMMENT ON TABLE offering.reference_change IS 'A later version of the reference mapping differs from a decision a person approved or touched: the proposed row waits here for an Administrator to apply or decline. The decision stands until then. Never deleted; a newer version supersedes an older pending row. A re-key of a Data Modernization target (OFF-DMOD.Dnn -> OFF-DMOD-Dnn + OFF-DMOD.C01) is not a change and never lands here.';

-- ---------------------------------------------------------------------------
-- S66  what the application reads
-- ---------------------------------------------------------------------------
-- Membership: every APPROVED link on a published item. The primary is attribution default and sort order only.
CREATE OR REPLACE VIEW offering.v_membership AS
SELECT l.link_id, l.si_id, l.offering_id, l.sub_offering_id, l.link_type, l.capability_id, l.is_primary, l.confidence
  FROM offering.scope_item_link l
  JOIN offering.scope_item_mapping m ON m.si_id = l.si_id AND m.mapping_status = 'APPROVED'
  JOIN gsim.scope_item s ON s.si_id = l.si_id AND s.lifecycle_status = 'PUBLISHED'
 WHERE l.mapping_status = 'APPROVED';
COMMENT ON VIEW offering.v_membership IS 'One Scope Item may serve many offerings: every APPROVED link (DELIVERS = builds, ENABLES = enables) on a published item whose decision is approved. 0015''s v_offering_membership is every link whatever its state; this is what reaches a rail.';

-- The rail: one row per (published item, productised offering) it BUILDS for,
-- with the capabilities and data products it builds there, primary first.
CREATE OR REPLACE VIEW offering.v_rail AS
SELECT v.si_id, v.offering_id, o.offering_name, o.short_code,
       bool_or(v.is_primary) AS is_primary,
       array_agg(v.capability_id ORDER BY v.is_primary DESC, v.capability_id) AS capability_ids,
       (array_agg(v.capability_id ORDER BY v.is_primary DESC, v.capability_id))[1] AS capability_id,
       (array_agg(c.capability_name ORDER BY v.is_primary DESC, v.capability_id))[1] AS capability_name,
       array_remove(array_agg(v.sub_offering_id ORDER BY v.is_primary DESC, v.sub_offering_id), NULL) AS data_product_offering_ids,
       (array_agg(v.sub_offering_id ORDER BY v.is_primary DESC, v.sub_offering_id))[1] AS data_product_offering_id,
       (array_agg(so.offering_name ORDER BY v.is_primary DESC, v.sub_offering_id))[1] AS data_product_offering_name,
       min(v.confidence) FILTER (WHERE v.is_primary) AS confidence,
       min(m.method) AS method, min(m.rule_id) AS rule_id,
       bool_and(m.capability_confirmed) AS capability_confirmed,
       bool_or(m.reviewed_by = 'autolink' OR l.reviewed_by = 'autolink') AS auto_unconfirmed,
       'DIRECT_LINK'::text AS mapping_basis
  FROM offering.v_membership v
  JOIN offering.scope_item_link l ON l.link_id = v.link_id
  JOIN offering.scope_item_mapping m ON m.si_id = v.si_id
  JOIN offering.offering o ON o.offering_id = v.offering_id
  LEFT JOIN offering.offering so ON so.offering_id = v.sub_offering_id
  LEFT JOIN offering.offering_capability c ON c.capability_id = v.capability_id
 WHERE v.link_type = 'DELIVERS'
 GROUP BY v.si_id, v.offering_id, o.offering_name, o.short_code;
COMMENT ON VIEW offering.v_rail IS 'Effective offering membership for the rail, the cards, the trace and estimate attribution: one row per published item x productised offering it builds for (APPROVED DELIVERS links), the primary flagged, the data products and capabilities it builds there.';

CREATE OR REPLACE FUNCTION offering.filter_by_offering(p_offering_id text, p_include_enabling boolean DEFAULT false)
RETURNS TABLE (si_id text) LANGUAGE sql STABLE AS $$
  SELECT DISTINCT v.si_id FROM offering.v_membership v
   WHERE v.offering_id = p_offering_id AND (p_include_enabling OR v.link_type = 'DELIVERS')
$$;
CREATE OR REPLACE FUNCTION offering.filter_by_data_product(p_sub_offering_id text)
RETURNS TABLE (si_id text) LANGUAGE sql STABLE AS $$
  SELECT DISTINCT v.si_id FROM offering.v_membership v WHERE v.sub_offering_id = p_sub_offering_id AND v.link_type = 'DELIVERS'
$$;

-- Every published item's decision in one row, whatever its state, with the
-- three fields apart (offering, data-product offering, capability), what it
-- also builds and enables, the ruling it waits on, and what the rules say today.
CREATE OR REPLACE VIEW offering.v_scope_item_offering_decision AS
SELECT s.si_id, s.platform_name, s.group_name, s.template_name,
       m.status AS link_status, m.offering_id, o.offering_name,
       m.sub_offering_id AS data_product_offering_id, so.offering_name AS data_product_offering_name, so.category AS data_product_category,
       m.capability_id, c.capability_name,
       m.gap_cluster_id, g.candidate_offering AS gap_candidate_offering, g.is_active AS gap_cluster_active,
       m.service_type, st.definition AS service_type_definition,
       m.confidence, m.method, m.rule_id, m.override_reason, m.mapping_version, m.rationale,
       m.capability_confirmed, m.mapping_status, m.origin, m.decision_status, m.ruling_id, m.sme_check,
       m.proposed_by, m.proposed_at, m.reviewed_by, m.reviewed_at,
       (m.reviewed_by = 'autolink') AS auto_unconfirmed,
       (SELECT array_agg(x.offering_id ORDER BY x.offering_id) FROM offering.scope_item_link x
         WHERE x.si_id = s.si_id AND x.link_type = 'ENABLES' AND x.mapping_status = 'APPROVED') AS enables_offering_ids,
       (SELECT array_agg(x.offering_id || ':' || coalesce(x.sub_offering_id, x.capability_id) ORDER BY x.offering_id, x.sub_offering_id, x.capability_id) FROM offering.scope_item_link x
         WHERE x.si_id = s.si_id AND x.link_type = 'DELIVERS' AND NOT x.is_primary AND x.mapping_status = 'APPROVED') AS also_delivers,
       (SELECT array_agg(DISTINCT x.offering_id ORDER BY x.offering_id) FROM offering.scope_item_link x
         WHERE x.si_id = s.si_id AND x.link_type = 'DELIVERS' AND x.mapping_status = 'APPROVED') AS delivers_offering_ids,
       x.catalogue_offering_id,
       r.offering_id AS routed_offering_id, r.rule_id AS routed_rule_id,
       sv.service_type AS detected_service_type, sv.rule_id AS detected_service_rule_id
  FROM gsim.scope_item s
  LEFT JOIN offering.scope_item_mapping m ON m.si_id = s.si_id
  LEFT JOIN offering.offering o ON o.offering_id = m.offering_id
  LEFT JOIN offering.offering so ON so.offering_id = m.sub_offering_id
  LEFT JOIN offering.offering_capability c ON c.capability_id = m.capability_id
  LEFT JOIN offering.gap_cluster g ON g.gap_cluster_id = m.gap_cluster_id
  LEFT JOIN offering.service_type st ON st.service_type = m.service_type
  LEFT JOIN offering.offering_catalogue_crosswalk x ON x.offering_id = m.offering_id
  LEFT JOIN LATERAL offering.route_offering(s.platform_name, s.group_name, s.template_name) r ON true
  LEFT JOIN LATERAL offering.detect_service(s.platform_name, s.group_name, s.template_name) sv ON true
 WHERE s.lifecycle_status = 'PUBLISHED';
COMMENT ON VIEW offering.v_scope_item_offering_decision IS 'One row per published Scope Item with its offering decision in whatever state: offering, data-product offering and capability as separate fields, gap or service type, the ruling it waits on, what it also builds and enables, the catalogue offering it traces to, and what the rules would say today.';

-- Not estimable, as the contract measures it (0015 v_not_estimable: any DELIVERS
-- link); and newly estimable: targets whose first APPROVED link is young.
CREATE OR REPLACE VIEW offering.v_newly_estimable AS
WITH first_link AS (
  SELECT coalesce(l.sub_offering_id, l.capability_id) AS target_id, min(l.reviewed_at) AS first_approved_at
    FROM offering.scope_item_link l
   WHERE l.link_type = 'DELIVERS' AND l.mapping_status = 'APPROVED' AND l.reviewed_at IS NOT NULL
   GROUP BY 1
)
SELECT t.target_id, t.target_type, t.offering_id, t.target_name, f.first_approved_at
  FROM first_link f JOIN offering.v_target t ON t.target_id = f.target_id
 WHERE f.first_approved_at >= now() - interval '30 days';

-- ---------------------------------------------------------------------------
-- S67  the estimate side (moved out of schema estimate: isolation)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS offering.estimate_deal_offering (
  estimate_id    uuid NOT NULL REFERENCES estimate.estimate(estimate_id) ON DELETE CASCADE,
  offering_id    text NOT NULL,
  offering_level text NOT NULL DEFAULT 'OFFERING' CHECK (offering_level = 'OFFERING'),
  is_lead        boolean NOT NULL DEFAULT false,
  added_by       text NOT NULL, added_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (estimate_id, offering_id),
  FOREIGN KEY (offering_id, offering_level) REFERENCES offering.offering (offering_id, offering_level)
);
CREATE UNIQUE INDEX IF NOT EXISTS estimate_deal_offering_one_lead ON offering.estimate_deal_offering (estimate_id) WHERE is_lead;
COMMENT ON TABLE offering.estimate_deal_offering IS 'The Productised Offerings a deal is sold as, at most one marked lead. Optional (D-M2): with no lead, enabling and delivery-service lines resolve to UNALLOCATED.';

CREATE TABLE IF NOT EXISTS offering.estimate_line_resolution (
  line_id                     uuid PRIMARY KEY REFERENCES estimate.estimate_line(line_id) ON DELETE CASCADE,
  method                      text NOT NULL CHECK (method IN ('OVERRIDE','HEADER_MATCH','HEADER_ENABLING','OFF_HEADER_CAPABILITY','DELIVERY_SERVICE','NOT_PRODUCTISED','ENABLING','NEW_ROW')),
  offering_id                 text,
  offering_name               text,                                   -- frozen display names, like the attribution tables
  sub_offering_id             text,
  data_product_offering_name  text,
  capability_id               text,
  capability_name             text,
  gap_cluster_id              text REFERENCES offering.gap_cluster(gap_cluster_id),
  service_type                text REFERENCES offering.service_type(service_type),
  also_serves                 text[] NOT NULL DEFAULT '{}',
  bucket                      text NOT NULL DEFAULT 'OFFERING' CHECK (bucket IN ('OFFERING','UNALLOCATED','NOT_PRODUCTISED','NONE')),
  override_reason             text,
  resolved_at                 timestamptz NOT NULL DEFAULT now(),
  offering_level              text NOT NULL DEFAULT 'OFFERING' CHECK (offering_level = 'OFFERING'),
  sub_offering_level          text GENERATED ALWAYS AS (CASE WHEN sub_offering_id IS NOT NULL THEN 'DATA_PRODUCT_OFFERING' END) STORED,
  CONSTRAINT line_resolution_override_needs_reason CHECK (method <> 'OVERRIDE' OR (override_reason IS NOT NULL AND length(trim(override_reason)) > 0)),
  CONSTRAINT line_resolution_bucket_shape CHECK ((bucket = 'OFFERING') = (offering_id IS NOT NULL)),
  FOREIGN KEY (offering_id, offering_level) REFERENCES offering.offering (offering_id, offering_level),
  FOREIGN KEY (sub_offering_id, sub_offering_level, offering_id) REFERENCES offering.offering (offering_id, offering_level, parent_offering_id),
  CONSTRAINT line_resolution_capability_of_offering FOREIGN KEY (capability_id, offering_id) REFERENCES offering.offering_capability (capability_id, offering_id)
);
COMMENT ON TABLE offering.estimate_line_resolution IS 'Exactly one offering decision per estimate line — offering, data-product offering and capability as separate fields, frozen with their names when the line is added and recomputed only while its revision is editable. Precedence: OVERRIDE > HEADER_MATCH > HEADER_ENABLING > OFF_HEADER_CAPABILITY > DELIVERY_SERVICE > NOT_PRODUCTISED > ENABLING > NEW_ROW. bucket says which column the hours land in.';

-- The trace, as 0015 defines it, restricted to what reaches a rail (APPROVED, published)
CREATE OR REPLACE VIEW offering.v_scope_item_offering_trace_approved AS
SELECT t.* FROM offering.v_scope_item_offering_trace t
  JOIN offering.v_membership v ON v.si_id = t.si_id AND v.offering_id = t.offering_id AND v.link_type = t.link_type
   AND v.sub_offering_id IS NOT DISTINCT FROM t.data_product_offering_id AND v.capability_id IS NOT DISTINCT FROM t.capability_id;

-- ---------------------------------------------------------------------------
-- S68  the overview and the data-quality views
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW offering.v_dq_items_without_decision AS
SELECT s.si_id, s.platform_name, s.group_name, s.template_name
  FROM gsim.scope_item s
 WHERE s.lifecycle_status = 'PUBLISHED' AND NOT EXISTS (SELECT 1 FROM offering.scope_item_mapping m WHERE m.si_id = s.si_id);
COMMENT ON VIEW offering.v_dq_items_without_decision IS 'Published Scope Items with no offering decision in any state: the reviewer''s worklist after a publication the linker could not place (an unregistered Platform, no precedent, no rule).';
-- The two rails side by side, and the gap register (QA audit of the link, PLAN.md §35).
--
-- A Scope Item reaches the Capability Catalogue through the reviewed Platform and Group
-- bridges (mapping.v_scope_item_capability) and reaches a Productised Offering through its
-- reviewed decision (offering.scope_item_mapping). The catalogue's own derivation
-- (mapping.v_scope_item_offering: the offerings whose sub-capability matrix overlaps the
-- item's) is EVIDENCE for that decision, never the decision, and is never written from
-- here. This view is the one place the two are compared, per item, with a verdict a person
-- can read on the trace and the audit can count. Its `catalogue_first` is the derivation's
-- own first pick, which among tied candidates is an alphabetical tie-break — it is printed
-- for the record and is not an opinion about the item. offering.v_dq_contradicts_catalogue
-- is this view's DIFFERS and CATALOGUE_SILENT rows for approved decisions: one rule, one place.
CREATE OR REPLACE VIEW offering.v_rail_agreement AS
WITH derived AS (
  -- the sub-capability matrix (CATALOGUE_L2) and an approved commercial exception are evidence
  -- about what the item builds; a PLATFORM_DECLARED row says only that the offering uses the
  -- item's Platform and is kept apart, never a reason to call a decision contested
  SELECT d.si_id,
         array_agg(DISTINCT d.offering_id ORDER BY d.offering_id) FILTER (WHERE d.mapping_basis <> 'CATALOGUE_L3') AS catalogue_reaches,
         array_agg(DISTINCT d.offering_id ORDER BY d.offering_id) FILTER (WHERE d.mapping_basis = 'CATALOGUE_L3') AS catalogue_platform_declared,
         (array_agg(d.offering_id ORDER BY d.is_primary DESC, d.overlap_count DESC, d.offering_id) FILTER (WHERE d.mapping_basis <> 'CATALOGUE_L3'))[1] AS catalogue_first,
         bool_or(d.is_primary AND d.alignment_status = 'MULTIPLE_CANDIDATES') AS catalogue_first_is_tie_break
    FROM mapping.v_scope_item_offering d
    JOIN capref.capability_release r ON r.release_id = d.release_id AND r.is_current
   GROUP BY d.si_id
), caps AS (
  SELECT c.si_id, count(DISTINCT c.sub_cap_id) AS sub_capabilities, count(DISTINCT c.l3_id) AS l3_platforms
    FROM mapping.v_scope_item_capability c
    JOIN capref.capability_release r ON r.release_id = c.release_id AND r.is_current
   GROUP BY c.si_id
), base AS (
  SELECT s.si_id, s.platform_name, s.group_name, s.template_name,
         m.status AS link_status, m.mapping_status, m.offering_id, m.sub_offering_id AS data_product_offering_id,
         m.capability_id, m.gap_cluster_id, m.service_type,
         x.catalogue_offering_id,
         coalesce(d.catalogue_reaches, ARRAY[]::text[]) AS catalogue_reaches,
         coalesce(d.catalogue_platform_declared, ARRAY[]::text[]) AS catalogue_platform_declared,
         d.catalogue_first, coalesce(d.catalogue_first_is_tie_break, false) AS catalogue_first_is_tie_break,
         (SELECT array_agg(c ORDER BY c) FROM unnest(coalesce(d.catalogue_reaches, ARRAY[]::text[])) c
           WHERE EXISTS (SELECT 1 FROM offering.offering_catalogue_crosswalk k WHERE k.catalogue_offering_id = c)) AS catalogue_reaches_contracted,
         (SELECT array_agg(c ORDER BY c) FROM unnest(coalesce(d.catalogue_reaches, ARRAY[]::text[])) c
           WHERE NOT EXISTS (SELECT 1 FROM offering.offering_catalogue_crosswalk k WHERE k.catalogue_offering_id = c)) AS catalogue_reaches_uncontracted,
         coalesce(cp.sub_capabilities, 0) AS sub_capabilities, coalesce(cp.l3_platforms, 0) AS l3_platforms,
         (SELECT k.classification FROM mapping.scope_item_classification k
           WHERE k.si_id = s.si_id AND k.domain = 'CAPABILITY' AND k.mapping_status = 'APPROVED') AS capability_classification
    FROM gsim.scope_item s
    LEFT JOIN offering.scope_item_mapping m ON m.si_id = s.si_id
    LEFT JOIN offering.offering_catalogue_crosswalk x ON x.offering_id = m.offering_id
    LEFT JOIN derived d ON d.si_id = s.si_id
    LEFT JOIN caps cp ON cp.si_id = s.si_id
   WHERE s.lifecycle_status = 'PUBLISHED'
)
SELECT b.*,
       (b.sub_capabilities > 0) AS capability_reached,
       CASE
         WHEN b.link_status IS NULL                                                   THEN 'NO_DECISION'
         WHEN b.link_status IN ('ENABLING', 'DELIVERY_SERVICE')                       THEN 'NOT_APPLICABLE'
         WHEN b.link_status = 'PRODUCTISED' AND b.catalogue_offering_id = ANY(b.catalogue_reaches) THEN 'AGREES'
         WHEN b.link_status = 'PRODUCTISED' AND cardinality(b.catalogue_reaches) = 0  THEN 'CATALOGUE_SILENT'
         WHEN b.link_status = 'PRODUCTISED'                                           THEN 'DIFFERS'
         WHEN b.link_status = 'GAP' AND cardinality(b.catalogue_reaches) = 0          THEN 'GAP_OUTSIDE_CATALOGUE'
         WHEN b.link_status = 'GAP' AND b.catalogue_reaches_contracted IS NULL        THEN 'GAP_IN_UNCONTRACTED_OFFERING'
         WHEN b.link_status = 'GAP'                                                   THEN 'GAP_CONTESTED'
       END AS verdict
  FROM base b;
COMMENT ON VIEW offering.v_rail_agreement IS 'One row per published Scope Item: the reviewed offering decision beside what the catalogue''s own derivation reaches, with a verdict (AGREES, DIFFERS, CATALOGUE_SILENT; GAP_OUTSIDE_CATALOGUE, GAP_IN_UNCONTRACTED_OFFERING, GAP_CONTESTED; NOT_APPLICABLE for enabling and delivery-service rows; NO_DECISION). The decision is the link; the catalogue is evidence and is never written from here (PLAN.md §35, DEVIATIONS D-29.9).';

-- The gap register: every gap cluster with the items decided to it, how defendable the gap
-- is against the catalogue (verdicts above), the estimate evidence — lines in live (not
-- superseded) revisions that resolved NOT_PRODUCTISED to the cluster, with their hours — and
-- a hint when the cluster's candidate offering is the exact name or alias of a catalogue
-- offering (then it is not new intellectual property but an offering the contract does not
-- carry; the hint is a name equality printed for a person, never a join the data relies on).
CREATE OR REPLACE VIEW offering.v_gap_register AS
WITH items AS (
  SELECT a.gap_cluster_id,
         count(*) AS item_count,
         array_agg(a.si_id ORDER BY a.si_id) AS si_ids,
         count(*) FILTER (WHERE a.verdict = 'GAP_OUTSIDE_CATALOGUE') AS items_outside_catalogue,
         count(*) FILTER (WHERE a.verdict = 'GAP_IN_UNCONTRACTED_OFFERING') AS items_in_uncontracted_offering,
         count(*) FILTER (WHERE a.verdict = 'GAP_CONTESTED') AS items_contested,
         (SELECT array_agg(DISTINCT c ORDER BY c) FROM offering.v_rail_agreement a2, unnest(a2.catalogue_reaches) c
           WHERE a2.gap_cluster_id = a.gap_cluster_id AND a2.link_status = 'GAP' AND a2.mapping_status <> 'REJECTED') AS catalogue_reaches
    FROM offering.v_rail_agreement a
   WHERE a.link_status = 'GAP' AND a.mapping_status <> 'REJECTED'
   GROUP BY a.gap_cluster_id
), lines AS (
  SELECT r.gap_cluster_id,
         count(DISTINCT v.estimate_id) AS estimates,
         count(*) AS estimate_lines,
         coalesce(sum(coalesce(l.resolved_hours, estimate.line_resolved_hours(l))), 0) AS estimate_hours   -- what the line says now, as the revision screen prints it
    FROM offering.estimate_line_resolution r
    JOIN estimate.estimate_line l ON l.line_id = r.line_id
    JOIN estimate.estimate_revision v ON v.revision_id = l.revision_id AND v.status <> 'SUPERSEDED'
   WHERE r.method = 'NOT_PRODUCTISED'
   GROUP BY r.gap_cluster_id
)
SELECT g.gap_cluster_id, g.candidate_offering, g.finding, g.is_active, g.retired_version, g.source_version,
       coalesce(i.item_count, 0) AS item_count, coalesce(i.si_ids, ARRAY[]::text[]) AS si_ids,
       coalesce(i.items_outside_catalogue, 0) AS items_outside_catalogue,
       coalesce(i.items_in_uncontracted_offering, 0) AS items_in_uncontracted_offering,
       coalesce(i.items_contested, 0) AS items_contested,
       coalesce(i.catalogue_reaches, ARRAY[]::text[]) AS catalogue_reaches,
       (SELECT p.offering_id FROM offref.productised_offering p
          JOIN capref.capability_release r ON r.release_id = p.release_id AND r.is_current
         WHERE lower(p.offering_name) = lower(g.candidate_offering)
            OR EXISTS (SELECT 1 FROM offref.offering_alias al
                        WHERE al.release_id = p.release_id AND al.offering_id = p.offering_id
                          AND lower(al.alias_name) = lower(g.candidate_offering))
         ORDER BY p.offering_id LIMIT 1) AS catalogue_offering_named_alike,
       coalesce(e.estimates, 0) AS estimates, coalesce(e.estimate_lines, 0) AS estimate_lines,
       coalesce(e.estimate_hours, 0) AS estimate_hours
  FROM offering.gap_cluster g
  LEFT JOIN items i ON i.gap_cluster_id = g.gap_cluster_id
  LEFT JOIN lines e ON e.gap_cluster_id = g.gap_cluster_id;
COMMENT ON VIEW offering.v_gap_register IS 'Every gap cluster: the items decided to it and how the catalogue sees them, the estimate lines (live revisions) and hours resolved to it, and a name-equality hint when the candidate offering is already a catalogue offering. What the team builds that no productised offering covers (PLAN.md §35).';

-- Every productised offering the catalogue knows, and how the contract covers it: the contract
-- offering it is crosswalked to (none for the five the contract does not carry), the items the
-- catalogue's derivation reaches, the derivation's first pick (its tie-break among equals), and —
-- for an uncontracted offering — where those items were decided instead.
CREATE OR REPLACE VIEW offering.v_catalogue_offering_coverage AS
WITH reach AS (
  SELECT d.offering_id, d.si_id, d.is_primary
    FROM mapping.v_scope_item_offering d
    JOIN capref.capability_release r ON r.release_id = d.release_id AND r.is_current
)
SELECT p.offering_id AS catalogue_offering_id, p.offering_name, p.status AS catalogue_status,
       x.offering_id AS contract_offering_id, (x.offering_id IS NOT NULL) AS is_contracted,
       (SELECT count(DISTINCT si_id) FROM reach WHERE reach.offering_id = p.offering_id) AS items_reached,
       (SELECT count(*) FROM reach WHERE reach.offering_id = p.offering_id AND reach.is_primary) AS items_first_pick,
       (SELECT count(*) FROM offering.scope_item_mapping m
         WHERE m.offering_id = x.offering_id AND m.status = 'PRODUCTISED' AND m.mapping_status <> 'REJECTED') AS items_decided,
       (SELECT count(*) FROM reach JOIN offering.scope_item_mapping m ON m.si_id = reach.si_id
         WHERE reach.offering_id = p.offering_id AND reach.is_primary AND m.status = 'PRODUCTISED'
           AND m.offering_id IS DISTINCT FROM x.offering_id) AS first_pick_productised_elsewhere,
       (SELECT count(*) FROM reach JOIN offering.scope_item_mapping m ON m.si_id = reach.si_id
         WHERE reach.offering_id = p.offering_id AND reach.is_primary AND m.status = 'ENABLING') AS first_pick_enabling,
       (SELECT count(*) FROM reach JOIN offering.scope_item_mapping m ON m.si_id = reach.si_id
         WHERE reach.offering_id = p.offering_id AND reach.is_primary AND m.status = 'DELIVERY_SERVICE') AS first_pick_delivery_service,
       (SELECT count(*) FROM reach JOIN offering.scope_item_mapping m ON m.si_id = reach.si_id
         WHERE reach.offering_id = p.offering_id AND reach.is_primary AND m.status = 'GAP') AS first_pick_gap
  FROM offref.productised_offering p
  JOIN capref.capability_release r ON r.release_id = p.release_id AND r.is_current
  LEFT JOIN offering.offering_catalogue_crosswalk x ON x.catalogue_offering_id = p.offering_id;
COMMENT ON VIEW offering.v_catalogue_offering_coverage IS 'The catalogue''s productised offerings against the contract: crosswalked or not, items the derivation reaches, and where an uncontracted offering''s first-pick items were decided instead (PLAN.md §35).';

CREATE OR REPLACE VIEW offering.v_dq_contradicts_catalogue AS
SELECT a.si_id, a.platform_name, a.group_name, a.template_name, a.offering_id, a.catalogue_offering_id,
       a.catalogue_reaches, a.catalogue_platform_declared, a.verdict
  FROM offering.v_rail_agreement a
 WHERE a.mapping_status = 'APPROVED' AND a.verdict IN ('DIFFERS', 'CATALOGUE_SILENT');
COMMENT ON VIEW offering.v_dq_contradicts_catalogue IS 'Approved productised decisions whose offering the catalogue''s sub-capability derivation does not reach for the item (offering.v_rail_agreement DIFFERS and CATALOGUE_SILENT; read from mapping.v_scope_item_offering, never written). The decision stands; this is the evidence an SME may want to look at.';

CREATE OR REPLACE VIEW offering.v_dq_on_inactive_gap AS
SELECT m.si_id, m.gap_cluster_id, g.candidate_offering, g.retired_version, m.mapping_status
  FROM offering.scope_item_mapping m JOIN offering.gap_cluster g ON g.gap_cluster_id = m.gap_cluster_id
 WHERE m.status = 'GAP' AND NOT g.is_active AND m.mapping_status <> 'REJECTED';
CREATE OR REPLACE VIEW offering.v_dq_off_stack AS
SELECT l.link_id, l.si_id, s.platform_name, l.offering_id, l.sub_offering_id, l.capability_id, l.link_type, l.is_primary, l.mapping_status
  FROM offering.scope_item_link l JOIN gsim.scope_item s ON s.si_id = l.si_id
 WHERE l.mapping_status <> 'REJECTED' AND NOT offering.platform_in_stack(s.platform_name, l.offering_id);

-- The gate every write path and the loader check (docs/qa/DEVIATIONS.md, D-29.2). 0015's
-- v_relationship_violations is kept verbatim and is reported as it is on the Data Quality
-- screen; ONE of its row kinds is not a defect of a save but the reviewer's worklist — a
-- PUBLISHED Scope Item with no decision in any state, which publication leaves behind when
-- the linker cannot place an item (an unregistered Platform, no precedent, no rule) and
-- which offering.v_dq_items_without_decision lists for a person. This view is the package's
-- two integrity views with that one kind set aside, so the rule lives in one named object
-- rather than in the application's and the loader's own words.
CREATE OR REPLACE VIEW offering.v_integrity_violations AS
SELECT si_id, 'primary link disagrees with the decision row (mismatch view)'::text AS violation, 'v_mapping_link_mismatch'::text AS source
  FROM offering.v_mapping_link_mismatch
UNION ALL
SELECT si_id, violation, 'v_relationship_violations'
  FROM offering.v_relationship_violations
 WHERE violation <> 'published scope item has no offering decision';
COMMENT ON VIEW offering.v_integrity_violations IS 'Must be empty after every load and every save (the loader and the API roll back otherwise). 0015''s two integrity views, with the one row kind that is a worklist (a published item with no decision; see v_dq_items_without_decision) set aside. Nothing is relaxed: the package''s views are untouched and reported as they are.';

CREATE OR REPLACE VIEW offering.v_overview AS
SELECT
  (SELECT count(*) FROM offering.scope_item_mapping WHERE mapping_status IN ('PROPOSED','IN_REVIEW'))                      AS offering_links_pending,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE mapping_status = 'APPROVED' AND reviewed_by = 'autolink')         AS offering_links_unconfirmed,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE mapping_status = 'APPROVED' AND NOT capability_confirmed)         AS offering_capabilities_to_confirm,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE mapping_status = 'APPROVED')                                     AS offering_links_approved,
  (SELECT count(*) FROM offering.v_dq_items_without_decision)                                                               AS items_without_offering_link,
  (SELECT count(DISTINCT ruling_id) FROM offering.scope_item_mapping WHERE decision_status = 'PENDING_RULING')              AS offering_rulings_pending,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE decision_status = 'PENDING_RULING')                              AS offering_rows_pending_ruling,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE status = 'DELIVERY_SERVICE')                                     AS offering_links_delivery_service,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE mapping_status = 'APPROVED' AND reviewed_by = 'autolink')         AS offering_links_auto_unconfirmed,
  (SELECT count(*) FROM offering.scope_item_link WHERE NOT is_primary AND mapping_status = 'PROPOSED' AND origin = 'AUTOLINK') AS offering_companion_proposals_pending,
  (SELECT count(*) FROM offering.reference_change WHERE status = 'PENDING')                                                 AS offering_reference_changes_pending,
  (SELECT count(*) FROM offering.v_not_estimable)                                                                           AS offering_targets_not_estimable,
  (SELECT count(*) FROM offering.v_delivery_service_disagreement)                                                           AS offering_delivery_service_disagreements,
  (SELECT count(*) FROM offering.v_relationship_violations)                                                                 AS offering_relationship_violations,
  (SELECT count(*) FROM offering.v_integrity_violations)                                                                    AS offering_integrity_violations,
  (SELECT count(*) FROM offering.v_rail_agreement WHERE verdict IN ('DIFFERS', 'CATALOGUE_SILENT') AND mapping_status = 'APPROVED') AS offering_rails_differ,
  (SELECT count(*) FROM offering.scope_item_mapping WHERE status = 'GAP' AND mapping_status <> 'REJECTED')                   AS offering_gap_items,
  (SELECT coalesce(sum(estimate_lines), 0) FROM offering.v_gap_register)                                                    AS offering_gap_estimate_lines,
  (SELECT count(*) FROM offering.v_catalogue_offering_coverage WHERE NOT is_contracted)                                      AS offering_catalogue_offerings_uncontracted;
COMMENT ON VIEW offering.v_overview IS 'The offering layer''s counts for the Admin Console overview, merged by the API with mapping.v_console_overview (which the offering layer never touches).';

-- ---------------------------------------------------------------------------
-- S69  grants (conditional on the roles existing)
-- ---------------------------------------------------------------------------
DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT USAGE ON SCHEMA offering TO estimator_app;
    GRANT SELECT ON ALL TABLES IN SCHEMA offering TO estimator_app;
    GRANT INSERT, UPDATE, DELETE ON offering.scope_item_mapping, offering.scope_item_link,
                                   offering.estimate_deal_offering, offering.estimate_line_resolution TO estimator_app;
    GRANT INSERT ON offering.scope_item_link_history TO estimator_app;              -- written by trigger; never rewritten
    GRANT UPDATE ON offering.routing_rule, offering.service_rule TO estimator_app;   -- retire or restore, never add or delete
    GRANT INSERT ON offering.platform_alias TO estimator_app;                        -- register a platform: one row, never deleted from a screen
    GRANT INSERT, UPDATE ON offering.reference_change TO estimator_app;              -- decided, never unwritten
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA offering TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT USAGE ON SCHEMA offering TO estimator_readonly;
    GRANT SELECT ON ALL TABLES IN SCHEMA offering TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT USAGE ON SCHEMA offering TO estimator_sync;
    GRANT SELECT ON ALL TABLES IN SCHEMA offering TO estimator_sync;              -- the link does not move with a catalogue release
    GRANT INSERT, UPDATE ON offering.scope_item_mapping, offering.scope_item_link TO estimator_sync;   -- the custom-scope scout publishes and links
    GRANT INSERT ON offering.scope_item_link_history TO estimator_sync;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA offering TO estimator_sync;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT USAGE ON SCHEMA offering TO estimator_superuser;
    GRANT SELECT ON ALL TABLES IN SCHEMA offering TO estimator_superuser;
    GRANT INSERT, UPDATE, DELETE ON offering.scope_item_mapping, offering.scope_item_link,
                                   offering.estimate_deal_offering, offering.estimate_line_resolution TO estimator_superuser;
    GRANT INSERT ON offering.scope_item_link_history TO estimator_superuser;
    GRANT UPDATE ON offering.routing_rule, offering.service_rule TO estimator_superuser;
    GRANT INSERT, UPDATE ON offering.platform_alias, offering.reference_change TO estimator_superuser;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA offering TO estimator_superuser;
  END IF;
END $grants$;
