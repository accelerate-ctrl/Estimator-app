-- Version 1 correction S8, part 1 of 2 (PLAN.md §9.3).
--
-- The catalogue maps an offering to Scope Items two ways, and only one was
-- read. Tab 12 maps the offering to sub-capabilities; Tab 10 declares, per
-- offering, the L3 platforms it is delivered on (L3_Platforms_Used) — 173
-- declarations over 64 platforms. Ignoring the second left items sitting on a
-- bridged Platform with no offering at all, which is why capabilities appeared
-- to have none.
--
-- The two new labels name that second path. They are added in their own
-- migration because PostgreSQL will not let a new enum label be used in the
-- same transaction that adds it.
ALTER TYPE mapping.offering_basis    ADD VALUE IF NOT EXISTS 'CATALOGUE_L3';
ALTER TYPE mapping.alignment_status  ADD VALUE IF NOT EXISTS 'PLATFORM_DECLARED';
