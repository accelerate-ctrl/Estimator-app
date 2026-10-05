-- 0016 — the direct GSIM -> Productised Offering link (PLAN.md §31.2, S26–S34).
--
-- WHY. The catalogue derives an item's offerings through its sub-capabilities
-- and Tab 12's Offering-to-L2 matrix. Measured against the reviewed mapping
-- contract on a fresh database (PLAN.md §31.1.2), that derivation agrees with
-- the contract's offering on 19–26 % of productised items, lands 388–440
-- item x offering pairs on five catalogue offerings Zennify does not sell as
-- productised offerings, and pairs 72–76 Data Cloud items with CRM offerings.
-- The matrix is many-to-many at the level items bind to (P4C1.4.2 belongs to
-- seven offerings), so no narrowing fixes it: the offering is a commercial
-- decision the catalogue was never asked to make.
--
-- WHAT. One reviewed decision per Scope Item — status, offering, capability or
-- gap cluster, confidence, the routing rule that decided the offering and the
-- reason — in mapping.scope_item_offering_link, with the eight GTM offerings
-- and their seventy capabilities as reference tables of their own. The
-- offering is decided by rules in the database (mapping.route_offering), never
-- by a model; a trigger refuses a platform-forbidden offering or a rule
-- disagreement without a stated override reason. A new view and filter
-- function carry the decision to the rails, the cards, the trace and the
-- estimate attribution.
--
-- WHAT IS NOT TOUCHED. offref.productised_offering (13 rows), the Tab 12
-- matrix, mapping.v_scope_item_offering and mapping.filter_by_offering stay
-- exactly as they are: handoff/database/validation.sql asserts their counts
-- and db/check_validation.py pins the section C metrics they produce. They
-- become the catalogue's EVIDENCE, read by the review screen beside the
-- decision, and by nothing else in the application. The eight GTM offerings
-- live in their own table because the 13-row catalogue table is pinned.
--
-- Every mapping row arrives PROPOSED (the loader, seed/load_offering_map.py):
-- the workbook says an SME has not reviewed it, and nothing reaches a rail
-- until a person approves (CLAUDE.md). No DDL in handoff/database/schema.sql is
-- edited; migration 0001 is byte-identical to it.

-- ---------------------------------------------------------------------------
-- S26  the eight productised offerings, as the GTM Positioning document names them
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS offref.gtm_offering (
  gtm_offering_id        text PRIMARY KEY CHECK (gtm_offering_id ~ '^OFF-[A-Z]+$'),   -- [SOURCE] offerings.csv offering_id
  offering_name          text NOT NULL UNIQUE,                                        -- [SOURCE] offerings.csv offering_name (GTM Positioning title)
  short_code             text NOT NULL UNIQUE CHECK (short_code ~ '^[A-Z]+$'),        -- [SOURCE] offerings.csv short_code
  catalogue_offering_id  text,                                                        -- [TECH] the Pillar-1 canonical Tab 10 code this offering corresponds to (decision D-01); no FK: that table is keyed per release
  tech_stack             text,                                                        -- [SOURCE] offering_platforms.csv, the platform names joined with '; '
  source_doc             text NOT NULL,                                               -- [TECH] evidence
  source_version         text NOT NULL                                                -- [TECH] mapping_version of the set that supplied the row
);
COMMENT ON TABLE offref.gtm_offering IS
  'The Productised Offerings Zennify sells, by their GTM Positioning names. Independent of the catalogue''s 13-row Tab 10 projection (offref.productised_offering), which stays as delivered; catalogue_offering_id is the crosswalk to it.';

-- ---------------------------------------------------------------------------
-- S27  the capabilities each offering delivers
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS offref.gtm_offering_capability (
  capability_id     text PRIMARY KEY CHECK (capability_id ~ '^OFF-[A-Z]+\.(C|D)[0-9]{2}$'),  -- [SOURCE] capabilities.csv capability_id
  gtm_offering_id   text NOT NULL REFERENCES offref.gtm_offering(gtm_offering_id),
  capability_name   text NOT NULL,                                                           -- [SOURCE]
  capability_type   text NOT NULL CHECK (capability_type IN ('L2_CAPABILITY','DATA_PRODUCT')), -- [SOURCE]
  description       text NOT NULL,                                                           -- [SOURCE]
  -- the identifier carries its offering: OFF-DMOD.D01 belongs to OFF-DMOD and nothing else
  CONSTRAINT gtm_capability_belongs_to_its_offering CHECK (capability_id LIKE gtm_offering_id || '.%'),
  -- what lets a link row say "this capability, of this offering" declaratively
  CONSTRAINT gtm_offering_capability_pair UNIQUE (gtm_offering_id, capability_id)
);
COMMENT ON TABLE offref.gtm_offering_capability IS
  'The L2 capabilities and Data Products each GTM offering delivers (70). A productised Scope Item builds exactly one of them.';

-- ---------------------------------------------------------------------------
-- S28  where estimable work sits outside every offering
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mapping.offering_gap_cluster (
  gap_cluster_id      text PRIMARY KEY CHECK (gap_cluster_id ~ '^GC-[A-Z]+$'),   -- [SOURCE] gap_clusters.csv
  candidate_offering  text NOT NULL,                                             -- [SOURCE] the offering this work points to, were one to exist
  finding             text NOT NULL                                              -- [SOURCE]
);
COMMENT ON TABLE mapping.offering_gap_cluster IS
  'Clusters of Scope Items Zennify estimates and builds that no productised offering includes. A named gap, not a blank; the owner''s view of where the next offering is.';

-- ---------------------------------------------------------------------------
-- S29  the routing rules, and the function that is the one implementation of them
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mapping.offering_routing_rule (
  rule_id          text PRIMARY KEY CHECK (rule_id ~ '^R[0-9]{2,}$'),             -- [SOURCE] routing_rules.csv
  priority         integer NOT NULL UNIQUE CHECK (priority > 0),                  -- [SOURCE] lower first
  platform_regex   text NOT NULL,                                                 -- [SOURCE] PostgreSQL ARE (the loader writes \y for the contract's \b); matched case-sensitively
  group_regex      text,                                                          -- [SOURCE] optional; matched case-insensitively
  template_regex   text,                                                          -- [SOURCE] optional; matched case-insensitively
  gtm_offering_id  text NOT NULL REFERENCES offref.gtm_offering(gtm_offering_id),
  rationale        text NOT NULL,                                                 -- [SOURCE]
  is_active        boolean NOT NULL DEFAULT true,                                 -- [TECH] a retired rule is kept, not deleted: rows cite it
  source_version   text NOT NULL                                                  -- [TECH]
);
COMMENT ON TABLE mapping.offering_routing_rule IS
  'Deterministic offering routing: the first active rule by priority whose patterns match a Scope Item''s Platform, Group and Template decides the offering. Changing a rule is a data change with an audit row; PLAN.md §31.2.7 AC-B04 must still hold.';

-- First match by priority. Absent group/template patterns match anything. The
-- platform pattern is case-sensitive (a Platform is a picker value); group and
-- template are case-insensitive, as the contract's router had them. Returns a
-- single row (NULL, 'NO_RULE') when nothing matches, so callers can read the
-- outcome without a NOT FOUND branch.
CREATE OR REPLACE FUNCTION mapping.route_offering(p_platform text, p_group text, p_template text)
RETURNS TABLE (gtm_offering_id text, rule_id text) LANGUAGE sql STABLE AS $$
  SELECT r.gtm_offering_id, r.rule_id
    FROM (
      SELECT x.gtm_offering_id, x.rule_id, x.priority
        FROM mapping.offering_routing_rule x
       WHERE x.is_active
         AND coalesce(p_platform, '') ~ x.platform_regex
         AND (x.group_regex IS NULL OR coalesce(p_group, '') ~* x.group_regex)
         AND (x.template_regex IS NULL OR coalesce(p_template, '') ~* x.template_regex)
       ORDER BY x.priority
       LIMIT 1
    ) r
  UNION ALL
  SELECT NULL::text, 'NO_RULE'
   WHERE NOT EXISTS (
      SELECT 1 FROM mapping.offering_routing_rule x
       WHERE x.is_active
         AND coalesce(p_platform, '') ~ x.platform_regex
         AND (x.group_regex IS NULL OR coalesce(p_group, '') ~* x.group_regex)
         AND (x.template_regex IS NULL OR coalesce(p_template, '') ~* x.template_regex));
$$;
COMMENT ON FUNCTION mapping.route_offering(text, text, text) IS
  'The offering a Scope Item routes to and the rule that decided it, or (NULL, ''NO_RULE''). The single implementation the validator trigger, the autolinker and the review screen call.';

-- ---------------------------------------------------------------------------
-- S31  the platform guard: which offerings a productised item on a platform may carry
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mapping.offering_platform_guard (
  platform_name    text NOT NULL REFERENCES gsim.platform(platform_name),
  gtm_offering_id  text NOT NULL REFERENCES offref.gtm_offering(gtm_offering_id),
  source_version   text NOT NULL,
  PRIMARY KEY (platform_name, gtm_offering_id)
);
COMMENT ON TABLE mapping.offering_platform_guard IS
  'A productised Scope Item on this Platform may be linked only to these offerings. Data Migration has no row: nothing on it is productised. "No Data Cloud item may route to FSCP, CCM, DAO or DLP" is this table.';

-- ---------------------------------------------------------------------------
-- S30  the decision: one row per Scope Item
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mapping.scope_item_offering_link (
  si_id             text PRIMARY KEY REFERENCES gsim.scope_item(si_id),
  link_status       text NOT NULL CHECK (link_status IN ('PRODUCTISED','ENABLING','GAP')),
  gtm_offering_id   text REFERENCES offref.gtm_offering(gtm_offering_id),
  capability_id     text,
  gap_cluster_id    text REFERENCES mapping.offering_gap_cluster(gap_cluster_id),
  confidence        text NOT NULL CHECK (confidence IN ('H','M','L')),
  method            text NOT NULL CHECK (method IN ('REFERENCE','AUTO_LINK','AUTO_OFFERING_CONFIRM_CAPABILITY','SME')),
  rule_id           text REFERENCES mapping.offering_routing_rule(rule_id),   -- the rule that decided the offering; filled by the trigger when absent
  override_reason   text,                                                      -- required when the offering disagrees with the rule
  mapping_version   text NOT NULL,                                             -- the reference set or linker version that wrote the row
  rationale         text,                                                      -- the workbook's Reason, the linker's precedent, or the SME's words
  capability_confirmed boolean NOT NULL DEFAULT true,                          -- false while AUTO_OFFERING_CONFIRM_CAPABILITY waits for a person
  mapping_status    mapping.mapping_status NOT NULL DEFAULT 'PROPOSED',
  origin            mapping.mapping_origin NOT NULL,
  proposed_by       text NOT NULL, proposed_at timestamptz NOT NULL DEFAULT now(),
  reviewed_by       text, reviewed_at timestamptz,
  -- the capability is one of the offering's own (contract AC-05), declaratively
  CONSTRAINT offering_link_capability_of_offering
    FOREIGN KEY (gtm_offering_id, capability_id) REFERENCES offref.gtm_offering_capability (gtm_offering_id, capability_id),
  -- the three statuses carry exactly what they mean (contract AC-03/AC-04)
  CONSTRAINT offering_link_status_fields CHECK (
       (link_status = 'PRODUCTISED' AND gtm_offering_id IS NOT NULL AND capability_id IS NOT NULL AND gap_cluster_id IS NULL)
    OR (link_status = 'GAP'         AND gap_cluster_id IS NOT NULL AND gtm_offering_id IS NULL AND capability_id IS NULL)
    OR (link_status = 'ENABLING'    AND gtm_offering_id IS NULL AND capability_id IS NULL AND gap_cluster_id IS NULL)),
  CONSTRAINT offering_link_override_reason_stated CHECK (override_reason IS NULL OR length(trim(override_reason)) > 0)
);
COMMENT ON TABLE mapping.scope_item_offering_link IS
  'The direct GSIM -> Productised Offering decision, one row per Scope Item: is this work a capability we sell (link_status), of which offering, which capability, else which gap; why (rule, confidence, method, rationale); who stands behind it (origin, review columns). Only APPROVED rows reach the Offering rail and estimate attribution.';
CREATE INDEX IF NOT EXISTS scope_item_offering_link_offering_idx ON mapping.scope_item_offering_link (gtm_offering_id, mapping_status);
CREATE INDEX IF NOT EXISTS scope_item_offering_link_status_idx ON mapping.scope_item_offering_link (mapping_status, link_status);

-- Secondary links: context the decision does not need but an estimate does.
-- DELIVERS = the item also builds a capability of another offering (or a
-- second capability of its own); ENABLES = set-up work the named offerings
-- need. A surrogate key, because an ENABLES row has no capability and a
-- DELIVERS row may name two capabilities of one offering (SI-AGF-015 / CCM).
CREATE TABLE IF NOT EXISTS mapping.scope_item_offering_link_secondary (
  secondary_id      bigserial PRIMARY KEY,
  si_id             text NOT NULL REFERENCES mapping.scope_item_offering_link(si_id) ON DELETE CASCADE,
  gtm_offering_id   text NOT NULL REFERENCES offref.gtm_offering(gtm_offering_id),
  capability_id     text,
  link_type         text NOT NULL CHECK (link_type IN ('DELIVERS','ENABLES')),
  confidence        text NOT NULL CHECK (confidence IN ('H','M','L')),
  mapping_version   text NOT NULL,
  mapping_status    mapping.mapping_status NOT NULL DEFAULT 'PROPOSED',
  origin            mapping.mapping_origin NOT NULL,
  proposed_by       text NOT NULL, proposed_at timestamptz NOT NULL DEFAULT now(),
  reviewed_by       text, reviewed_at timestamptz,
  CONSTRAINT offering_link_secondary_capability_of_offering
    FOREIGN KEY (gtm_offering_id, capability_id) REFERENCES offref.gtm_offering_capability (gtm_offering_id, capability_id),
  CONSTRAINT offering_link_secondary_shape CHECK (
       (link_type = 'DELIVERS' AND capability_id IS NOT NULL)
    OR (link_type = 'ENABLES'  AND capability_id IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS scope_item_offering_link_secondary_key
  ON mapping.scope_item_offering_link_secondary (si_id, gtm_offering_id, link_type, coalesce(capability_id, ''));
COMMENT ON TABLE mapping.scope_item_offering_link_secondary IS
  'What else an item does for an offering: DELIVERS a capability of another offering, or ENABLES the named offerings as set-up work. Never the item''s primary offering decision.';

-- ---------------------------------------------------------------------------
-- S31  the validator, as a database rule
-- ---------------------------------------------------------------------------
-- Contract AC-23/AC-24: a productised row must carry an offering its Platform
-- allows, and must agree with the routing rule unless an override reason is
-- stated. The rule's words are raised, so errors.py can surface them as they
-- are. The trigger also records the deciding rule when the caller left it
-- blank, so every productised row says which rule stands behind its offering
-- (NULL only when no rule matched and the offering was overridden with a reason).
-- A status-only UPDATE (approve, reject, confirm) is not re-validated: the
-- decision was checked when it was written, and a rule changed afterwards
-- must not make a pending row undecidable.
CREATE OR REPLACE FUNCTION mapping.trg_check_offering_link() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_platform text; v_group text; v_template text; v_routed text; v_rule text;
BEGIN
  IF NEW.link_status <> 'PRODUCTISED' THEN
    RETURN NEW;   -- enabling and gap rows name no offering; nothing to guard
  END IF;
  -- A review (status, reviewer, confirmation) is not a new decision: it is
  -- checked against the rules as they stood when the decision was made, so a
  -- rule retired or re-prioritised later cannot stop a row from being
  -- approved or rejected. The checks run when the decision itself changes.
  IF TG_OP = 'UPDATE'
     AND NEW.si_id = OLD.si_id
     AND NEW.link_status = OLD.link_status
     AND NEW.gtm_offering_id IS NOT DISTINCT FROM OLD.gtm_offering_id
     AND NEW.capability_id IS NOT DISTINCT FROM OLD.capability_id
     AND NEW.override_reason IS NOT DISTINCT FROM OLD.override_reason THEN
    RETURN NEW;
  END IF;
  SELECT s.platform_name, s.group_name, s.template_name INTO v_platform, v_group, v_template
    FROM gsim.scope_item s WHERE s.si_id = NEW.si_id;
  IF NOT EXISTS (SELECT 1 FROM mapping.offering_platform_guard g
                  WHERE g.platform_name = v_platform AND g.gtm_offering_id = NEW.gtm_offering_id) THEN
    RAISE EXCEPTION 'Offering % is not allowed for platform %', NEW.gtm_offering_id, v_platform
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
DROP TRIGGER IF EXISTS check_offering_link ON mapping.scope_item_offering_link;
CREATE TRIGGER check_offering_link
  BEFORE INSERT OR UPDATE ON mapping.scope_item_offering_link
  FOR EACH ROW EXECUTE FUNCTION mapping.trg_check_offering_link();

-- ---------------------------------------------------------------------------
-- S33  what the application reads
-- ---------------------------------------------------------------------------
-- One row per (published item, offering) from APPROVED rows: the primary
-- decision (is_primary = true) and APPROVED secondary DELIVERS rows
-- (is_primary = false). ENABLING and GAP items contribute no offering row —
-- they carry their status instead (v_scope_item_offering_decision below).
-- capability_ids is an array because an item may deliver two capabilities of
-- one offering; the primary capability is first.
CREATE OR REPLACE VIEW mapping.v_scope_item_offering_link AS
WITH primary_rows AS (
  SELECT l.si_id, l.gtm_offering_id, l.capability_id, l.confidence, l.method, l.rule_id, l.origin,
         l.reviewed_by, l.capability_confirmed, true AS is_primary
    FROM mapping.scope_item_offering_link l
    JOIN gsim.scope_item s ON s.si_id = l.si_id AND s.lifecycle_status = 'PUBLISHED'
   WHERE l.mapping_status = 'APPROVED' AND l.link_status = 'PRODUCTISED'
),
secondary_rows AS (
  SELECT x.si_id, x.gtm_offering_id, x.capability_id, x.confidence, l.method, NULL::text AS rule_id, x.origin,
         x.reviewed_by, true AS capability_confirmed, false AS is_primary
    FROM mapping.scope_item_offering_link_secondary x
    JOIN mapping.scope_item_offering_link l ON l.si_id = x.si_id
    JOIN gsim.scope_item s ON s.si_id = x.si_id AND s.lifecycle_status = 'PUBLISHED'
   WHERE x.link_type = 'DELIVERS' AND x.mapping_status = 'APPROVED'
     AND l.mapping_status = 'APPROVED' AND l.link_status = 'PRODUCTISED'
),
all_rows AS (SELECT * FROM primary_rows UNION ALL SELECT * FROM secondary_rows)
SELECT a.si_id, a.gtm_offering_id, o.offering_name, o.short_code,
       bool_or(a.is_primary) AS is_primary,
       array_agg(a.capability_id ORDER BY a.is_primary DESC, a.capability_id) AS capability_ids,
       (array_agg(a.capability_id ORDER BY a.is_primary DESC, a.capability_id))[1] AS capability_id,
       (array_agg(c.capability_name ORDER BY a.is_primary DESC, a.capability_id))[1] AS capability_name,
       min(a.confidence) FILTER (WHERE a.is_primary) AS confidence,
       min(a.method) FILTER (WHERE a.is_primary) AS method,
       min(a.rule_id) FILTER (WHERE a.is_primary) AS rule_id,
       bool_and(a.capability_confirmed) AS capability_confirmed,
       bool_or(a.reviewed_by = 'autolink') AS auto_unconfirmed,
       'DIRECT_LINK'::text AS mapping_basis
  FROM all_rows a
  JOIN offref.gtm_offering o ON o.gtm_offering_id = a.gtm_offering_id
  JOIN offref.gtm_offering_capability c ON c.capability_id = a.capability_id
 GROUP BY a.si_id, a.gtm_offering_id, o.offering_name, o.short_code;
COMMENT ON VIEW mapping.v_scope_item_offering_link IS
  'Effective offering membership: one row per published item x offering from APPROVED direct-link rows. The primary decision carries is_primary; secondary DELIVERS rows do not. What the Offering rail, the cards, the trace and estimate attribution read.';

-- Every published item's decision in one row, whatever its state — the label
-- the screens print: productised (with offering and capability), enabling
-- (with the offerings it enables), gap (with its cluster), awaiting review
-- (PROPOSED), or no row yet.
CREATE OR REPLACE VIEW mapping.v_scope_item_offering_decision AS
SELECT s.si_id, s.platform_name, s.group_name, s.template_name,
       l.link_status, l.gtm_offering_id, o.offering_name, l.capability_id, c.capability_name, c.capability_type,
       l.gap_cluster_id, g.candidate_offering AS gap_candidate_offering,
       l.confidence, l.method, l.rule_id, l.override_reason, l.mapping_version, l.rationale,
       l.capability_confirmed, l.mapping_status::text AS mapping_status, l.origin::text AS origin,
       l.proposed_by, l.proposed_at, l.reviewed_by, l.reviewed_at,
       (l.reviewed_by = 'autolink') AS auto_unconfirmed,
       (SELECT array_agg(x.gtm_offering_id ORDER BY x.gtm_offering_id)
          FROM mapping.scope_item_offering_link_secondary x
         WHERE x.si_id = s.si_id AND x.link_type = 'ENABLES' AND x.mapping_status = 'APPROVED') AS enables_offering_ids,
       (SELECT array_agg(x.gtm_offering_id || ':' || x.capability_id ORDER BY x.gtm_offering_id, x.capability_id)
          FROM mapping.scope_item_offering_link_secondary x
         WHERE x.si_id = s.si_id AND x.link_type = 'DELIVERS' AND x.mapping_status = 'APPROVED') AS also_delivers,
       r.gtm_offering_id AS routed_offering_id, r.rule_id AS routed_rule_id
  FROM gsim.scope_item s
  LEFT JOIN mapping.scope_item_offering_link l ON l.si_id = s.si_id
  LEFT JOIN offref.gtm_offering o ON o.gtm_offering_id = l.gtm_offering_id
  LEFT JOIN offref.gtm_offering_capability c ON c.capability_id = l.capability_id
  LEFT JOIN mapping.offering_gap_cluster g ON g.gap_cluster_id = l.gap_cluster_id
  LEFT JOIN LATERAL mapping.route_offering(s.platform_name, s.group_name, s.template_name) r ON true
 WHERE s.lifecycle_status = 'PUBLISHED';
COMMENT ON VIEW mapping.v_scope_item_offering_decision IS
  'One row per published Scope Item with its offering decision in whatever state it is in, the offerings it enables or also delivers, and what the routing rule would say today. The label the screens print comes from here.';

-- The rail's filter, in the shape of the three existing filters: DISTINCT si_id over the published set.
CREATE OR REPLACE FUNCTION mapping.filter_by_offering_link(p_gtm_offering_id text)
RETURNS TABLE (si_id text) LANGUAGE sql STABLE AS $$
  SELECT DISTINCT v.si_id FROM mapping.v_scope_item_offering_link v WHERE v.gtm_offering_id = p_gtm_offering_id;
$$;

-- Data quality: a published item with no decision at all (a new item until the
-- linker runs, or one the linker could not place), and an approved decision the
-- catalogue's own derivation does not reach — evidence for an SME, not an error.
CREATE OR REPLACE VIEW dq.v_items_without_offering_link AS
SELECT s.si_id, s.platform_name, s.group_name, s.template_name
  FROM gsim.scope_item s
 WHERE s.lifecycle_status = 'PUBLISHED'
   AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_offering_link l WHERE l.si_id = s.si_id);
COMMENT ON VIEW dq.v_items_without_offering_link IS
  'Published Scope Items with no offering decision in any state. Expected to be empty: publication runs the linker, and a REVIEW outcome still writes a PROPOSED row.';

CREATE OR REPLACE VIEW dq.v_offering_link_contradicts_catalogue AS
SELECT l.si_id, s.platform_name, s.group_name, s.template_name, l.gtm_offering_id, o.catalogue_offering_id,
       (SELECT array_agg(DISTINCT d.offering_id ORDER BY d.offering_id)
          FROM mapping.v_scope_item_offering d
          JOIN capref.capability_release r ON r.release_id = d.release_id AND r.is_current
         WHERE d.si_id = l.si_id) AS catalogue_reaches
  FROM mapping.scope_item_offering_link l
  JOIN gsim.scope_item s ON s.si_id = l.si_id AND s.lifecycle_status = 'PUBLISHED'
  JOIN offref.gtm_offering o ON o.gtm_offering_id = l.gtm_offering_id
 WHERE l.mapping_status = 'APPROVED' AND l.link_status = 'PRODUCTISED'
   AND o.catalogue_offering_id IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_offering d
                     JOIN capref.capability_release r ON r.release_id = d.release_id AND r.is_current
                    WHERE d.si_id = l.si_id AND d.offering_id = o.catalogue_offering_id);
COMMENT ON VIEW dq.v_offering_link_contradicts_catalogue IS
  'Approved productised decisions whose offering the catalogue''s sub-capability derivation does not reach for the item. The decision stands; this is the evidence an SME may want to look at.';

-- ---------------------------------------------------------------------------
-- S34  the estimate side: the deal's offerings, and one resolution per line
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS estimate.estimate_offering (
  estimate_id      uuid NOT NULL REFERENCES estimate.estimate(estimate_id) ON DELETE CASCADE,
  gtm_offering_id  text NOT NULL REFERENCES offref.gtm_offering(gtm_offering_id),
  is_lead          boolean NOT NULL DEFAULT false,
  added_by         text NOT NULL, added_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (estimate_id, gtm_offering_id)
);
-- at most one lead per estimate
CREATE UNIQUE INDEX IF NOT EXISTS estimate_offering_one_lead ON estimate.estimate_offering (estimate_id) WHERE is_lead;
COMMENT ON TABLE estimate.estimate_offering IS
  'The Productised Offerings a deal is sold as, one marked lead. Optional in version 1 (PLAN.md §31.6 D-B5): with none set, every productised line resolves to its own primary offering.';

CREATE TABLE IF NOT EXISTS estimate.estimate_line_offering_resolution (
  line_id          uuid PRIMARY KEY REFERENCES estimate.estimate_line(line_id) ON DELETE CASCADE,
  method           text NOT NULL CHECK (method IN ('OVERRIDE','HEADER_MATCH','OFF_HEADER_CAPABILITY','NOT_PRODUCTISED','ENABLING','NEW_ROW')),
  gtm_offering_id  text REFERENCES offref.gtm_offering(gtm_offering_id),
  offering_name    text,                                                        -- frozen display name, like the attribution tables
  capability_id    text,
  capability_name  text,
  gap_cluster_id   text,
  override_reason  text,
  resolved_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT line_resolution_override_needs_reason CHECK (method <> 'OVERRIDE' OR (override_reason IS NOT NULL AND length(trim(override_reason)) > 0)),
  CONSTRAINT line_resolution_capability_of_offering
    FOREIGN KEY (gtm_offering_id, capability_id) REFERENCES offref.gtm_offering_capability (gtm_offering_id, capability_id)
);
COMMENT ON TABLE estimate.estimate_line_offering_resolution IS
  'Exactly one offering decision per estimate line, frozen when the line is added like its attribution and recomputed only while its revision is editable. Precedence: OVERRIDE > HEADER_MATCH > OFF_HEADER_CAPABILITY > NOT_PRODUCTISED > ENABLING > NEW_ROW.';

-- ---------------------------------------------------------------------------
-- the console overview learns the two new queues (view replacement, the 0011 shape)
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
  (SELECT count(*) FROM dq.v_items_without_offering_link)                                                   AS items_without_offering_link;
COMMENT ON VIEW mapping.v_console_overview IS 'One row of counts for the Admin Console overview; the application displays it and computes nothing.';

-- ---------------------------------------------------------------------------
-- grants (conditional on the roles existing; migrations run before roles.sql on a fresh database)
-- ---------------------------------------------------------------------------
DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT ON offref.gtm_offering, offref.gtm_offering_capability TO estimator_app;
    GRANT SELECT ON mapping.offering_gap_cluster, mapping.offering_platform_guard TO estimator_app;
    GRANT SELECT, UPDATE ON mapping.offering_routing_rule TO estimator_app;   -- an Administrator may retire or re-prioritise a rule, never delete one
    GRANT SELECT, INSERT, UPDATE, DELETE ON mapping.scope_item_offering_link, mapping.scope_item_offering_link_secondary TO estimator_app;
    GRANT USAGE, SELECT ON SEQUENCE mapping.scope_item_offering_link_secondary_secondary_id_seq TO estimator_app;
    GRANT SELECT, INSERT, UPDATE, DELETE ON estimate.estimate_offering, estimate.estimate_line_offering_resolution TO estimator_app;
    GRANT SELECT ON mapping.v_scope_item_offering_link, mapping.v_scope_item_offering_decision, mapping.v_console_overview,
                    dq.v_items_without_offering_link, dq.v_offering_link_contradicts_catalogue TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON offref.gtm_offering, offref.gtm_offering_capability, mapping.offering_gap_cluster, mapping.offering_platform_guard,
                    mapping.offering_routing_rule, mapping.scope_item_offering_link, mapping.scope_item_offering_link_secondary,
                    estimate.estimate_offering, estimate.estimate_line_offering_resolution,
                    mapping.v_scope_item_offering_link, mapping.v_scope_item_offering_decision, mapping.v_console_overview,
                    dq.v_items_without_offering_link, dq.v_offering_link_contradicts_catalogue TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    -- the link does not move with a catalogue release: the sync job reads, never writes
    GRANT SELECT ON offref.gtm_offering, offref.gtm_offering_capability, mapping.offering_gap_cluster, mapping.offering_platform_guard,
                    mapping.offering_routing_rule, mapping.scope_item_offering_link, mapping.scope_item_offering_link_secondary,
                    mapping.v_scope_item_offering_link, mapping.v_scope_item_offering_decision, mapping.v_console_overview,
                    dq.v_items_without_offering_link, dq.v_offering_link_contradicts_catalogue TO estimator_sync;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_superuser') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON offref.gtm_offering, offref.gtm_offering_capability, mapping.offering_gap_cluster,
                    mapping.offering_platform_guard, mapping.offering_routing_rule, mapping.scope_item_offering_link,
                    mapping.scope_item_offering_link_secondary, estimate.estimate_offering, estimate.estimate_line_offering_resolution TO estimator_superuser;
    GRANT SELECT ON mapping.v_scope_item_offering_link, mapping.v_scope_item_offering_decision, mapping.v_console_overview,
                    dq.v_items_without_offering_link, dq.v_offering_link_contradicts_catalogue TO estimator_superuser;
  END IF;
END $grants$;
