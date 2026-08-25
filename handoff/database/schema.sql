-- =====================================================================================
-- Zennify Estimator — BACKEND SCHEMA (v1 foundation)
-- PostgreSQL 16 / Cloud SQL for PostgreSQL
--
-- Schemas: gsim, capref, offref, mapping, estimate, govern, auth, audit, dq.
-- Model: GSIM Platform = catalogue L3 level, Scope Item Group = L4 level, Scope Item Template = leaf.
-- Two reviewed bridges (Platform->L3, Group->L4 rows); everything below them is derived.
--
-- FIELD CLASS TAGS used in column comments:
--   [SOURCE]    value copied verbatim from a supplied source column (lineage named)
--   [DERIVED]   deterministically computed from SOURCE values; never hand-edited
--   [TECH]      application-generated technical metadata (keys, hashes, timestamps)
--   [PROPOSED]  new application-owned business field; does not exist in any source
--   [EXTREF]    reference to an identifier owned by an external system
-- =====================================================================================

CREATE SCHEMA IF NOT EXISTS gsim;      -- Global Scope Item Master (operational master)
CREATE SCHEMA IF NOT EXISTS capref;    -- read-only projection of the Capability Catalogue
CREATE SCHEMA IF NOT EXISTS offref;    -- read-only projection of Productised Offerings
CREATE SCHEMA IF NOT EXISTS mapping;   -- Estimator-owned bridges and derived linkage
CREATE SCHEMA IF NOT EXISTS estimate;  -- estimates, revisions, lines, snapshots, calculation seam, import/export
CREATE SCHEMA IF NOT EXISTS govern;    -- custom Scope Item candidates and publication
CREATE SCHEMA IF NOT EXISTS auth;      -- users and roles
CREATE SCHEMA IF NOT EXISTS audit;     -- audit events
CREATE SCHEMA IF NOT EXISTS dq;        -- data-quality views

-- ----------------------------------------------------------------------------------
-- Shared enumerations (PROPOSED application vocabularies; not source values)
-- ----------------------------------------------------------------------------------
CREATE TYPE mapping.mapping_status AS ENUM
  ('PROPOSED','IN_REVIEW','APPROVED','REJECTED','STALE','RETIRED');
CREATE TYPE mapping.mapping_origin AS ENUM
  ('PROTOTYPE','USER','INHERITED','SYNC','PUBLICATION');
CREATE TYPE mapping.offering_basis AS ENUM
  ('CATALOGUE_L2','COMMERCIAL_EXCEPTION');
CREATE TYPE mapping.exception_type AS ENUM ('INCLUDE','EXCLUDE');
CREATE TYPE mapping.classification_domain AS ENUM ('CAPABILITY','OFFERING','SALES_PLAY');
CREATE TYPE mapping.capability_classification AS ENUM
  ('NO_CAPABILITY_LINK');
CREATE TYPE mapping.offering_classification AS ENUM
  ('NO_CURRENT_OFFERING','NOT_COMMERCIALLY_PACKAGED','COMMERCIAL_EXCEPTION','NO_MATCH');
CREATE TYPE mapping.alignment_status AS ENUM
  ('ALIGNED','PARTIALLY_ALIGNED','MULTIPLE_CANDIDATES','NO_MATCH','COMMERCIAL_EXCEPTION','STALE');

-- =====================================================================================
-- gsim — GLOBAL SCOPE ITEM MASTER
-- Source: Global_Scope_Items_Master_Normalised_1.xlsx / Scope_Items_Master (387 rows, 13 cols)
-- =====================================================================================

CREATE TABLE gsim.source_snapshot (
  source_snapshot_id  bigserial PRIMARY KEY,                                  -- [TECH]
  source_name         text        NOT NULL,                                   -- [TECH] file name
  source_version      text,                                                   -- [TECH] as declared by owner
  source_checksum     text        NOT NULL,                                   -- [TECH] sha256 of file
  imported_at         timestamptz NOT NULL DEFAULT now(),                     -- [TECH]
  imported_by         text        NOT NULL,                                   -- [TECH]
  row_count           integer     NOT NULL CHECK (row_count >= 0),            -- [TECH]
  load_status         text        NOT NULL CHECK (load_status IN ('STAGED','VALIDATED','APPLIED','FAILED'))
);

-- Allowed-value tables: populated ONLY from the distinct values present in the workbook.
CREATE TABLE gsim.platform (
  platform_name  text PRIMARY KEY,   -- [SOURCE] Scope_Items_Master.Platform (10 distinct values)
  platform_abbr  text NOT NULL UNIQUE CHECK (platform_abbr ~ '^[A-Z]{2,4}$'),  -- [SOURCE] Key_Definition abbreviations
  is_active      boolean NOT NULL DEFAULT true                                 -- [TECH]
);

CREATE TABLE gsim.role (
  role_name  text PRIMARY KEY        -- [SOURCE] Scope_Items_Master.Role (6 distinct values)
);

CREATE TABLE gsim.scope_item_group (
  platform_name  text NOT NULL REFERENCES gsim.platform(platform_name),  -- [SOURCE] Platform
  group_name     text NOT NULL,                                          -- [SOURCE] Scope Item Group Name
  PRIMARY KEY (platform_name, group_name)                                -- 72 Platform+Group combinations
);

CREATE TABLE gsim.estimating_factor (
  factor_text  text PRIMARY KEY      -- [SOURCE] Scope_Items_Master."Estimating Factor" exact text (149 distinct)
);

-- Reviewed parsing/configuration layer for the calculation engine (v2). Deliberately empty in v1.
CREATE TABLE gsim.estimating_factor_config (
  factor_text     text PRIMARY KEY REFERENCES gsim.estimating_factor(factor_text),
  behaviour       text NOT NULL CHECK (behaviour IN ('FIXED','PER_UNIT','PER_BLOCK','UNDEFINED')),  -- [PROPOSED]
  unit_label      text,                                                                             -- [PROPOSED]
  block_size      numeric(10,2) CHECK (block_size IS NULL OR block_size > 0),                        -- [PROPOSED]
  reviewed_by     text NOT NULL,                                                                    -- [TECH]
  reviewed_at     timestamptz NOT NULL DEFAULT now()                                                -- [TECH]
);

CREATE TABLE gsim.scope_item (
  si_id                text PRIMARY KEY CHECK (si_id ~ '^SI-[A-Z]{2,4}-[0-9]{3,}$'),  -- [SOURCE] SI_ID (canonical, immutable)
  platform_name        text NOT NULL REFERENCES gsim.platform(platform_name),        -- [SOURCE] Platform
  group_name           text NOT NULL,                                                 -- [SOURCE] Scope Item Group Name
  template_name        text NOT NULL,                                                 -- [SOURCE] Scope Item Template Name
  description          text NOT NULL,                                                 -- [SOURCE] Description
  assumptions          text,                                                          -- [SOURCE] Assumptions (188 legitimate blanks)
  estimating_factor    text REFERENCES gsim.estimating_factor(factor_text),           -- [SOURCE] Estimating Factor (13 legitimate blanks)
  role_name            text NOT NULL REFERENCES gsim.role(role_name),                 -- [SOURCE] Role
  level_1_hours        numeric(8,2) NOT NULL CHECK (level_1_hours >= 0),              -- [SOURCE] "Level 1 Hours" (complexity tier, NOT catalogue L1)
  level_2_hours        numeric(8,2) NOT NULL CHECK (level_2_hours >= 0),              -- [SOURCE] "Level 2 Hours"
  level_3_hours        numeric(8,2) NOT NULL CHECK (level_3_hours >= 0),              -- [SOURCE] "Level 3 Hours"
  scoping_guidance     text,                                                          -- [SOURCE] Scoping Guidance (109 legitimate blanks)
  scoping_questions    text,                                                          -- [SOURCE] Scoping Questions (239 legitimate blanks)
  source_snapshot_id   bigint NOT NULL REFERENCES gsim.source_snapshot(source_snapshot_id),  -- [TECH]
  source_row_hash      text NOT NULL,                                                 -- [TECH] sha256 over the 13 source fields
  lifecycle_status     text NOT NULL DEFAULT 'PUBLISHED'
                       CHECK (lifecycle_status IN ('PUBLISHED','RETIRED')),           -- [PROPOSED]
  created_at           timestamptz NOT NULL DEFAULT now(),                            -- [TECH]
  updated_at           timestamptz NOT NULL DEFAULT now(),                            -- [TECH]
  CONSTRAINT scope_item_natural_key UNIQUE (platform_name, group_name, template_name),
  CONSTRAINT scope_item_group_fk FOREIGN KEY (platform_name, group_name)
    REFERENCES gsim.scope_item_group(platform_name, group_name),
  CONSTRAINT scope_item_hours_monotonic CHECK (level_1_hours <= level_2_hours AND level_2_hours <= level_3_hours)
);
COMMENT ON TABLE gsim.scope_item IS
  'Authoritative GSIM row. Exactly the 13 workbook fields plus technical metadata. Contains NO capability, L3, L4 or offering columns by design.';

-- Per-platform key counter for new published items (SI-{ABBR}-{nnn}); never derived by recounting.
CREATE TABLE gsim.si_key_counter (
  platform_abbr  text PRIMARY KEY REFERENCES gsim.platform(platform_abbr),
  last_seq       integer NOT NULL CHECK (last_seq >= 0)                        -- [TECH]
);

CREATE OR REPLACE FUNCTION gsim.next_si_id(p_platform_name text) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE v_abbr text; v_seq integer;
BEGIN
  SELECT platform_abbr INTO v_abbr FROM gsim.platform WHERE platform_name = p_platform_name;
  IF v_abbr IS NULL THEN RAISE EXCEPTION 'Unknown GSIM platform %', p_platform_name; END IF;
  UPDATE gsim.si_key_counter SET last_seq = last_seq + 1 WHERE platform_abbr = v_abbr RETURNING last_seq INTO v_seq;
  IF v_seq IS NULL THEN RAISE EXCEPTION 'No key counter initialised for platform %', v_abbr; END IF;
  RETURN format('SI-%s-%s', v_abbr, lpad(v_seq::text, 3, '0'));
END $$;

-- =====================================================================================
-- capref — CAPABILITY CATALOGUE PROJECTION (read-only, versioned by release)
-- Source: Pillar {1..4} Comprehensive Capability Mapping v7.1.xlsx
--   Tab 2_Capability_Map      -> L1 (derived key), L2
--   Tab 4_L3_Detailed         -> L3
--   Tab 2 col L3_Platforms_Addressing_SubCap -> L2<->L3
--   Tab 5_L4_Detailed_Features -> L4 (reference/display level only)
--   Tab _R1_Source_Reference  -> L2 alias history (v5.0 -> v7.1)
-- Pillar and Category exist ONLY as lineage attributes on L1; they are not levels.
-- =====================================================================================

CREATE TABLE capref.capability_release (
  release_id     serial PRIMARY KEY,                     -- [TECH]
  release_label  text NOT NULL UNIQUE,                   -- [SOURCE] e.g. 'v7.1' (file titles / Evidence Pack)
  loaded_at      timestamptz NOT NULL DEFAULT now(),     -- [TECH]
  loaded_by      text NOT NULL,                          -- [TECH]
  is_current     boolean NOT NULL DEFAULT false,         -- [TECH] exactly one current release
  notes          text
);
CREATE UNIQUE INDEX capability_release_one_current ON capref.capability_release (is_current) WHERE is_current;

CREATE TABLE capref.release_source_file (
  release_id  integer NOT NULL REFERENCES capref.capability_release(release_id),
  file_name   text NOT NULL,                             -- [TECH]
  sha256      text NOT NULL,                             -- [TECH]
  file_scope  text NOT NULL,                             -- [SOURCE] e.g. 'Pillar 1' (lineage only)
  PRIMARY KEY (release_id, file_name)
);

CREATE TABLE capref.l1_capability (
  release_id     integer NOT NULL REFERENCES capref.capability_release(release_id),
  l1_key         text NOT NULL,          -- [DERIVED] prefix of Sub_Cap_ID before its last segment, e.g. 'P4C2.4'. Source has NO L1 identifier.
  l1_name        text NOT NULL,          -- [SOURCE] Tab2.L1_Capability
  category_code  text NOT NULL,          -- [DERIVED] e.g. 'P4C2' (lineage attribute, not a level)
  category_name  text NOT NULL,          -- [SOURCE] Tab2.Category (lineage attribute, not a level)
  pillar_code    text NOT NULL,          -- [DERIVED] e.g. 'P4' (lineage attribute, not a level)
  PRIMARY KEY (release_id, l1_key)
);
COMMENT ON COLUMN capref.l1_capability.l1_key IS
  'DERIVED technical key. Change request open with catalogue owner for an explicit L1 ID. Same name may legitimately occur under two keys (e.g. Model Risk Management in P1C2.4 and P4C2.4).';

CREATE TABLE capref.l2_subcapability (
  release_id       integer NOT NULL REFERENCES capref.capability_release(release_id),
  sub_cap_id       text NOT NULL CHECK (sub_cap_id ~ '^P[1-4]C[0-9]+\.[0-9]+\.([0-9]+|[A-Z]+[0-9]+)$'),  -- [EXTREF] Tab2.Sub_Cap_ID
  sub_cap_name     text NOT NULL,        -- [SOURCE] Tab2.Sub_Cap_Name
  description      text NOT NULL,        -- [SOURCE] Tab2.Description
  solution_type    text,                 -- [SOURCE] Tab2.Solution_Type
  tier             text,                 -- [SOURCE] Tab2.Tier
  personas         text,                 -- [SOURCE] Tab2.Personas
  l1_key           text NOT NULL,        -- [DERIVED] see l1_capability
  source_status    text NOT NULL,        -- [SOURCE] Tab2.Zennify_Status (input toggle; authoritative status)
  source_file      text NOT NULL,        -- [TECH]
  row_hash         text NOT NULL,        -- [TECH]
  PRIMARY KEY (release_id, sub_cap_id),
  FOREIGN KEY (release_id, l1_key) REFERENCES capref.l1_capability(release_id, l1_key)
);

CREATE TABLE capref.l2_alias (
  release_id        integer NOT NULL REFERENCES capref.capability_release(release_id),
  sub_cap_id        text NOT NULL,       -- [EXTREF] current ID
  prior_sub_cap_id  text NOT NULL,       -- [SOURCE] _R1."Sub_Cap_ID (v5.0 original)"
  prior_version     text NOT NULL,       -- [SOURCE] 'v5.0'
  PRIMARY KEY (release_id, prior_sub_cap_id, sub_cap_id),   -- one prior ID may have been SPLIT into several current IDs (17 prior -> 24 current in v7.1)
  FOREIGN KEY (release_id, sub_cap_id) REFERENCES capref.l2_subcapability(release_id, sub_cap_id)
);

CREATE TABLE capref.l3_platform (
  release_id     integer NOT NULL REFERENCES capref.capability_release(release_id),
  l3_id          text NOT NULL CHECK (l3_id ~ '^L3-[A-Z0-9\-]+$'),   -- [EXTREF] Tab4.L3_ID
  vendor         text NOT NULL,          -- [SOURCE] Tab4.Vendor (canonical copy; variants kept below)
  platform_name  text NOT NULL,          -- [SOURCE] Tab4.Platform_Name (canonical copy)
  category       text,                   -- [SOURCE] Tab4.Category
  description    text,                   -- [SOURCE] Tab4.Description
  reference_url  text,                   -- [SOURCE] Tab4.Reference_URL
  canonical_file text NOT NULL,          -- [TECH] which pillar file supplied the canonical text
  PRIMARY KEY (release_id, l3_id)
);
COMMENT ON TABLE capref.l3_platform IS
  'L3 = vendor platform/product (confirmed from Tab 4: Vendor + Platform_Name). 56 L3_IDs are defined in more than one pillar file; canonical text = first file in P1..P4 order, all variants preserved in l3_platform_variant.';

CREATE TABLE capref.l3_platform_variant (
  release_id     integer NOT NULL,
  l3_id          text NOT NULL,
  source_file    text NOT NULL,          -- [TECH]
  vendor         text NOT NULL,          -- [SOURCE]
  platform_name  text NOT NULL,          -- [SOURCE]
  PRIMARY KEY (release_id, l3_id, source_file),
  FOREIGN KEY (release_id, l3_id) REFERENCES capref.l3_platform(release_id, l3_id)
);

-- Which L3 platforms address which L2 (Tab 2 col L3_Platforms_Addressing_SubCap, parsed "[L3-ID] Name").
CREATE TABLE capref.l2_l3_link (
  release_id  integer NOT NULL,
  sub_cap_id  text NOT NULL,
  l3_id       text NOT NULL,
  PRIMARY KEY (release_id, sub_cap_id, l3_id),
  FOREIGN KEY (release_id, sub_cap_id) REFERENCES capref.l2_subcapability(release_id, sub_cap_id),
  FOREIGN KEY (release_id, l3_id)      REFERENCES capref.l3_platform(release_id, l3_id)
);

-- L4 features: reference/display level. The source has NO feature identifier and the
-- (Sub_Cap_ID, L3_Platform_ID, Feature_Name) triple is not unique (2 duplicates in v7.1).
CREATE TABLE capref.l4_feature (
  release_id                       integer NOT NULL,
  l4_key                           text NOT NULL,     -- [TECH] 'L4-' + sha256(sub_cap_id|l3_id|feature_name|feature_type|description)[:20] + '-' + dup_ordinal
  sub_cap_id                       text NOT NULL,     -- [EXTREF] Tab5.Sub_Cap_ID
  l3_id                            text NOT NULL,     -- [EXTREF] Tab5.L3_Platform_ID
  feature_name                     text NOT NULL,     -- [SOURCE] Tab5.Feature_Name
  vendor                           text,              -- [SOURCE] Tab5.Vendor
  feature_type                     text,              -- [SOURCE] Tab5.Feature_Type
  customization_level              text,              -- [SOURCE] Tab5.Customization_Level
  detailed_description             text,              -- [SOURCE] Tab5.Detailed_Description
  configuration_path               text,              -- [SOURCE] Tab5.Configuration_Path
  validated_customization_patterns text,              -- [SOURCE] Tab5.Validated_Customization_Patterns
  reference_url                    text,              -- [SOURCE] Tab5.Reference_URL
  is_supplemental                  boolean,           -- [SOURCE] Tab5.Is_Supplemental ('Yes'/'No')
  source_status                    text NOT NULL,     -- [SOURCE] Tab5.Zennify_Effective_Status (cached value)
  source_file                      text NOT NULL,     -- [TECH]
  dup_ordinal                      smallint NOT NULL DEFAULT 1,  -- [TECH]
  row_hash                         text NOT NULL,     -- [TECH]
  PRIMARY KEY (release_id, l4_key),
  FOREIGN KEY (release_id, sub_cap_id, l3_id) REFERENCES capref.l2_l3_link(release_id, sub_cap_id, l3_id)
);
CREATE INDEX l4_feature_pair_idx ON capref.l4_feature (release_id, sub_cap_id, l3_id);
COMMENT ON TABLE capref.l4_feature IS
  'Reference/display only. No filter, publication gate, FK requirement or offering rule may depend on L4 (master prompt §4.1). Estimator links may cite L4 rows as witness evidence.';

CREATE TABLE capref.capability_sync_run (
  sync_run_id     bigserial PRIMARY KEY,                  -- [TECH]
  release_id      integer REFERENCES capref.capability_release(release_id),
  started_at      timestamptz NOT NULL DEFAULT now(),
  finished_at     timestamptz,
  started_by      text NOT NULL,
  status          text NOT NULL CHECK (status IN ('STAGED','VALIDATED','APPLIED','FAILED','ROLLED_BACK')),
  impact_report   jsonb                                   -- [TECH] additions/updates/removals/stale mappings
);
CREATE TABLE capref.capability_sync_issue (
  issue_id     bigserial PRIMARY KEY,
  sync_run_id  bigint NOT NULL REFERENCES capref.capability_sync_run(sync_run_id),
  severity     text NOT NULL CHECK (severity IN ('ERROR','WARNING','INFO')),
  entity       text NOT NULL,           -- e.g. 'L3 name variant', 'missing cached status'
  reference    text,                    -- source id / file / row
  detail       text NOT NULL
);

-- =====================================================================================
-- offref — PRODUCTISED OFFERING PROJECTION (read-only, versioned by capability release)
-- Source: Tab 10_Productized_Offerings (canonical copy per decision D-01), Tab 12_Offering_SubCap_Matrix
-- =====================================================================================

CREATE TABLE offref.productised_offering (
  release_id           integer NOT NULL REFERENCES capref.capability_release(release_id),
  offering_id          text NOT NULL CHECK (offering_id ~ '^OFF-[A-Z0-9\-]+$'),  -- [EXTREF] Tab10.Offering_ID (canonical edition)
  offering_name        text NOT NULL,   -- [SOURCE] Tab10.Offering_Name
  category             text,            -- [SOURCE] Tab10.Category
  wrap_around          text,            -- [SOURCE] Tab10.Wrap_Around
  status               text,            -- [SOURCE] Tab10.Status
  overview             text,            -- [SOURCE] Tab10.Overview
  industry_challenge   text,            -- [SOURCE] Tab10.Industry_Challenge
  outcomes             text,            -- [SOURCE] Tab10.Outcomes (semicolon-separated)
  core_capabilities    text,            -- [SOURCE] Tab10.Core_Capabilities
  tiers                text,            -- [SOURCE] Tab10.Tiers (tier - pricing - description)
  primary_vendors      text,            -- [SOURCE] Tab10.Primary_Vendors
  l3_platforms_used    text,            -- [SOURCE] Tab10.L3_Platforms_Used
  target_personas      text,            -- [SOURCE] Tab10.Target_Personas
  reference_url        text,            -- [SOURCE] Tab10.Reference_URL
  source_evidence      text,            -- [SOURCE] Tab10.Source_Evidence
  source_doc_section   text,            -- [SOURCE] Tab10.Source_Doc_Section
  source_status        text NOT NULL,   -- [SOURCE] Tab10.Zennify_Effective_Status (canonical copy)
  canonical_file       text NOT NULL,   -- [TECH]
  PRIMARY KEY (release_id, offering_id)
);

-- Alias crosswalk: every code/name that any source file uses for the same offering.
CREATE TABLE offref.offering_alias (
  release_id    integer NOT NULL,
  alias_code    text NOT NULL,          -- [SOURCE] Offering_ID as written in the aliased file
  alias_name    text NOT NULL,          -- [SOURCE] Offering_Name as written in the aliased file
  source_file   text NOT NULL,          -- [TECH] evidence
  offering_id   text NOT NULL,          -- canonical
  PRIMARY KEY (release_id, alias_code, source_file),
  FOREIGN KEY (release_id, offering_id) REFERENCES offref.productised_offering(release_id, offering_id)
);

-- Offering -> L2 (Tab 12). This is the ONLY source of offering-to-capability evidence.
CREATE TABLE offref.offering_l2_link (
  release_id                     integer NOT NULL,
  offering_id                    text NOT NULL,
  sub_cap_id                     text NOT NULL,
  mapping_rationale              text,            -- [SOURCE] Tab12.Mapping_Rationale
  maturity_lift                  text,            -- [SOURCE] Tab12.Maturity_Lift
  capabilities_addressing_subcap text,            -- [SOURCE] Tab12.Capabilities_Addressing_SubCap
  reference_url                  text,            -- [SOURCE] Tab12.Reference_URL
  source_status                  text NOT NULL,   -- [SOURCE] Tab12.Zennify_Effective_Status
  source_file                    text NOT NULL,   -- [TECH]
  PRIMARY KEY (release_id, offering_id, sub_cap_id),
  FOREIGN KEY (release_id, offering_id) REFERENCES offref.productised_offering(release_id, offering_id),
  FOREIGN KEY (release_id, sub_cap_id)  REFERENCES capref.l2_subcapability(release_id, sub_cap_id)
);
CREATE INDEX offering_l2_link_subcap_idx ON offref.offering_l2_link (release_id, sub_cap_id);

CREATE TABLE offref.offering_sync_run (
  sync_run_id   bigserial PRIMARY KEY,
  release_id    integer REFERENCES capref.capability_release(release_id),
  started_at    timestamptz NOT NULL DEFAULT now(),
  finished_at   timestamptz,
  started_by    text NOT NULL,
  status        text NOT NULL CHECK (status IN ('STAGED','VALIDATED','APPLIED','FAILED','ROLLED_BACK')),
  impact_report jsonb
);

-- =====================================================================================
-- mapping — ESTIMATOR-OWNED BRIDGES AND DERIVED LINKAGE
--
--   gsim.platform          --platform_l3_link-->  capref.l3_platform        reviewed bridge (Platform = L3 level)
--   gsim.scope_item_group  --group_l4_link----->  capref.l4_feature         reviewed bridge (Group = L4 level), M:N
--   gsim.scope_item        --scope_item_feature_link--> capref.l4_feature   optional per-item NARROWING of the Group's rows
--   L2, L1, L3 justification, Offerings                                     DERIVED (views); never stored on the item
-- =====================================================================================

CREATE TABLE mapping.platform_l3_link (
  platform_name   text NOT NULL REFERENCES gsim.platform(platform_name),
  release_id      integer NOT NULL,
  l3_id           text NOT NULL,
  mapping_status  mapping.mapping_status NOT NULL DEFAULT 'PROPOSED',   -- [PROPOSED]
  origin          mapping.mapping_origin NOT NULL,                      -- [PROPOSED]
  rationale       text,
  proposed_by     text NOT NULL, proposed_at timestamptz NOT NULL DEFAULT now(),
  reviewed_by     text, reviewed_at timestamptz,
  PRIMARY KEY (platform_name, release_id, l3_id),
  FOREIGN KEY (release_id, l3_id) REFERENCES capref.l3_platform(release_id, l3_id)
);
COMMENT ON TABLE mapping.platform_l3_link IS 'Which catalogue L3 platforms a GSIM Platform is. 8 of 10 platforms have L3 counterparts; Change Management and Data Migration have none in v7.1.';

CREATE TABLE mapping.group_l4_link (
  platform_name   text NOT NULL,
  group_name      text NOT NULL,
  release_id      integer NOT NULL,
  l4_key          text NOT NULL,
  mapping_status  mapping.mapping_status NOT NULL DEFAULT 'PROPOSED',   -- [PROPOSED]
  origin          mapping.mapping_origin NOT NULL,                      -- [PROPOSED]
  evidence        text,                                                 -- [PROPOSED] e.g. 'witnessed by SI-DC-037, SI-DC-038'
  proposed_by     text NOT NULL, proposed_at timestamptz NOT NULL DEFAULT now(),
  reviewed_by     text, reviewed_at timestamptz,
  PRIMARY KEY (platform_name, group_name, release_id, l4_key),
  FOREIGN KEY (platform_name, group_name) REFERENCES gsim.scope_item_group(platform_name, group_name),
  FOREIGN KEY (release_id, l4_key) REFERENCES capref.l4_feature(release_id, l4_key)
);
CREATE INDEX group_l4_link_l4_idx ON mapping.group_l4_link (release_id, l4_key) WHERE mapping_status = 'APPROVED';
COMMENT ON TABLE mapping.group_l4_link IS 'Group = L4 level. Many-to-many, reviewed by people (GSIM group names and catalogue feature names do not name-join: 5 of 72 exact). Each L4 row already carries its L2 and L3, so L2/L1/L3 are inherited from here.';

-- Optional per-item narrowing: an item may keep a SUBSET of its Group''s L4 rows, never rows outside them.
CREATE TABLE mapping.scope_item_feature_link (
  si_id           text NOT NULL REFERENCES gsim.scope_item(si_id),
  release_id      integer NOT NULL,
  l4_key          text NOT NULL,
  mapping_status  mapping.mapping_status NOT NULL DEFAULT 'PROPOSED',
  origin          mapping.mapping_origin NOT NULL,
  rationale       text,
  proposed_by     text NOT NULL, proposed_at timestamptz NOT NULL DEFAULT now(),
  reviewed_by     text, reviewed_at timestamptz,
  PRIMARY KEY (si_id, release_id, l4_key),
  FOREIGN KEY (release_id, l4_key) REFERENCES capref.l4_feature(release_id, l4_key)
);

CREATE TABLE mapping.scope_item_classification (
  si_id            text NOT NULL REFERENCES gsim.scope_item(si_id),
  domain           mapping.classification_domain NOT NULL,
  classification   text NOT NULL,                                  -- NO_CAPABILITY_LINK | NO_CURRENT_OFFERING | NOT_COMMERCIALLY_PACKAGED | COMMERCIAL_EXCEPTION
  rationale        text,
  mapping_status   mapping.mapping_status NOT NULL DEFAULT 'PROPOSED',
  origin           mapping.mapping_origin NOT NULL,
  proposed_by      text NOT NULL, proposed_at timestamptz NOT NULL DEFAULT now(),
  reviewed_by      text, reviewed_at timestamptz,
  PRIMARY KEY (si_id, domain)
);

CREATE TABLE mapping.scope_item_offering_exception (
  si_id            text NOT NULL REFERENCES gsim.scope_item(si_id),
  release_id       integer NOT NULL,
  offering_id      text NOT NULL,
  exception_type   mapping.exception_type NOT NULL,                 -- INCLUDE / EXCLUDE
  set_primary      boolean NOT NULL DEFAULT false,
  rationale        text NOT NULL,
  mapping_status   mapping.mapping_status NOT NULL DEFAULT 'PROPOSED',
  proposed_by      text NOT NULL, proposed_at timestamptz NOT NULL DEFAULT now(),
  reviewed_by      text, reviewed_at timestamptz,
  PRIMARY KEY (si_id, release_id, offering_id),
  FOREIGN KEY (release_id, offering_id) REFERENCES offref.productised_offering(release_id, offering_id)
);

CREATE TABLE mapping.sales_play (
  sales_play_id   text PRIMARY KEY CHECK (sales_play_id ~ '^SP-[A-Z0-9\-]+$'),
  sales_play_name text NOT NULL,
  status          text NOT NULL DEFAULT 'NOT_DEVELOPED' CHECK (status IN ('NOT_DEVELOPED','DRAFT','ACTIVE','RETIRED')),
  owner           text
);
CREATE TABLE mapping.scope_item_sales_play_link (
  si_id          text NOT NULL REFERENCES gsim.scope_item(si_id),
  sales_play_id  text NOT NULL REFERENCES mapping.sales_play(sales_play_id),
  mapping_status mapping.mapping_status NOT NULL DEFAULT 'PROPOSED',
  rationale      text,
  proposed_by    text NOT NULL, proposed_at timestamptz NOT NULL DEFAULT now(),
  reviewed_by    text, reviewed_at timestamptz,
  PRIMARY KEY (si_id, sales_play_id)
);

-- ---------------- structural triggers ----------------
-- (1) Group -> L4: the L4 row''s L3 must be bridged to the Group''s Platform; APPROVED needs an APPROVED bridge.
CREATE OR REPLACE FUNCTION mapping.trg_check_group_l4() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_l3 text; v_bridge mapping.mapping_status;
BEGIN
  SELECT l3_id INTO v_l3 FROM capref.l4_feature WHERE release_id = NEW.release_id AND l4_key = NEW.l4_key;
  SELECT mapping_status INTO v_bridge FROM mapping.platform_l3_link WHERE platform_name = NEW.platform_name AND release_id = NEW.release_id AND l3_id = v_l3;
  IF v_bridge IS NULL THEN
    RAISE EXCEPTION 'L4 % sits on % which is not bridged to platform %', NEW.l4_key, v_l3, NEW.platform_name;
  END IF;
  IF NEW.mapping_status = 'APPROVED' AND v_bridge <> 'APPROVED' THEN
    RAISE EXCEPTION 'Cannot approve group bridge %/% via %: platform bridge is %', NEW.platform_name, NEW.group_name, v_l3, v_bridge;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER group_l4_check BEFORE INSERT OR UPDATE ON mapping.group_l4_link FOR EACH ROW EXECUTE FUNCTION mapping.trg_check_group_l4();

-- (2) Item narrowing: the row must belong to the item''s own Group bridge (never widened).
CREATE OR REPLACE FUNCTION mapping.trg_check_item_feature() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_p text; v_g text; v_status mapping.mapping_status;
BEGIN
  SELECT platform_name, group_name INTO v_p, v_g FROM gsim.scope_item WHERE si_id = NEW.si_id;
  SELECT mapping_status INTO v_status FROM mapping.group_l4_link WHERE platform_name = v_p AND group_name = v_g AND release_id = NEW.release_id AND l4_key = NEW.l4_key;
  IF v_status IS NULL THEN
    RAISE EXCEPTION 'L4 % is not part of the Group bridge for %/% — an item cannot be linked wider than its Group', NEW.l4_key, v_p, v_g;
  END IF;
  IF NEW.mapping_status = 'APPROVED' AND v_status <> 'APPROVED' THEN
    RAISE EXCEPTION 'Cannot approve item feature % before the Group bridge row is approved', NEW.l4_key;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER item_feature_check BEFORE INSERT OR UPDATE ON mapping.scope_item_feature_link FOR EACH ROW EXECUTE FUNCTION mapping.trg_check_item_feature();

-- ---------------- derived views ----------------
-- Effective L4 rows per item: explicit APPROVED subset if the item has one, else all APPROVED rows of its Group.
CREATE OR REPLACE VIEW mapping.v_scope_item_feature AS
SELECT s.si_id, g.release_id, g.l4_key,
       CASE WHEN EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.mapping_status = 'APPROVED')
            THEN 'ITEM_SUBSET' ELSE 'GROUP_INHERITED' END AS basis
  FROM gsim.scope_item s
  JOIN mapping.group_l4_link g ON g.platform_name = s.platform_name AND g.group_name = s.group_name AND g.mapping_status = 'APPROVED'
 WHERE s.lifecycle_status = 'PUBLISHED'
   AND (NOT EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.mapping_status = 'APPROVED')
        OR EXISTS (SELECT 1 FROM mapping.scope_item_feature_link f WHERE f.si_id = s.si_id AND f.release_id = g.release_id AND f.l4_key = g.l4_key AND f.mapping_status = 'APPROVED'));

-- Item -> L2 -> L1 with L3 justification (the L3 of the L4 row, bridged to the item''s Platform by construction) and L4 evidence.
CREATE OR REPLACE VIEW mapping.v_scope_item_capability AS
SELECT f.si_id, f.release_id, l4.sub_cap_id, l2.sub_cap_name, l2.l1_key, l1.l1_name,
       l4.l3_id, l3.platform_name AS l3_platform_name,
       array_agg(DISTINCT l4.feature_name ORDER BY l4.feature_name) AS evidence_features,
       bool_or(f.basis = 'ITEM_SUBSET') AS item_narrowed
  FROM mapping.v_scope_item_feature f
  JOIN capref.l4_feature      l4 ON l4.release_id = f.release_id AND l4.l4_key = f.l4_key
  JOIN capref.l2_subcapability l2 ON l2.release_id = f.release_id AND l2.sub_cap_id = l4.sub_cap_id AND l2.source_status = 'Active'
  JOIN capref.l1_capability    l1 ON l1.release_id = f.release_id AND l1.l1_key = l2.l1_key
  JOIN capref.l3_platform      l3 ON l3.release_id = f.release_id AND l3.l3_id = l4.l3_id
 GROUP BY f.si_id, f.release_id, l4.sub_cap_id, l2.sub_cap_name, l2.l1_key, l1.l1_name, l4.l3_id, l3.platform_name;

-- Derived offering membership: item L2s x Tab 12 (many-to-many). is_primary is a DISPLAY ORDER only, exactly the
-- prototype rule: highest overlap count first, then offering_id. It is not a business decision.
CREATE OR REPLACE VIEW mapping.v_scope_item_offering_derived AS
WITH ov AS (
  SELECT c.si_id, c.release_id, o.offering_id,
         array_agg(DISTINCT c.sub_cap_id ORDER BY c.sub_cap_id) AS overlap_sub_cap_ids,
         count(DISTINCT c.sub_cap_id) AS overlap_count
    FROM mapping.v_scope_item_capability c
    JOIN offref.offering_l2_link o ON o.release_id = c.release_id AND o.sub_cap_id = c.sub_cap_id AND o.source_status = 'Active'
   GROUP BY c.si_id, c.release_id, o.offering_id),
tot AS (SELECT si_id, release_id, count(DISTINCT sub_cap_id) AS item_l2_count FROM mapping.v_scope_item_capability GROUP BY 1,2),
ranked AS (
  SELECT ov.*, tot.item_l2_count,
         max(ov.overlap_count) OVER (PARTITION BY ov.si_id, ov.release_id) AS best,
         count(*) OVER (PARTITION BY ov.si_id, ov.release_id) AS n_offerings
    FROM ov JOIN tot ON tot.si_id = ov.si_id AND tot.release_id = ov.release_id),
tied AS (SELECT si_id, release_id, count(*) AS n_best FROM ranked WHERE overlap_count = best GROUP BY 1,2)
SELECT r.si_id, r.release_id, r.offering_id, r.overlap_sub_cap_ids, r.overlap_count, r.item_l2_count,
       CASE WHEN r.overlap_count = r.item_l2_count AND t.n_best = 1 THEN 'ALIGNED'
            WHEN r.overlap_count = r.best AND t.n_best > 1 THEN 'MULTIPLE_CANDIDATES'
            WHEN r.overlap_count = r.item_l2_count THEN 'ALIGNED'
            ELSE 'PARTIALLY_ALIGNED' END::mapping.alignment_status AS alignment_status,
       (row_number() OVER (PARTITION BY r.si_id, r.release_id ORDER BY r.overlap_count DESC, r.offering_id) = 1) AS is_primary
  FROM ranked r JOIN tied t ON t.si_id = r.si_id AND t.release_id = r.release_id;

-- Effective offering membership = derived minus approved EXCLUDE plus approved INCLUDE; owner-set primary overrides.
CREATE OR REPLACE VIEW mapping.v_scope_item_offering AS
SELECT d.si_id, d.release_id, d.offering_id, 'CATALOGUE_L2'::mapping.offering_basis AS mapping_basis,
       d.overlap_sub_cap_ids, d.overlap_count, d.item_l2_count, d.alignment_status,
       d.is_primary
  FROM mapping.v_scope_item_offering_derived d
 WHERE NOT EXISTS (SELECT 1 FROM mapping.scope_item_offering_exception e WHERE e.si_id = d.si_id AND e.release_id = d.release_id AND e.offering_id = d.offering_id AND e.exception_type = 'EXCLUDE' AND e.mapping_status = 'APPROVED')
UNION ALL
SELECT e.si_id, e.release_id, e.offering_id, 'COMMERCIAL_EXCEPTION'::mapping.offering_basis, ARRAY[]::text[], 0::bigint, 0::bigint, 'COMMERCIAL_EXCEPTION'::mapping.alignment_status, false
  FROM mapping.scope_item_offering_exception e
 WHERE e.exception_type = 'INCLUDE' AND e.mapping_status = 'APPROVED'
   AND NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_offering_derived d WHERE d.si_id = e.si_id AND d.release_id = e.release_id AND d.offering_id = e.offering_id);

-- One row per item with the whole trace: what catalogue cards and estimate lines read.
CREATE OR REPLACE VIEW mapping.v_scope_item_trace AS
SELECT s.si_id, s.platform_name, s.group_name, s.template_name, s.description, s.assumptions, s.estimating_factor, s.role_name,
       s.level_1_hours, s.level_2_hours, s.level_3_hours, s.scoping_guidance, s.scoping_questions,
       r.release_id, r.release_label,
       (SELECT array_agg(DISTINCT c.l1_key)     FROM mapping.v_scope_item_capability c WHERE c.si_id = s.si_id AND c.release_id = r.release_id) AS l1_keys,
       (SELECT array_agg(DISTINCT c.sub_cap_id) FROM mapping.v_scope_item_capability c WHERE c.si_id = s.si_id AND c.release_id = r.release_id) AS sub_cap_ids,
       (SELECT array_agg(DISTINCT c.l3_id)      FROM mapping.v_scope_item_capability c WHERE c.si_id = s.si_id AND c.release_id = r.release_id) AS l3_ids,
       (SELECT array_agg(DISTINCT f.l4_key)     FROM mapping.v_scope_item_feature f    WHERE f.si_id = s.si_id AND f.release_id = r.release_id) AS l4_keys,
       (SELECT array_agg(o.offering_id ORDER BY o.is_primary DESC, o.overlap_count DESC, o.offering_id) FROM mapping.v_scope_item_offering o WHERE o.si_id = s.si_id AND o.release_id = r.release_id) AS offering_ids,
       (SELECT o.offering_id FROM mapping.v_scope_item_offering o WHERE o.si_id = s.si_id AND o.release_id = r.release_id AND o.is_primary LIMIT 1) AS primary_offering_id,
       (SELECT classification FROM mapping.scope_item_classification k WHERE k.si_id = s.si_id AND k.domain = 'CAPABILITY' AND k.mapping_status = 'APPROVED') AS capability_classification,
       (SELECT classification FROM mapping.scope_item_classification k WHERE k.si_id = s.si_id AND k.domain = 'OFFERING'   AND k.mapping_status = 'APPROVED') AS offering_classification
  FROM gsim.scope_item s CROSS JOIN capref.capability_release r
 WHERE r.is_current AND s.lifecycle_status = 'PUBLISHED';

-- ---------------- the filters: DISTINCT si_id over the same published set ----------------
CREATE OR REPLACE FUNCTION mapping.filter_by_platform(p_platform text, p_group text DEFAULT NULL)
RETURNS TABLE (si_id text) LANGUAGE sql STABLE AS $$
  SELECT DISTINCT s.si_id FROM gsim.scope_item s
   WHERE s.lifecycle_status = 'PUBLISHED' AND (p_platform IS NULL OR s.platform_name = p_platform) AND (p_group IS NULL OR s.group_name = p_group);
$$;
-- L1 -> L2 -> items; the L3 on the item''s L4 rows is the justification and is platform-bridged by construction.
CREATE OR REPLACE FUNCTION mapping.filter_by_capability(p_release_id integer, p_l1_key text, p_sub_cap_id text DEFAULT NULL)
RETURNS TABLE (si_id text) LANGUAGE sql STABLE AS $$
  SELECT DISTINCT c.si_id FROM mapping.v_scope_item_capability c
   WHERE c.release_id = p_release_id AND (p_l1_key IS NULL OR c.l1_key = p_l1_key) AND (p_sub_cap_id IS NULL OR c.sub_cap_id = p_sub_cap_id);
$$;
CREATE OR REPLACE FUNCTION mapping.filter_by_offering(p_release_id integer, p_offering_id text)
RETURNS TABLE (si_id text) LANGUAGE sql STABLE AS $$
  SELECT DISTINCT o.si_id FROM mapping.v_scope_item_offering o WHERE o.release_id = p_release_id AND o.offering_id = p_offering_id;
$$;

-- =====================================================================================
-- estimate — ESTIMATES, REVISIONS, LINE SNAPSHOTS, CALCULATION SEAM, IMPORT/EXPORT
-- =====================================================================================
CREATE TABLE estimate.calculation_rule_version (
  rule_version   text PRIMARY KEY,                    -- e.g. 'v0-prototype' (documented verbatim), 'v1-hours-only'
  description    text NOT NULL,
  is_active      boolean NOT NULL DEFAULT false,
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE estimate.rate_card_version (             -- v2: rates. v1: table exists, no rows are seeded.
  rate_card_version text PRIMARY KEY,
  description       text NOT NULL,
  effective_from    date, effective_to date,
  is_active         boolean NOT NULL DEFAULT false
);
CREATE TABLE estimate.rate_card_rate (
  rate_card_version text NOT NULL REFERENCES estimate.rate_card_version(rate_card_version),
  staffing_role     text NOT NULL,                    -- engine staffing vocabulary (distinct from gsim.role)
  bill_rate         numeric(10,2) NOT NULL CHECK (bill_rate >= 0),
  cost_rate         numeric(10,2) NOT NULL CHECK (cost_rate >= 0),
  PRIMARY KEY (rate_card_version, staffing_role)
);

CREATE TABLE estimate.estimate (
  estimate_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  estimate_name   text NOT NULL,
  client_name     text,
  owner_user_id   text NOT NULL,
  status          text NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT','SUBMITTED','APPROVED','ARCHIVED')),
  created_at      timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE estimate.estimate_revision (
  revision_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  estimate_id        uuid NOT NULL REFERENCES estimate.estimate(estimate_id),
  revision_no        integer NOT NULL CHECK (revision_no >= 1),
  status             text NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT','CALCULATED','SUBMITTED','APPROVED','SUPERSEDED','REJECTED')),
  -- deal settings (prototype: complexity/size/risk/newLogo/location)
  overall_complexity text NOT NULL DEFAULT 'Medium' CHECK (overall_complexity IN ('Low','Medium','High')),
  overall_size       text NOT NULL DEFAULT 'Medium' CHECK (overall_size IN ('Small','Medium','Large')),
  risk_level         text NOT NULL DEFAULT 'Medium' CHECK (risk_level IN ('Low','Medium','High')),   -- reference only (prototype)
  new_logo           boolean NOT NULL DEFAULT false,
  delivery_location  text NOT NULL DEFAULT 'Onshore' CHECK (delivery_location IN ('Onshore','Nearshore','Offshore')),
  capability_release_id integer REFERENCES capref.capability_release(release_id),  -- release in force when the revision was built
  rule_version       text REFERENCES estimate.calculation_rule_version(rule_version),
  rate_card_version  text REFERENCES estimate.rate_card_version(rate_card_version),
  created_by         text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  submitted_at timestamptz, approved_by text, approved_at timestamptz,
  UNIQUE (estimate_id, revision_no)
);

CREATE TABLE estimate.estimate_line (
  line_id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  revision_id         uuid NOT NULL REFERENCES estimate.estimate_revision(revision_id),
  line_no             integer NOT NULL,
  line_kind           text NOT NULL CHECK (line_kind IN ('GSIM','CUSTOM')),
  si_id               text REFERENCES gsim.scope_item(si_id),          -- NULL for CUSTOM until published
  -- SNAPSHOT of the 13 source fields at the time the line was added (never re-read from gsim)
  snap_platform       text NOT NULL, snap_group text NOT NULL, snap_template_name text NOT NULL,
  snap_description    text, snap_assumptions text, snap_estimating_factor text, snap_role text NOT NULL,
  snap_level_1_hours  numeric(8,2) NOT NULL, snap_level_2_hours numeric(8,2) NOT NULL, snap_level_3_hours numeric(8,2) NOT NULL,
  snap_scoping_guidance text, snap_scoping_questions text,
  snap_source_row_hash text,
  -- configuration
  selected_complexity smallint NOT NULL DEFAULT 2 CHECK (selected_complexity BETWEEN 1 AND 3),   -- 1=Level 1 Hours ... 3=Level 3 Hours
  quantity            numeric(10,2) NOT NULL DEFAULT 1 CHECK (quantity > 0),
  deal_assumptions    text,                                            -- editable copy; snap_assumptions keeps the source
  adjusted_hours      numeric(10,2) CHECK (adjusted_hours IS NULL OR adjusted_hours >= 0),
  adjustment_reason   text,
  resolved_hours      numeric(10,2),                                   -- [DERIVED] by calculate(): adjusted or tier x quantity (prototype lineHours)
  story_name          text,                                            -- SDW import column
  CONSTRAINT line_override_needs_reason CHECK (adjusted_hours IS NULL OR (adjustment_reason IS NOT NULL AND length(trim(adjustment_reason)) > 0)),
  CONSTRAINT line_gsim_needs_si CHECK (line_kind = 'CUSTOM' OR si_id IS NOT NULL),
  UNIQUE (revision_id, line_no)
);
-- Capability / offering attribution frozen when the line is added (a later bridge change never silently re-attributes)
CREATE TABLE estimate.estimate_line_capability_attribution (
  line_id uuid NOT NULL REFERENCES estimate.estimate_line(line_id) ON DELETE CASCADE,
  release_id integer NOT NULL, l1_key text NOT NULL, l1_name text NOT NULL, sub_cap_id text NOT NULL, sub_cap_name text NOT NULL, l3_id text NOT NULL,
  PRIMARY KEY (line_id, sub_cap_id, l3_id)
);
CREATE TABLE estimate.estimate_line_offering_attribution (
  line_id uuid NOT NULL REFERENCES estimate.estimate_line(line_id) ON DELETE CASCADE,
  release_id integer NOT NULL, offering_id text NOT NULL, offering_name text NOT NULL, is_primary boolean NOT NULL, mapping_basis text NOT NULL,
  PRIMARY KEY (line_id, offering_id)
);

CREATE TABLE estimate.calculation_run (
  run_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  revision_id    uuid NOT NULL REFERENCES estimate.estimate_revision(revision_id),
  rule_version   text NOT NULL REFERENCES estimate.calculation_rule_version(rule_version),
  rate_card_version text REFERENCES estimate.rate_card_version(rate_card_version),
  input_hash     text NOT NULL,                        -- sha256 of the validated input snapshot: reproducibility key
  status         text NOT NULL CHECK (status IN ('SUCCEEDED','FAILED','BLOCKED')),
  warnings       jsonb, errors jsonb,
  run_by         text NOT NULL, run_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE estimate.calculation_result (
  run_id           uuid PRIMARY KEY REFERENCES estimate.calculation_run(run_id),
  scope_hours      numeric(12,2) NOT NULL,             -- v1
  hours_by_role    jsonb NOT NULL,                     -- v1: {gsim role: hours}
  hours_by_platform jsonb NOT NULL,                    -- v1
  total_weeks      integer, sprints integer, phases jsonb,                 -- v2
  allocated_hours  numeric(12,2), revenue numeric(14,2), cost numeric(14,2), margin numeric(6,4)   -- v2
);
CREATE TABLE estimate.role_allocation (                -- v2 (engine); defined now so the seam is stable
  run_id uuid NOT NULL REFERENCES estimate.calculation_run(run_id) ON DELETE CASCADE,
  staffing_role text NOT NULL, platform_scope text NOT NULL, week_no integer NOT NULL CHECK (week_no >= 1), hours numeric(8,2) NOT NULL,
  PRIMARY KEY (run_id, staffing_role, platform_scope, week_no)
);
CREATE TABLE estimate.phase_allocation (               -- v2
  run_id uuid NOT NULL REFERENCES estimate.calculation_run(run_id) ON DELETE CASCADE,
  phase_name text NOT NULL, seq smallint NOT NULL, weeks integer NOT NULL,
  PRIMARY KEY (run_id, phase_name)
);

CREATE TABLE estimate.import_job (
  import_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  revision_id   uuid REFERENCES estimate.estimate_revision(revision_id),
  file_name     text NOT NULL, file_checksum text NOT NULL, storage_uri text NOT NULL,   -- gs://.../sdw-uploads/...
  sheet_name    text, status text NOT NULL CHECK (status IN ('PARSED','CONFIRMED','REJECTED','FAILED')),
  matched_count integer, unmatched_count integer,
  created_by    text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE estimate.import_row (
  import_id     uuid NOT NULL REFERENCES estimate.import_job(import_id) ON DELETE CASCADE,
  row_no        integer NOT NULL,
  raw_platform  text, raw_item text, raw_role text, raw_level text, raw_factor text, raw_quantity text, raw_hours text, raw_assumptions text, raw_story text,
  match_method  text CHECK (match_method IN ('PLATFORM_AND_NAME','NAME_ONLY','NONE')),   -- prototype parseSDW behaviour, made explicit
  matched_si_id text REFERENCES gsim.scope_item(si_id),
  override_detected boolean,
  PRIMARY KEY (import_id, row_no)
);
CREATE TABLE estimate.export_job (
  export_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  revision_id   uuid NOT NULL REFERENCES estimate.estimate_revision(revision_id),
  run_id        uuid REFERENCES estimate.calculation_run(run_id),
  format        text NOT NULL CHECK (format IN ('XLSX')),
  storage_uri   text, status text NOT NULL CHECK (status IN ('QUEUED','DONE','FAILED')),
  created_by    text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);

-- v1 calculation: deterministic resolved hours (prototype lineHours), no rates.
CREATE OR REPLACE FUNCTION estimate.line_resolved_hours(p_line estimate.estimate_line) RETURNS numeric LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN p_line.adjusted_hours IS NOT NULL THEN p_line.adjusted_hours
              ELSE (CASE p_line.selected_complexity WHEN 1 THEN p_line.snap_level_1_hours WHEN 2 THEN p_line.snap_level_2_hours ELSE p_line.snap_level_3_hours END) * p_line.quantity END;
$$;

-- =====================================================================================
-- govern — CUSTOM SCOPE ITEM CANDIDATES AND PUBLICATION
-- =====================================================================================
CREATE TABLE govern.scope_item_candidate (
  candidate_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  origin_line_id      uuid REFERENCES estimate.estimate_line(line_id),
  status              text NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT','SUBMITTED','IN_REVIEW','APPROVED','REJECTED','PUBLISHED')),
  -- user-supplied values for the 13 GSIM fields; blanks stay blank; AI never fills them
  platform_name       text NOT NULL REFERENCES gsim.platform(platform_name),
  group_name          text NOT NULL,
  template_name       text NOT NULL,
  description         text NOT NULL,
  assumptions         text, estimating_factor text, role_name text NOT NULL REFERENCES gsim.role(role_name),
  level_1_hours numeric(8,2) NOT NULL CHECK (level_1_hours >= 0), level_2_hours numeric(8,2) NOT NULL, level_3_hours numeric(8,2) NOT NULL,
  scoping_guidance text, scoping_questions text,
  is_new_group        boolean NOT NULL DEFAULT false,
  duplicate_natural_key boolean, possible_existing_si_id text,
  published_si_id     text REFERENCES gsim.scope_item(si_id),
  created_by text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (level_1_hours <= level_2_hours AND level_2_hours <= level_3_hours)
);
CREATE TABLE govern.candidate_group_l4_proposal (      -- only when is_new_group: proposed bridge rows for the new Group
  candidate_id uuid NOT NULL REFERENCES govern.scope_item_candidate(candidate_id) ON DELETE CASCADE,
  release_id integer NOT NULL, l4_key text NOT NULL, rationale text,
  PRIMARY KEY (candidate_id, l4_key), FOREIGN KEY (release_id, l4_key) REFERENCES capref.l4_feature(release_id, l4_key)
);
CREATE TABLE govern.candidate_review (
  review_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  candidate_id uuid NOT NULL REFERENCES govern.scope_item_candidate(candidate_id),
  reviewer text NOT NULL, decision text NOT NULL CHECK (decision IN ('APPROVE','REJECT','RETURN')), comment text, reviewed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE govern.publication_event (
  publication_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  candidate_id uuid NOT NULL REFERENCES govern.scope_item_candidate(candidate_id),
  si_id text NOT NULL REFERENCES gsim.scope_item(si_id),
  inherited_l4_rows integer NOT NULL, classified_no_capability boolean NOT NULL,
  published_by text NOT NULL, published_at timestamptz NOT NULL DEFAULT now()
);

-- Publication in ONE transaction: SI_ID, GSIM row, Group (if new) and its proposed bridge, inheritance, classification, audit.
CREATE OR REPLACE FUNCTION govern.publish_candidate(p_candidate_id uuid, p_actor text, p_snapshot_id bigint) RETURNS text
LANGUAGE plpgsql AS $$
DECLARE c govern.scope_item_candidate; v_si text; v_rows integer; v_rel integer; v_hash text;
BEGIN
  SELECT * INTO c FROM govern.scope_item_candidate WHERE candidate_id = p_candidate_id FOR UPDATE;
  IF c.status <> 'APPROVED' THEN RAISE EXCEPTION 'Candidate % is % — only APPROVED candidates publish', p_candidate_id, c.status; END IF;
  IF EXISTS (SELECT 1 FROM gsim.scope_item WHERE platform_name = c.platform_name AND group_name = c.group_name AND template_name = c.template_name) THEN
    RAISE EXCEPTION 'Natural key already exists: % / % / %', c.platform_name, c.group_name, c.template_name; END IF;
  SELECT release_id INTO v_rel FROM capref.capability_release WHERE is_current;
  INSERT INTO gsim.scope_item_group VALUES (c.platform_name, c.group_name) ON CONFLICT DO NOTHING;
  IF c.is_new_group THEN
    INSERT INTO mapping.group_l4_link (platform_name, group_name, release_id, l4_key, mapping_status, origin, evidence, proposed_by)
    SELECT c.platform_name, c.group_name, p.release_id, p.l4_key, 'PROPOSED', 'PUBLICATION', p.rationale, p_actor
      FROM govern.candidate_group_l4_proposal p WHERE p.candidate_id = p_candidate_id;
  END IF;
  v_si := gsim.next_si_id(c.platform_name);
  v_hash := encode(sha256(convert_to(concat_ws('|', v_si, c.platform_name, c.group_name, c.template_name, c.description, c.assumptions, c.estimating_factor, c.role_name,
                   c.level_1_hours, c.level_2_hours, c.level_3_hours, c.scoping_guidance, c.scoping_questions), 'UTF8')), 'hex');
  INSERT INTO gsim.scope_item (si_id, platform_name, group_name, template_name, description, assumptions, estimating_factor, role_name,
                               level_1_hours, level_2_hours, level_3_hours, scoping_guidance, scoping_questions, source_snapshot_id, source_row_hash)
  VALUES (v_si, c.platform_name, c.group_name, c.template_name, c.description, c.assumptions, c.estimating_factor, c.role_name,
          c.level_1_hours, c.level_2_hours, c.level_3_hours, c.scoping_guidance, c.scoping_questions, p_snapshot_id, v_hash);
  -- seamless inheritance: count the APPROVED Group bridge rows the new item now carries (no per-item rows needed)
  SELECT count(*) INTO v_rows FROM mapping.group_l4_link WHERE platform_name = c.platform_name AND group_name = c.group_name AND release_id = v_rel AND mapping_status = 'APPROVED';
  IF v_rows = 0 THEN
    INSERT INTO mapping.scope_item_classification (si_id, domain, classification, rationale, mapping_status, origin, proposed_by)
    VALUES (v_si, 'CAPABILITY', 'NO_CAPABILITY_LINK', 'Group has no approved L4 bridge at publication', 'PROPOSED', 'PUBLICATION', p_actor);
  END IF;
  UPDATE govern.scope_item_candidate SET status = 'PUBLISHED', published_si_id = v_si WHERE candidate_id = p_candidate_id;
  UPDATE estimate.estimate_line SET si_id = v_si WHERE line_id = c.origin_line_id;   -- link the originating line; its snapshot is untouched
  INSERT INTO govern.publication_event (candidate_id, si_id, inherited_l4_rows, classified_no_capability, published_by) VALUES (p_candidate_id, v_si, v_rows, v_rows = 0, p_actor);
  INSERT INTO audit.audit_event (actor, action, entity, entity_id, detail) VALUES (p_actor, 'PUBLISH_SCOPE_ITEM', 'gsim.scope_item', v_si, jsonb_build_object('candidate', p_candidate_id, 'inherited_l4_rows', v_rows));
  RETURN v_si;
END $$;

-- =====================================================================================
-- auth / audit
-- =====================================================================================
CREATE TABLE auth.app_role (role_code text PRIMARY KEY, description text NOT NULL);
INSERT INTO auth.app_role VALUES ('ESTIMATOR','Builds estimates'),('GSIM_STEWARD','Owns GSIM content and candidates'),('CAPABILITY_MAPPING_REVIEWER','Approves Platform/Group bridges'),
 ('OFFERING_MAPPING_REVIEWER','Approves offering exceptions and classifications'),('ESTIMATE_APPROVER','Approves estimate revisions'),('MARGIN_VIEWER','Views cost/margin (v2)'),
 ('ADMIN','Administers access, sync and configuration'),('AUDITOR','Read-only audit access');
CREATE TABLE auth.app_user (user_id text PRIMARY KEY, email text NOT NULL UNIQUE CHECK (email ~* '@zennify\.com$'), display_name text, is_active boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE auth.user_role (user_id text NOT NULL REFERENCES auth.app_user(user_id), role_code text NOT NULL REFERENCES auth.app_role(role_code), granted_by text NOT NULL, granted_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (user_id, role_code));
CREATE TABLE audit.audit_event (
  event_id bigserial PRIMARY KEY, occurred_at timestamptz NOT NULL DEFAULT now(), actor text NOT NULL, action text NOT NULL,
  entity text NOT NULL, entity_id text NOT NULL, detail jsonb
);
CREATE INDEX audit_event_entity_idx ON audit.audit_event (entity, entity_id);

-- =====================================================================================
-- dq — DATA-QUALITY VIEWS (blanks are reported, never filled)
-- =====================================================================================
CREATE OR REPLACE VIEW dq.v_blank_estimating_factor AS SELECT si_id, platform_name, group_name, template_name FROM gsim.scope_item WHERE estimating_factor IS NULL;
CREATE OR REPLACE VIEW dq.v_si_prefix_platform_mismatch AS
  SELECT s.si_id, s.platform_name, p.platform_abbr FROM gsim.scope_item s JOIN gsim.platform p ON p.platform_name = s.platform_name WHERE split_part(s.si_id,'-',2) <> p.platform_abbr;
CREATE OR REPLACE VIEW dq.v_platforms_without_l3 AS
  SELECT p.platform_name FROM gsim.platform p WHERE NOT EXISTS (SELECT 1 FROM mapping.platform_l3_link b JOIN capref.capability_release r ON r.release_id=b.release_id AND r.is_current WHERE b.platform_name=p.platform_name AND b.mapping_status='APPROVED');
CREATE OR REPLACE VIEW dq.v_groups_without_l4 AS
  SELECT g.platform_name, g.group_name, (SELECT count(*) FROM gsim.scope_item s WHERE s.platform_name=g.platform_name AND s.group_name=g.group_name) AS items
    FROM gsim.scope_item_group g WHERE NOT EXISTS (SELECT 1 FROM mapping.group_l4_link b JOIN capref.capability_release r ON r.release_id=b.release_id AND r.is_current WHERE b.platform_name=g.platform_name AND b.group_name=g.group_name AND b.mapping_status='APPROVED');
CREATE OR REPLACE VIEW dq.v_items_without_capability AS
  SELECT s.si_id, s.platform_name, s.group_name, s.template_name FROM gsim.scope_item s
   WHERE s.lifecycle_status='PUBLISHED' AND NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_capability c JOIN capref.capability_release r ON r.release_id=c.release_id AND r.is_current WHERE c.si_id=s.si_id)
     AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification k WHERE k.si_id=s.si_id AND k.domain='CAPABILITY' AND k.mapping_status='APPROVED');
CREATE OR REPLACE VIEW dq.v_items_without_offering AS
  SELECT s.si_id, s.platform_name, s.group_name, s.template_name FROM gsim.scope_item s
   WHERE s.lifecycle_status='PUBLISHED' AND NOT EXISTS (SELECT 1 FROM mapping.v_scope_item_offering o JOIN capref.capability_release r ON r.release_id=o.release_id AND r.is_current WHERE o.si_id=s.si_id)
     AND NOT EXISTS (SELECT 1 FROM mapping.scope_item_classification k WHERE k.si_id=s.si_id AND k.domain IN ('CAPABILITY','OFFERING') AND k.mapping_status='APPROVED');
CREATE OR REPLACE VIEW dq.v_pending_review AS
  SELECT 'PLATFORM_L3' AS kind, platform_name AS subject, mapping_status, origin, proposed_at FROM mapping.platform_l3_link WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE')
  UNION ALL SELECT 'GROUP_L4', platform_name||' / '||group_name, mapping_status, origin, proposed_at FROM mapping.group_l4_link WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE')
  UNION ALL SELECT 'ITEM_FEATURE', si_id, mapping_status, origin, proposed_at FROM mapping.scope_item_feature_link WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE')
  UNION ALL SELECT 'CLASSIFICATION', si_id||' / '||domain, mapping_status, origin, proposed_at FROM mapping.scope_item_classification WHERE mapping_status IN ('PROPOSED','IN_REVIEW','STALE');
CREATE OR REPLACE VIEW dq.v_l4_duplicate_triples AS SELECT release_id, sub_cap_id, l3_id, feature_name, count(*) AS rows FROM capref.l4_feature GROUP BY 1,2,3,4 HAVING count(*) > 1;
CREATE OR REPLACE VIEW dq.v_failed_sync_runs AS
  SELECT 'CAPABILITY' AS kind, sync_run_id, started_at, status FROM capref.capability_sync_run WHERE status IN ('FAILED','ROLLED_BACK')
  UNION ALL SELECT 'OFFERING', sync_run_id, started_at, status FROM offref.offering_sync_run WHERE status IN ('FAILED','ROLLED_BACK');

-- =====================================================================================
-- insight — ESTIMATE HISTORY, COLLECTIVE DATASET AND INTELLIGENCE SEAM
-- Estimates are owned per user (estimate.owner_user_id) but stored in ONE collective store.
-- Every saved line already carries its 13-field snapshot, tier, quantity, override and attribution,
-- so a line is a self-describing training record. This schema adds the append-only history,
-- the versioned dataset snapshots and the suggestion/feedback loop. It never writes to gsim.
-- =====================================================================================
CREATE SCHEMA IF NOT EXISTS insight;

-- Append-only event log of estimate changes (the "over time" dimension).
CREATE TABLE insight.estimate_event (
  event_id       bigserial PRIMARY KEY,
  occurred_at    timestamptz NOT NULL DEFAULT now(),
  actor_user_id  text NOT NULL,                       -- owner of the estimate (per-user)
  estimate_id    uuid NOT NULL,
  revision_id    uuid,
  line_id        uuid,
  event_type     text NOT NULL CHECK (event_type IN ('ESTIMATE_CREATED','REVISION_CREATED','LINE_ADDED','LINE_TIER_CHANGED','LINE_QTY_CHANGED',
                                                     'LINE_OVERRIDDEN','LINE_REMOVED','SETTINGS_CHANGED','CALCULATED','SUBMITTED','APPROVED','ARCHIVED','OUTCOME_RECORDED')),
  si_id          text,                                -- present for line events (NULL for custom lines until published)
  before_value   jsonb, after_value jsonb             -- the changed fields only
);
CREATE INDEX estimate_event_si_idx ON insight.estimate_event (si_id, occurred_at);
CREATE INDEX estimate_event_est_idx ON insight.estimate_event (estimate_id, occurred_at);

-- Commercial outcome of an estimate, recorded later by the Estimate Approver (reserved; label for supervised learning).
CREATE TABLE insight.estimate_outcome (
  estimate_id     uuid PRIMARY KEY REFERENCES estimate.estimate(estimate_id),
  outcome         text NOT NULL CHECK (outcome IN ('WON','LOST','WITHDRAWN','UNKNOWN')),
  outcome_at      date,
  delivered_hours numeric(12,2) CHECK (delivered_hours IS NULL OR delivered_hours >= 0),   -- actuals, when available
  recorded_by     text NOT NULL, recorded_at timestamptz NOT NULL DEFAULT now(),
  notes           text
);

-- Versioned dataset snapshots: an immutable extract of the collective store at a point in time.
CREATE TABLE insight.dataset_snapshot (
  snapshot_id     bigserial PRIMARY KEY,
  taken_at        timestamptz NOT NULL DEFAULT now(),
  taken_by        text NOT NULL,
  scope           text NOT NULL CHECK (scope IN ('LINES','EVENTS','FULL')),
  filter_note     text,                               -- e.g. 'approved revisions only'
  row_count       integer NOT NULL,
  gsim_snapshot_id bigint REFERENCES gsim.source_snapshot(source_snapshot_id),   -- GSIM version the rows were priced against
  capability_release_id integer REFERENCES capref.capability_release(release_id),
  storage_uri     text NOT NULL,                      -- gs://{env}-estimator-datasets/{snapshot_id}/...
  checksum        text NOT NULL,
  pseudonymised   boolean NOT NULL DEFAULT true        -- user identities replaced by stable hashes
);

-- Per-item usage statistics, refreshed by job (never edited). Feeds the pattern layer and the GSIM Steward.
CREATE TABLE insight.scope_item_usage_stats (
  si_id                 text NOT NULL REFERENCES gsim.scope_item(si_id),
  computed_at           timestamptz NOT NULL,
  window_days           integer NOT NULL,             -- 90 / 365 / all
  estimates_using       integer NOT NULL,
  distinct_owners       integer NOT NULL,
  tier_1_share          numeric(5,4), tier_2_share numeric(5,4), tier_3_share numeric(5,4),
  quantity_p50          numeric(10,2), quantity_p90 numeric(10,2),
  override_rate         numeric(5,4),                 -- share of lines with adjusted hours
  override_ratio_p50    numeric(8,4),                 -- adjusted / (tier hours x qty), median
  hours_drift_flag      boolean NOT NULL DEFAULT false,   -- consistent override direction -> candidate for GSIM hours review
  PRIMARY KEY (si_id, window_days, computed_at)
);

-- Co-scoping: how often two items appear in the same revision (basket patterns).
CREATE TABLE insight.scope_item_cooccurrence (
  si_id_a text NOT NULL, si_id_b text NOT NULL, window_days integer NOT NULL, computed_at timestamptz NOT NULL,
  revisions_together integer NOT NULL, lift numeric(8,4),
  PRIMARY KEY (si_id_a, si_id_b, window_days, computed_at), CHECK (si_id_a < si_id_b)
);

-- Pattern-change detection: when a GSIM change or a shift in selections alters an item's pattern.
CREATE TABLE insight.pattern_change (
  change_id     bigserial PRIMARY KEY,
  detected_at   timestamptz NOT NULL DEFAULT now(),
  si_id         text REFERENCES gsim.scope_item(si_id),
  change_type   text NOT NULL CHECK (change_type IN ('GSIM_HOURS_CHANGED','GSIM_ITEM_ADDED','GSIM_ITEM_RETIRED','TIER_SHIFT','QUANTITY_SHIFT','OVERRIDE_TREND','COOCCURRENCE_SHIFT')),
  evidence      jsonb NOT NULL,
  status        text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','REVIEWED','DISMISSED')),
  reviewed_by   text, reviewed_at timestamptz
);

-- Intelligence seam: model registry, suggestions shown to users, and their feedback (labels).
CREATE TABLE insight.model_version (
  model_version   text PRIMARY KEY,                   -- e.g. 'tier-suggest-2027.03'
  purpose         text NOT NULL CHECK (purpose IN ('TIER','QUANTITY','OVERRIDE_RISK','COSCOPE','TOTAL_HOURS')),
  trained_on_snapshot_id bigint REFERENCES insight.dataset_snapshot(snapshot_id),
  metrics         jsonb, is_active boolean NOT NULL DEFAULT false,
  registered_at   timestamptz NOT NULL DEFAULT now(), registered_by text NOT NULL
);
CREATE TABLE insight.suggestion (
  suggestion_id   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  model_version   text NOT NULL REFERENCES insight.model_version(model_version),
  revision_id     uuid NOT NULL, line_id uuid, si_id text,
  purpose         text NOT NULL, suggested_value jsonb NOT NULL, confidence numeric(5,4),
  shown_at        timestamptz NOT NULL DEFAULT now(), shown_to text NOT NULL
);
CREATE TABLE insight.suggestion_feedback (
  suggestion_id   uuid PRIMARY KEY REFERENCES insight.suggestion(suggestion_id),
  decision        text NOT NULL CHECK (decision IN ('ACCEPTED','MODIFIED','REJECTED','IGNORED')),
  final_value     jsonb, decided_at timestamptz NOT NULL DEFAULT now()
);

-- The training view: one row per saved line, self-describing, pseudonymised owner, joined to outcome when known.
CREATE OR REPLACE VIEW insight.v_training_line AS
SELECT l.line_id, r.revision_id, e.estimate_id, r.revision_no, r.status AS revision_status,
       encode(sha256(convert_to(e.owner_user_id,'UTF8')),'hex') AS owner_hash,        -- per-user origin, pseudonymised
       e.client_name IS NOT NULL AS has_client, r.created_at AS revision_created_at,
       l.line_kind, l.si_id, l.snap_platform, l.snap_group, l.snap_template_name, l.snap_role, l.snap_estimating_factor,
       l.snap_level_1_hours, l.snap_level_2_hours, l.snap_level_3_hours,
       l.selected_complexity, l.quantity, l.adjusted_hours, (l.adjusted_hours IS NOT NULL) AS overridden, l.adjustment_reason IS NOT NULL AS has_reason,
       estimate.line_resolved_hours(l) AS resolved_hours,
       r.overall_complexity, r.overall_size, r.risk_level, r.new_logo, r.delivery_location,
       r.capability_release_id, r.rule_version,
       (SELECT array_agg(DISTINCT a.sub_cap_id) FROM estimate.estimate_line_capability_attribution a WHERE a.line_id = l.line_id) AS sub_cap_ids,
       (SELECT array_agg(DISTINCT a.offering_id) FROM estimate.estimate_line_offering_attribution a WHERE a.line_id = l.line_id) AS offering_ids,
       (SELECT count(*) FROM estimate.estimate_line x WHERE x.revision_id = r.revision_id) AS lines_in_revision,
       o.outcome, o.delivered_hours
  FROM estimate.estimate_line l
  JOIN estimate.estimate_revision r ON r.revision_id = l.revision_id
  JOIN estimate.estimate e ON e.estimate_id = r.estimate_id
  LEFT JOIN insight.estimate_outcome o ON o.estimate_id = e.estimate_id;
