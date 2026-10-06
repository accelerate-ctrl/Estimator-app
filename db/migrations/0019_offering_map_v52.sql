-- 0019 — the offering mapping re-based on MAP-2026-10-06-v5.2 (PLAN.md §32, S42–S56).
--
-- WHY. The product owner's final mapping contract adds what 0016's layer could
-- not say: a fourth decision — DELIVERY_SERVICE, engagement work that leaves no
-- built component and belongs to no offering — with eight service types and
-- eleven rules that run before routing; one Scope Item serving MANY offerings
-- (membership is every DELIVERS link, the primary is attribution default and
-- sort order only); a platform REGISTRY from which the allowed (offering,
-- platform) pairs are derived, so a new GSIM platform is one alias row;
-- companion rules that PROPOSE secondary links for new items; "not estimable"
-- as a view over links, never stored; rulings a person decides on the review
-- screen; and a sync ledger so a later reference never silently overwrites a
-- decision a person approved or touched.
--
-- WHAT IS NOT TOUCHED. handoff/database/schema.sql, every capability bridge and
-- classification table, the catalogue derivation (mapping.v_scope_item_offering,
-- pinned by validation.sql), the estimates' frozen snapshots and attribution,
-- the scout (0017) and the edit record (0018). The 12 + 5 capability
-- classification rows of PLAN.md §32.2 are ROW changes the loader and the
-- ruling endpoint make, not DDL here.

-- ---------------------------------------------------------------------------
-- S43  the service vocabulary
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS offref.gtm_service_type (
  service_type    text PRIMARY KEY,
  definition      text NOT NULL,
  source_version  text NOT NULL
);
COMMENT ON TABLE offref.gtm_service_type IS
  'The eight delivery-service types of the mapping contract (MAP-2026-10-06-v5.2): engagement work that leaves no configured or built component in the client platform. A delivery service has no offering and is not an IP gap.';

-- ---------------------------------------------------------------------------
-- S42  the decision row learns the fourth status, the ruling, the service type
-- ---------------------------------------------------------------------------
-- The contract's rule ids allow a lower-case suffix (R12a, inserted between R12 and R13
-- without renumbering). 0016 pinned ^R[0-9]{2,}$; widen it, idempotently.
ALTER TABLE mapping.offering_routing_rule DROP CONSTRAINT IF EXISTS offering_routing_rule_rule_id_check;
ALTER TABLE mapping.offering_routing_rule ADD CONSTRAINT offering_routing_rule_rule_id_check
  CHECK (rule_id ~ '^R[0-9]{2,}[a-z]?$');

ALTER TABLE mapping.scope_item_offering_link
  ADD COLUMN IF NOT EXISTS service_type    text REFERENCES offref.gtm_service_type(service_type),
  ADD COLUMN IF NOT EXISTS decision_status text NOT NULL DEFAULT 'FINAL',
  ADD COLUMN IF NOT EXISTS ruling_id       text,
  ADD COLUMN IF NOT EXISTS sme_check       text;
DO $$
BEGIN
  ALTER TABLE mapping.scope_item_offering_link DROP CONSTRAINT IF EXISTS scope_item_offering_link_link_status_check;
  ALTER TABLE mapping.scope_item_offering_link ADD CONSTRAINT scope_item_offering_link_link_status_check
    CHECK (link_status IN ('PRODUCTISED','ENABLING','GAP','DELIVERY_SERVICE'));
  ALTER TABLE mapping.scope_item_offering_link DROP CONSTRAINT IF EXISTS offering_link_status_fields;
  ALTER TABLE mapping.scope_item_offering_link ADD CONSTRAINT offering_link_status_fields CHECK (
       (link_status = 'PRODUCTISED'      AND gtm_offering_id IS NOT NULL AND capability_id IS NOT NULL AND gap_cluster_id IS NULL     AND service_type IS NULL)
    OR (link_status = 'GAP'              AND gap_cluster_id IS NOT NULL  AND gtm_offering_id IS NULL AND capability_id IS NULL        AND service_type IS NULL)
    OR (link_status = 'DELIVERY_SERVICE' AND service_type IS NOT NULL    AND gtm_offering_id IS NULL AND capability_id IS NULL        AND gap_cluster_id IS NULL)
    OR (link_status = 'ENABLING'         AND gtm_offering_id IS NULL     AND capability_id IS NULL   AND gap_cluster_id IS NULL        AND service_type IS NULL));
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'offering_link_decision_status_check') THEN
    ALTER TABLE mapping.scope_item_offering_link ADD CONSTRAINT offering_link_decision_status_check
      CHECK (decision_status IN ('FINAL','PENDING_RULING'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'offering_link_ruling_shape') THEN
    ALTER TABLE mapping.scope_item_offering_link ADD CONSTRAINT offering_link_ruling_shape
      CHECK ((decision_status = 'PENDING_RULING') = (ruling_id IS NOT NULL));
  END IF;
END $$;
COMMENT ON COLUMN mapping.scope_item_offering_link.service_type IS 'The delivery-service type (DELIVERY_SERVICE rows only), from the service rules.';
COMMENT ON COLUMN mapping.scope_item_offering_link.decision_status IS 'FINAL, or PENDING_RULING while a product-owner ruling (ruling_id) is open on this row. A ruling changes only the rows carrying its id.';
COMMENT ON COLUMN mapping.scope_item_offering_link.sme_check IS 'The contract''s flag for an SME to look at: LOW_CONFIDENCE, POSSIBLE_GAP.';
CREATE INDEX IF NOT EXISTS scope_item_offering_link_ruling_idx ON mapping.scope_item_offering_link (ruling_id) WHERE ruling_id IS NOT NULL;

-- ---------------------------------------------------------------------------
-- S44  the service rules, and the detector in the database
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mapping.offering_service_rule (
  rule_id         text PRIMARY KEY CHECK (rule_id ~ '^S[0-9]{2,}$'),
  priority        integer NOT NULL UNIQUE CHECK (priority > 0),
  platform_regex  text,
  group_regex     text,
  template_regex  text,
  exclude_regex   text,
  service_type    text NOT NULL,            -- a gtm_service_type, or PRODUCTISED_SERVICE: the GTM-sold exception
  rationale       text NOT NULL,
  is_active       boolean NOT NULL DEFAULT true,
  source_version  text NOT NULL,
  CHECK (coalesce(platform_regex, group_regex, template_regex) IS NOT NULL),
  CHECK (service_type = 'PRODUCTISED_SERVICE' OR service_type ~ '^[A-Z_]+$')
);
COMMENT ON TABLE mapping.offering_service_rule IS
  'The contract''s service rules, run BEFORE routing: the first active rule whose patterns match (and whose exclusion does not) names the delivery-service type; PRODUCTISED_SERVICE forces the productised path (the GTM sells the activity). An Administrator may retire a rule (is_active) only while the active rules still reproduce the reference (trigger below); never add or delete one from a screen.';

CREATE OR REPLACE FUNCTION mapping.detect_service(p_platform text, p_group text, p_template text)
RETURNS TABLE (service_type text, rule_id text) LANGUAGE sql STABLE AS $$
  SELECT r.service_type, r.rule_id
    FROM mapping.offering_service_rule r
   WHERE r.is_active
     AND (r.platform_regex IS NULL OR coalesce(p_platform, '') ~  r.platform_regex)
     AND (r.group_regex    IS NULL OR coalesce(p_group, '')    ~* r.group_regex)
     AND (r.template_regex IS NULL OR coalesce(p_template, '') ~* r.template_regex)
     AND (r.exclude_regex  IS NULL OR NOT (coalesce(p_template, '') ~* r.exclude_regex))
   ORDER BY r.priority
   LIMIT 1
$$;
COMMENT ON FUNCTION mapping.detect_service(text, text, text) IS
  'The contract''s services.detect_service: first matching active rule by priority (platform case-sensitive, group and template case-insensitive, exclusion on the template). Empty when no rule matches.';

-- ---------------------------------------------------------------------------
-- S45  retired gap clusters stay, inactive
-- ---------------------------------------------------------------------------
ALTER TABLE mapping.offering_gap_cluster ADD COLUMN IF NOT EXISTS is_active boolean NOT NULL DEFAULT true;
ALTER TABLE mapping.offering_gap_cluster ADD COLUMN IF NOT EXISTS retired_version text;
COMMENT ON COLUMN mapping.offering_gap_cluster.is_active IS
  'False for a cluster a later contract retired (v5.2: GC-CHG, GC-DMIG, GC-MMS — their items became delivery services or enabling). Kept, never deleted: a frozen revision''s resolution may name it. A new or changed GAP decision may name only an active cluster.';

-- ---------------------------------------------------------------------------
-- S46  the platform registry, and the allowed pairs as a view
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS offref.gtm_platform (
  platform_id    text PRIMARY KEY,
  platform_name  text NOT NULL UNIQUE,
  in_gsim        boolean NOT NULL,
  source_version text NOT NULL
);
COMMENT ON TABLE offref.gtm_platform IS 'The canonical GTM platforms (21 in v5.2: 11 the GSIM already has, 10 not yet). Registering a GSIM Platform against one is a row in mapping.gsim_platform_alias.';
CREATE TABLE IF NOT EXISTS mapping.offering_platform_stack (
  gtm_offering_id text NOT NULL REFERENCES offref.gtm_offering(gtm_offering_id),
  platform_id     text NOT NULL REFERENCES offref.gtm_platform(platform_id),
  source_version  text NOT NULL,
  PRIMARY KEY (gtm_offering_id, platform_id)
);
COMMENT ON TABLE mapping.offering_platform_stack IS 'Each offering''s GTM technology stack by canonical platform (51 rows in v5.2). Changes only with the contract.';
CREATE TABLE IF NOT EXISTS mapping.gsim_platform_alias (
  gsim_platform  text NOT NULL REFERENCES gsim.platform(platform_name),
  platform_id    text NOT NULL REFERENCES offref.gtm_platform(platform_id),
  registered_by  text NOT NULL,
  registered_at  timestamptz NOT NULL DEFAULT now(),
  source_version text,
  PRIMARY KEY (gsim_platform, platform_id)
);
COMMENT ON TABLE mapping.gsim_platform_alias IS
  'Which canonical GTM platform(s) a GSIM Platform stands for (13 rows in v5.2). A new GSIM Platform is registered here by an Administrator with ONE row; that alone makes links valid for every offering whose stack has the platform. Never deleted from a screen.';
CREATE OR REPLACE VIEW mapping.v_offering_tech_stack AS
SELECT DISTINCT s.gtm_offering_id, a.gsim_platform
  FROM mapping.offering_platform_stack s
  JOIN mapping.gsim_platform_alias a ON a.platform_id = s.platform_id;
COMMENT ON VIEW mapping.v_offering_tech_stack IS
  'The (offering, GSIM Platform) pairs a link may sit inside — DERIVED from the stack and the aliases, never maintained by hand (31 pairs in v5.2; the contract''s offering_tech_stack.csv is the expected result).';

-- ---------------------------------------------------------------------------
-- S47  every link sits inside its offering's GTM stack
-- ---------------------------------------------------------------------------
-- A secondary link says why it is there: the companion rule that proposed it,
-- or the reference version that dropped it (REJECTED, never deleted).
ALTER TABLE mapping.scope_item_offering_link_secondary ADD COLUMN IF NOT EXISTS rationale text;
COMMENT ON COLUMN mapping.scope_item_offering_link_secondary.rationale IS
  'Why the link exists or was retired: "companion rule C01", "dropped by MAP-…" — never the decision itself.';

CREATE OR REPLACE FUNCTION mapping.platform_in_stack(p_platform text, p_offering text) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT p_platform IN ('Change Management','Data Migration')      -- GSIM practice labels, not technologies
      OR EXISTS (SELECT 1 FROM mapping.v_offering_tech_stack t WHERE t.gtm_offering_id = p_offering AND t.gsim_platform = p_platform)
$$;
CREATE OR REPLACE FUNCTION mapping.trg_check_secondary_link() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_platform text;
BEGIN
  IF NEW.mapping_status = 'REJECTED' THEN RETURN NEW; END IF;   -- history, not a live link
  SELECT s.platform_name INTO v_platform FROM gsim.scope_item s WHERE s.si_id = NEW.si_id;
  IF NOT mapping.platform_in_stack(v_platform, NEW.gtm_offering_id) THEN
    RAISE EXCEPTION 'Link % -> % rejected: % is not in the offering''s GTM tech stack', NEW.si_id, NEW.gtm_offering_id, v_platform
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS check_secondary_link_stack ON mapping.scope_item_offering_link_secondary;
CREATE TRIGGER check_secondary_link_stack
  BEFORE INSERT OR UPDATE ON mapping.scope_item_offering_link_secondary
  FOR EACH ROW EXECUTE FUNCTION mapping.trg_check_secondary_link();

-- ---------------------------------------------------------------------------
-- S49  the decision validator: four statuses, the stack, an active cluster
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION mapping.trg_check_offering_link() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_platform text; v_group text; v_template text; v_routed text; v_rule text;
BEGIN
  -- A review (status, reviewer, confirmation, ruling bookkeeping) is not a new
  -- decision: it is checked against the rules as they stood when the decision
  -- was made. The checks run on INSERT and when the decision itself changes.
  IF TG_OP = 'UPDATE'
     AND NEW.si_id = OLD.si_id
     AND NEW.link_status = OLD.link_status
     AND NEW.gtm_offering_id IS NOT DISTINCT FROM OLD.gtm_offering_id
     AND NEW.capability_id IS NOT DISTINCT FROM OLD.capability_id
     AND NEW.gap_cluster_id IS NOT DISTINCT FROM OLD.gap_cluster_id
     AND NEW.service_type IS NOT DISTINCT FROM OLD.service_type
     AND NEW.override_reason IS NOT DISTINCT FROM OLD.override_reason THEN
    RETURN NEW;
  END IF;
  IF NEW.link_status = 'GAP' THEN
    -- a missing cluster is the shape CHECK's to refuse, in its own words; the trigger speaks only for a retired one
    IF NEW.gap_cluster_id IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM mapping.offering_gap_cluster g WHERE g.gap_cluster_id = NEW.gap_cluster_id AND g.is_active) THEN
      RAISE EXCEPTION 'Gap cluster % is retired; a new gap decision names an active cluster', NEW.gap_cluster_id
        USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.link_status = 'DELIVERY_SERVICE' THEN
    IF NEW.service_type = 'PRODUCTISED_SERVICE' THEN
      RAISE EXCEPTION 'PRODUCTISED_SERVICE is the GTM-sold exception, not a delivery-service type' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;   -- the shape CHECK has done the rest; a delivery service names no offering, so no routing and no guard
  END IF;
  IF NEW.link_status <> 'PRODUCTISED' THEN
    RETURN NEW;   -- enabling rows name no offering; nothing to guard
  END IF;
  SELECT s.platform_name, s.group_name, s.template_name INTO v_platform, v_group, v_template
    FROM gsim.scope_item s WHERE s.si_id = NEW.si_id;
  IF NOT EXISTS (SELECT 1 FROM mapping.offering_platform_guard g
                  WHERE g.platform_name = v_platform AND g.gtm_offering_id = NEW.gtm_offering_id) THEN
    RAISE EXCEPTION 'Offering % is not allowed for platform %', NEW.gtm_offering_id, v_platform
      USING ERRCODE = 'check_violation';
  END IF;
  IF NOT mapping.platform_in_stack(v_platform, NEW.gtm_offering_id) THEN
    RAISE EXCEPTION 'Link % -> % rejected: % is not in the offering''s GTM tech stack', NEW.si_id, NEW.gtm_offering_id, v_platform
      USING ERRCODE = 'check_violation';
  END IF;
  SELECT r.gtm_offering_id, r.rule_id INTO v_routed, v_rule FROM mapping.route_offering(v_platform, v_group, v_template) r;
  IF v_routed IS DISTINCT FROM NEW.gtm_offering_id
     AND (NEW.override_reason IS NULL OR length(trim(NEW.override_reason)) = 0) THEN
    RAISE EXCEPTION 'Offering % disagrees with routing rule % (%); an override reason is required',
      NEW.gtm_offering_id, v_rule, coalesce(v_routed, 'no offering') USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.rule_id IS NULL AND v_routed IS NOT NULL THEN
    NEW.rule_id := v_rule;
  END IF;
  RETURN NEW;
END $$;

-- ---------------------------------------------------------------------------
-- S50  retiring or changing a rule is guarded like loading one
-- ---------------------------------------------------------------------------
-- Over the REFERENCE decisions (origin REFERENCE, whatever their review state):
-- the active routing rules must reproduce every productised offering, and the
-- active service rules must name every delivery service with its type and no
-- other item. Computed in the database so a screen, the connector and the
-- loader are held to the same bar.
CREATE OR REPLACE FUNCTION mapping.rules_reproduce_reference()
RETURNS TABLE (routing_ok integer, routing_total integer, service_ok integer, service_total integer, service_false_positives integer)
LANGUAGE sql STABLE AS $$
  WITH ref AS (
    SELECT l.si_id, l.link_status, l.gtm_offering_id, l.service_type, s.platform_name, s.group_name, s.template_name
      FROM mapping.scope_item_offering_link l JOIN gsim.scope_item s ON s.si_id = l.si_id
     WHERE l.origin = 'REFERENCE'
  ), routed AS (
    SELECT r.si_id, r.link_status, r.gtm_offering_id, r.service_type, ro.gtm_offering_id AS routed, sv.service_type AS detected
      FROM ref r
      LEFT JOIN LATERAL mapping.route_offering(r.platform_name, r.group_name, r.template_name) ro ON true
      LEFT JOIN LATERAL mapping.detect_service(r.platform_name, r.group_name, r.template_name) sv ON true
  )
  SELECT count(*) FILTER (WHERE link_status = 'PRODUCTISED' AND routed = gtm_offering_id)::integer,
         count(*) FILTER (WHERE link_status = 'PRODUCTISED')::integer,
         count(*) FILTER (WHERE link_status = 'DELIVERY_SERVICE' AND detected = service_type)::integer,
         count(*) FILTER (WHERE link_status = 'DELIVERY_SERVICE')::integer,
         count(*) FILTER (WHERE link_status <> 'DELIVERY_SERVICE' AND detected IS NOT NULL AND detected <> 'PRODUCTISED_SERVICE')::integer
    FROM routed
$$;
CREATE OR REPLACE FUNCTION mapping.trg_guard_rule_change() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r record;
BEGIN
  SELECT * INTO r FROM mapping.rules_reproduce_reference();
  IF r.routing_ok <> r.routing_total OR r.service_ok <> r.service_total OR r.service_false_positives <> 0 THEN
    RAISE EXCEPTION 'Rule change refused: the active rules would reproduce % of % productised offerings and % of % delivery services with % false positive(s); the reference must still be reproduced',
      r.routing_ok, r.routing_total, r.service_ok, r.service_total, r.service_false_positives USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS guard_routing_rule_change ON mapping.offering_routing_rule;
CREATE TRIGGER guard_routing_rule_change
  AFTER UPDATE OF is_active, priority, platform_regex, group_regex, template_regex, gtm_offering_id ON mapping.offering_routing_rule
  FOR EACH ROW EXECUTE FUNCTION mapping.trg_guard_rule_change();
DROP TRIGGER IF EXISTS guard_service_rule_change ON mapping.offering_service_rule;
CREATE TRIGGER guard_service_rule_change
  AFTER UPDATE OF is_active, priority, platform_regex, group_regex, template_regex, exclude_regex, service_type ON mapping.offering_service_rule
  FOR EACH ROW EXECUTE FUNCTION mapping.trg_guard_rule_change();

-- ---------------------------------------------------------------------------
-- S48  companion rules propose secondary links for new items
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mapping.offering_companion_rule (
  rule_id               text PRIMARY KEY CHECK (rule_id ~ '^[CK][0-9]{2,}$'),
  primary_capability    text NOT NULL,                       -- a capability id, or a prefix ending in * (OFF-AGW.*)
  platform_regex        text,
  text_regex            text,
  companion_capability  text NOT NULL REFERENCES offref.gtm_offering_capability(capability_id),
  origin                text NOT NULL CHECK (origin IN ('DERIVED','CURATED')),
  evidence              text NOT NULL,
  is_active             boolean NOT NULL DEFAULT true,
  source_version        text NOT NULL
);
COMMENT ON TABLE mapping.offering_companion_rule IS
  'Proposes a SECONDARY link (a capability of another offering) for a new item from its primary capability, platform and text. A proposal lands PROPOSED for a reviewer and is never approved by code (PLAN.md §32.4).';
CREATE OR REPLACE FUNCTION mapping.propose_companions(p_primary_capability text, p_platform text, p_text text)
RETURNS TABLE (capability_id text, gtm_offering_id text, rule_id text) LANGUAGE sql STABLE AS $$
  SELECT c.companion_capability, cap.gtm_offering_id, c.rule_id
    FROM mapping.offering_companion_rule c
    JOIN offref.gtm_offering_capability cap ON cap.capability_id = c.companion_capability
   WHERE c.is_active
     AND (c.primary_capability = p_primary_capability
          OR (right(c.primary_capability, 1) = '*' AND left(p_primary_capability, length(c.primary_capability) - 1) = left(c.primary_capability, length(c.primary_capability) - 1)))
     AND (c.platform_regex IS NULL OR coalesce(p_platform, '') ~ c.platform_regex)
     AND (c.text_regex IS NULL OR coalesce(p_text, '') ~* c.text_regex)
     AND c.companion_capability <> p_primary_capability
     AND mapping.platform_in_stack(p_platform, cap.gtm_offering_id)
   ORDER BY c.rule_id
$$;

-- ---------------------------------------------------------------------------
-- S51  not estimable is derived, and newly estimable is a signal
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW mapping.v_capability_not_estimable AS
SELECT c.capability_id, c.gtm_offering_id, o.offering_name, c.capability_name, c.capability_type
  FROM offref.gtm_offering_capability c
  JOIN offref.gtm_offering o ON o.gtm_offering_id = c.gtm_offering_id
 WHERE NOT EXISTS (SELECT 1 FROM mapping.scope_item_offering_link l
                    WHERE l.capability_id = c.capability_id AND l.link_status = 'PRODUCTISED' AND l.mapping_status = 'APPROVED')
   AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_offering_link_secondary x
                    WHERE x.capability_id = c.capability_id AND x.link_type = 'DELIVERS' AND x.mapping_status = 'APPROVED');
COMMENT ON VIEW mapping.v_capability_not_estimable IS
  'Productised capabilities no APPROVED Scope Item reaches (23 in v5.2 once the reference is approved) — the Estimator cannot price these from the GSIM. DERIVED from links, never stored: a capability leaves this view the moment one DELIVERS link to it is approved.';
CREATE OR REPLACE VIEW dq.v_capability_newly_estimable AS
WITH first_link AS (
  SELECT capability_id, min(reviewed_at) AS first_approved_at FROM (
    SELECT l.capability_id, l.reviewed_at FROM mapping.scope_item_offering_link l WHERE l.link_status = 'PRODUCTISED' AND l.mapping_status = 'APPROVED'
    UNION ALL
    SELECT x.capability_id, x.reviewed_at FROM mapping.scope_item_offering_link_secondary x WHERE x.link_type = 'DELIVERS' AND x.mapping_status = 'APPROVED'
  ) u WHERE capability_id IS NOT NULL GROUP BY capability_id
)
SELECT c.capability_id, c.gtm_offering_id, c.capability_name, f.first_approved_at
  FROM first_link f JOIN offref.gtm_offering_capability c ON c.capability_id = f.capability_id
 WHERE f.first_approved_at >= now() - interval '30 days';
COMMENT ON VIEW dq.v_capability_newly_estimable IS 'Capabilities whose FIRST approved DELIVERS link is less than 30 days old: the Estimator can now price them. A signal, not an error.';

-- ---------------------------------------------------------------------------
-- S52  membership is every link; the decision view says the whole decision
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW mapping.v_scope_item_offering_membership AS
SELECT l.si_id, l.gtm_offering_id, 'DELIVERS'::text AS link_type, l.capability_id, true AS is_primary, l.confidence
  FROM mapping.scope_item_offering_link l
  JOIN gsim.scope_item s ON s.si_id = l.si_id AND s.lifecycle_status = 'PUBLISHED'
 WHERE l.mapping_status = 'APPROVED' AND l.link_status = 'PRODUCTISED'
UNION ALL
SELECT x.si_id, x.gtm_offering_id, x.link_type, x.capability_id, false, x.confidence
  FROM mapping.scope_item_offering_link_secondary x
  JOIN mapping.scope_item_offering_link l ON l.si_id = x.si_id AND l.mapping_status = 'APPROVED'
  JOIN gsim.scope_item s ON s.si_id = x.si_id AND s.lifecycle_status = 'PUBLISHED'
 WHERE x.mapping_status = 'APPROVED';
COMMENT ON VIEW mapping.v_scope_item_offering_membership IS
  'One Scope Item may serve many offerings: every APPROVED link, DELIVERS (builds) and ENABLES (enables), primary flagged. Membership is every link; the primary is attribution default and sort order only — never a filter.';

CREATE OR REPLACE FUNCTION mapping.filter_by_offering_link(p_gtm_offering_id text, p_include_enabling boolean)
RETURNS TABLE (si_id text) LANGUAGE sql STABLE AS $$
  SELECT DISTINCT m.si_id FROM mapping.v_scope_item_offering_membership m
   WHERE m.gtm_offering_id = p_gtm_offering_id AND (p_include_enabling OR m.link_type = 'DELIVERS');
$$;
COMMENT ON FUNCTION mapping.filter_by_offering_link(text, boolean) IS 'The Offering rail''s filter: every item that BUILDS a capability of the offering (DELIVERS, primary or secondary); with p_include_enabling, the items that enable it too.';

-- columns are added in the middle of the row, so the view is recreated (nothing depends on it)
DROP VIEW IF EXISTS mapping.v_scope_item_offering_decision;
CREATE VIEW mapping.v_scope_item_offering_decision AS
SELECT s.si_id, s.platform_name, s.group_name, s.template_name,
       l.link_status, l.gtm_offering_id, o.offering_name, l.capability_id, c.capability_name, c.capability_type,
       l.gap_cluster_id, g.candidate_offering AS gap_candidate_offering, g.is_active AS gap_cluster_active,
       l.service_type, st.definition AS service_type_definition,
       l.confidence, l.method, l.rule_id, l.override_reason, l.mapping_version, l.rationale,
       l.capability_confirmed, l.mapping_status::text AS mapping_status, l.origin::text AS origin,
       l.decision_status, l.ruling_id, l.sme_check,
       l.proposed_by, l.proposed_at, l.reviewed_by, l.reviewed_at,
       (l.reviewed_by = 'autolink') AS auto_unconfirmed,
       (SELECT array_agg(x.gtm_offering_id ORDER BY x.gtm_offering_id)
          FROM mapping.scope_item_offering_link_secondary x
         WHERE x.si_id = s.si_id AND x.link_type = 'ENABLES' AND x.mapping_status = 'APPROVED') AS enables_offering_ids,
       (SELECT array_agg(x.gtm_offering_id || ':' || x.capability_id ORDER BY x.gtm_offering_id, x.capability_id)
          FROM mapping.scope_item_offering_link_secondary x
         WHERE x.si_id = s.si_id AND x.link_type = 'DELIVERS' AND x.mapping_status = 'APPROVED') AS also_delivers,
       (SELECT array_agg(DISTINCT x.gtm_offering_id ORDER BY x.gtm_offering_id)
          FROM mapping.scope_item_offering_link_secondary x
         WHERE x.si_id = s.si_id AND x.link_type = 'DELIVERS' AND x.mapping_status = 'APPROVED') AS delivers_offering_ids,
       r.gtm_offering_id AS routed_offering_id, r.rule_id AS routed_rule_id,
       sv.service_type AS detected_service_type, sv.rule_id AS detected_service_rule_id
  FROM gsim.scope_item s
  LEFT JOIN mapping.scope_item_offering_link l ON l.si_id = s.si_id
  LEFT JOIN offref.gtm_offering o ON o.gtm_offering_id = l.gtm_offering_id
  LEFT JOIN offref.gtm_offering_capability c ON c.capability_id = l.capability_id
  LEFT JOIN mapping.offering_gap_cluster g ON g.gap_cluster_id = l.gap_cluster_id
  LEFT JOIN offref.gtm_service_type st ON st.service_type = l.service_type
  LEFT JOIN LATERAL mapping.route_offering(s.platform_name, s.group_name, s.template_name) r ON true
  LEFT JOIN LATERAL mapping.detect_service(s.platform_name, s.group_name, s.template_name) sv ON true
 WHERE s.lifecycle_status = 'PUBLISHED';
COMMENT ON VIEW mapping.v_scope_item_offering_decision IS
  'One row per published Scope Item with its offering decision in whatever state: productised (offering, capability), enabling, delivery service (type), gap (cluster, active or retired), the ruling it waits on, what it also delivers and enables, and what the rules would say today.';

-- ---------------------------------------------------------------------------
-- S53  the line's resolution: two methods, the service type, also_serves, the bucket
-- ---------------------------------------------------------------------------
ALTER TABLE estimate.estimate_line_offering_resolution
  ADD COLUMN IF NOT EXISTS service_type text,
  ADD COLUMN IF NOT EXISTS also_serves  text[] NOT NULL DEFAULT '{}',
  ADD COLUMN IF NOT EXISTS bucket       text NOT NULL DEFAULT 'OFFERING';
-- rows written before this migration: the bucket the method implies
UPDATE estimate.estimate_line_offering_resolution
   SET bucket = CASE WHEN gtm_offering_id IS NOT NULL THEN 'OFFERING'
                     WHEN method = 'NOT_PRODUCTISED' THEN 'NOT_PRODUCTISED'
                     WHEN method = 'ENABLING' THEN 'UNALLOCATED'
                     ELSE 'NONE' END
 WHERE bucket = 'OFFERING' AND gtm_offering_id IS NULL;
DO $$
BEGIN
  ALTER TABLE estimate.estimate_line_offering_resolution DROP CONSTRAINT IF EXISTS estimate_line_offering_resolution_method_check;
  ALTER TABLE estimate.estimate_line_offering_resolution ADD CONSTRAINT estimate_line_offering_resolution_method_check
    CHECK (method IN ('OVERRIDE','HEADER_MATCH','HEADER_ENABLING','OFF_HEADER_CAPABILITY','DELIVERY_SERVICE','NOT_PRODUCTISED','ENABLING','NEW_ROW'));
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'line_resolution_bucket_check') THEN
    ALTER TABLE estimate.estimate_line_offering_resolution ADD CONSTRAINT line_resolution_bucket_check
      CHECK (bucket IN ('OFFERING','UNALLOCATED','NOT_PRODUCTISED','NONE'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'line_resolution_bucket_shape') THEN
    ALTER TABLE estimate.estimate_line_offering_resolution ADD CONSTRAINT line_resolution_bucket_shape
      CHECK ((bucket = 'OFFERING') = (gtm_offering_id IS NOT NULL));
  END IF;
END $$;
COMMENT ON COLUMN estimate.estimate_line_offering_resolution.also_serves IS
  'Every OTHER offering the item builds a capability for (frozen with the line). Membership evidence beside the one resolved offering; never adds hours (PLAN.md §32.4).';
COMMENT ON COLUMN estimate.estimate_line_offering_resolution.bucket IS
  'Where the line''s hours sit on Results: OFFERING (gtm_offering_id set), UNALLOCATED (an enabling or delivery-service line on a deal with no lead offering), NOT_PRODUCTISED (a gap), NONE (a custom line not in the library). Not a false foreign key: UNALLOCATED is not an offering.';

-- ---------------------------------------------------------------------------
-- S55  the sync ledger: a later reference proposes, never overwrites
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mapping.offering_link_reference_change (
  change_id       bigserial PRIMARY KEY,
  si_id           text NOT NULL REFERENCES gsim.scope_item(si_id),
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
CREATE INDEX IF NOT EXISTS offering_link_reference_change_pending_idx ON mapping.offering_link_reference_change (si_id) WHERE status = 'PENDING';
COMMENT ON TABLE mapping.offering_link_reference_change IS
  'A later version of the reference mapping differs from a decision a person approved or touched: the proposed row waits here for an Administrator to apply or decline. The decision stands until then. Never deleted; a newer version supersedes an older pending row.';

-- ---------------------------------------------------------------------------
-- S56  data quality
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW dq.v_offering_link_on_inactive_gap AS
SELECT l.si_id, s.platform_name, s.group_name, s.template_name, l.gap_cluster_id, g.candidate_offering
  FROM mapping.scope_item_offering_link l
  JOIN gsim.scope_item s ON s.si_id = l.si_id
  JOIN mapping.offering_gap_cluster g ON g.gap_cluster_id = l.gap_cluster_id
 WHERE l.link_status = 'GAP' AND NOT g.is_active AND l.mapping_status <> 'REJECTED';
COMMENT ON VIEW dq.v_offering_link_on_inactive_gap IS 'A live gap decision on a retired cluster. Expected empty: the loader re-bases these and the trigger refuses new ones.';
CREATE OR REPLACE VIEW dq.v_offering_link_off_stack AS
SELECT m.si_id, s.platform_name, m.gtm_offering_id, m.link_type, m.capability_id
  FROM mapping.v_scope_item_offering_membership m JOIN gsim.scope_item s ON s.si_id = m.si_id
 WHERE NOT mapping.platform_in_stack(s.platform_name, m.gtm_offering_id);
COMMENT ON VIEW dq.v_offering_link_off_stack IS 'An approved link outside its offering''s GTM tech stack. Expected empty: the triggers make it so; shown in case a stack or alias row is ever removed.';

-- ---------------------------------------------------------------------------
-- S54  the overview counts the new queues
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW mapping.v_console_overview AS
SELECT
  (SELECT count(*) FROM gsim.scope_item WHERE lifecycle_status = 'PUBLISHED')                        AS items_published,
  (SELECT count(*) FROM gsim.scope_item WHERE lifecycle_status = 'RETIRED')                          AS items_retired,
  (SELECT count(*) FROM gsim.scope_item_group)                                                       AS groups_total,
  (SELECT count(*) FROM govern.scope_item_candidate WHERE status IN ('SUBMITTED','IN_REVIEW'))       AS candidates_awaiting_review,
  (SELECT count(*) FROM govern.scope_item_candidate WHERE status = 'APPROVED')                       AS candidates_approved,
  (SELECT count(*) FROM govern.scope_item_candidate WHERE status = 'PUBLISHED')                      AS candidates_published,
  (SELECT count(*) FROM mapping.platform_l3_link WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE'))      AS platform_links_pending,
  (SELECT count(*) FROM mapping.group_l4_link WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE'))         AS group_links_pending,
  (SELECT count(*) FROM mapping.scope_item_feature_link WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE')) AS item_links_pending,
  (SELECT count(*) FROM mapping.scope_item_classification WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE')) AS classifications_pending,
  (SELECT count(*) FROM mapping.scope_item_offering_exception WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE')) AS offering_exceptions_pending,
  (SELECT count(*) FROM mapping.group_review r JOIN capref.capability_release c ON c.release_id = r.release_id AND c.is_current) AS groups_confirmed,
  (SELECT count(*) FROM auth.app_user WHERE is_active)                                               AS users_active,
  (SELECT count(*) FROM auth.app_user WHERE NOT is_active)                                           AS users_inactive,
  (SELECT count(*) FROM estimate.estimate WHERE status <> 'ARCHIVED')                                AS estimates_active,
  (SELECT count(*) FROM estimate.estimate WHERE status = 'ARCHIVED')                                 AS estimates_archived,
  (SELECT count(*) FROM insight.pattern_change WHERE status = 'OPEN')                                AS pattern_changes_open,
  (SELECT count(*) FROM govern.scope_item_import WHERE status IN ('STAGED','MAPPED'))                AS imports_staged,
  (SELECT count(*) FROM auth.db_access_request WHERE status = 'OPEN')                                AS db_access_requests_open,
  (SELECT count(*) FROM dq.v_items_without_capability)                                               AS items_without_capability,
  (SELECT count(*) FROM dq.v_items_without_offering)                                                 AS items_without_offering,
  (SELECT count(*) FROM dq.v_blank_estimating_factor)                                                AS blank_estimating_factors,
  (SELECT release_id FROM capref.capability_release WHERE is_current)                                AS current_release_id,
  (SELECT release_label FROM capref.capability_release WHERE is_current)                             AS current_release_label,
  (SELECT max(finished_at) FROM capref.capability_sync_run WHERE status = 'APPLIED')                 AS last_sync_applied_at,
  (SELECT max(computed_at) FROM insight.scope_item_usage_stats)                                      AS last_insight_computed_at,
  -- the direct offering link (0016)
  (SELECT count(*) FROM mapping.scope_item_offering_link WHERE mapping_status IN ('PROPOSED','IN_REVIEW'))  AS offering_links_pending,
  (SELECT count(*) FROM mapping.scope_item_offering_link WHERE mapping_status = 'APPROVED' AND reviewed_by = 'autolink') AS offering_links_unconfirmed,
  (SELECT count(*) FROM mapping.scope_item_offering_link WHERE mapping_status = 'APPROVED' AND NOT capability_confirmed) AS offering_capabilities_to_confirm,
  (SELECT count(*) FROM mapping.scope_item_offering_link WHERE mapping_status = 'APPROVED')                 AS offering_links_approved,
  (SELECT count(*) FROM dq.v_items_without_offering_link)                                                   AS items_without_offering_link,
  -- the custom-scope scout (0017)
  (SELECT count(*) FROM govern.scope_item_candidate WHERE scout_cluster_id IS NOT NULL AND status IN ('SUBMITTED','IN_REVIEW')) AS scouted_candidates_awaiting_review,
  (SELECT count(*) FROM govern.scout_cluster WHERE status = 'WATCHING')                                    AS scout_clusters_watching,
  (SELECT count(*) FROM govern.scout_cluster WHERE status = 'MATCHES_EXISTING')                            AS scout_clusters_matching_existing,
  -- the offering mapping v5.2 (0019)
  (SELECT count(DISTINCT ruling_id) FROM mapping.scope_item_offering_link WHERE decision_status = 'PENDING_RULING')          AS offering_rulings_pending,
  (SELECT count(*) FROM mapping.scope_item_offering_link WHERE decision_status = 'PENDING_RULING')                          AS offering_rows_pending_ruling,
  (SELECT count(*) FROM mapping.scope_item_offering_link WHERE link_status = 'DELIVERY_SERVICE')                            AS offering_links_delivery_service,
  (SELECT count(*) FROM mapping.scope_item_offering_link WHERE mapping_status = 'APPROVED' AND reviewed_by = 'autolink')     AS offering_links_auto_unconfirmed,
  (SELECT count(*) FROM mapping.scope_item_offering_link_secondary WHERE mapping_status = 'PROPOSED' AND origin = 'AUTOLINK') AS offering_companion_proposals_pending,
  (SELECT count(*) FROM mapping.offering_link_reference_change WHERE status = 'PENDING')                                      AS offering_reference_changes_pending,
  (SELECT count(*) FROM mapping.v_capability_not_estimable)                                                                 AS offering_capabilities_not_estimable;
COMMENT ON VIEW mapping.v_console_overview IS 'One row of counts for the Admin Console overview; the application displays it and computes nothing.';

-- ---------------------------------------------------------------------------
-- grants (conditional on the roles existing; migrations run before roles.sql on a fresh database)
-- ---------------------------------------------------------------------------
DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT ON offref.gtm_service_type, offref.gtm_platform, mapping.offering_platform_stack, mapping.offering_companion_rule TO estimator_app;
    GRANT SELECT, UPDATE ON mapping.offering_service_rule TO estimator_app;          -- retire or re-prioritise, never add or delete
    GRANT SELECT, INSERT ON mapping.gsim_platform_alias TO estimator_app;            -- register a platform: one row, never deleted from a screen
    GRANT SELECT, INSERT, UPDATE ON mapping.offering_link_reference_change TO estimator_app;
    GRANT USAGE, SELECT ON SEQUENCE mapping.offering_link_reference_change_change_id_seq TO estimator_app;
    GRANT SELECT ON mapping.v_offering_tech_stack, mapping.v_capability_not_estimable, mapping.v_scope_item_offering_membership,
                    mapping.v_scope_item_offering_decision, mapping.v_console_overview,
                    dq.v_capability_newly_estimable, dq.v_offering_link_on_inactive_gap, dq.v_offering_link_off_stack TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON offref.gtm_service_type, offref.gtm_platform, mapping.offering_platform_stack, mapping.offering_companion_rule,
                    mapping.offering_service_rule, mapping.gsim_platform_alias, mapping.offering_link_reference_change,
                    mapping.v_offering_tech_stack, mapping.v_capability_not_estimable, mapping.v_scope_item_offering_membership,
                    mapping.v_scope_item_offering_decision, mapping.v_console_overview,
                    dq.v_capability_newly_estimable, dq.v_offering_link_on_inactive_gap, dq.v_offering_link_off_stack TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON offref.gtm_service_type, offref.gtm_platform, mapping.offering_platform_stack, mapping.offering_companion_rule,
                    mapping.offering_service_rule, mapping.gsim_platform_alias, mapping.offering_link_reference_change,
                    mapping.v_offering_tech_stack, mapping.v_capability_not_estimable, mapping.v_scope_item_offering_membership,
                    mapping.v_scope_item_offering_decision TO estimator_sync;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT SELECT ON offref.gtm_service_type, offref.gtm_platform, mapping.offering_platform_stack, mapping.offering_companion_rule TO estimator_superuser;
    GRANT SELECT, UPDATE ON mapping.offering_service_rule TO estimator_superuser;
    GRANT SELECT, INSERT, UPDATE ON mapping.gsim_platform_alias, mapping.offering_link_reference_change TO estimator_superuser;
    GRANT USAGE, SELECT ON SEQUENCE mapping.offering_link_reference_change_change_id_seq TO estimator_superuser;
    GRANT SELECT ON mapping.v_offering_tech_stack, mapping.v_capability_not_estimable, mapping.v_scope_item_offering_membership,
                    mapping.v_scope_item_offering_decision, mapping.v_console_overview,
                    dq.v_capability_newly_estimable, dq.v_offering_link_on_inactive_gap, dq.v_offering_link_off_stack TO estimator_superuser;
  END IF;
END $grants$;
