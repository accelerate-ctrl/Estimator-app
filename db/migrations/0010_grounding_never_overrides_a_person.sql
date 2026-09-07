-- 0010 — re-asserting the grounding must never overturn a person's decision
--        (PLAN.md §16, S16).
--
-- Two things are being fixed together, and they only make sense together.
--
-- THE PROBLEM. mapping.ground_provenance() demotes an APPROVED Platform bridge
-- the catalogue cannot corroborate back to IN_REVIEW. It runs when migration
-- 0008 is applied and in the Makefile's seed target — and nowhere else. So on a
-- deployed database the demotion happens once and never again, while
-- infra/scripts/approve_seeded_bridges.sh approved every PROPOSED bridge in one
-- unconditional statement. A bulk approval after the migration therefore put
-- the unverifiable bridges back to APPROVED with nothing left to demote them.
-- That is the state Development was found in on 2026-09-07: fourteen bridges
-- whose only provenance is the prototype, approved, with forty Scope Items
-- reaching their Productised Offerings through them. The approval script is
-- fixed separately; the deploy pipeline now re-asserts the rule, so it cannot
-- silently come back a third time.
--
-- WHY THAT IS NOT SAFE AS 0008 WROTE IT. Re-running the demotion on every
-- deploy would overturn a steward's own decision. Capability Mapping Review
-- sets mapping_status and reviewed_by; it does NOT write a rationale. So a
-- steward who looks at one of these bridges, judges the catalogue's silence
-- acceptable, and approves it, leaves behind nothing the function can see —
-- and the very next deploy would quietly demote it again. A deploy may assert
-- a rule about seeded data. It may never overrule a person.
--
-- THE DISTINCTION THE DATABASE ALREADY HOLDS. Every decision made through the
-- application writes audit.audit_event (PLATFORM_LINK_APPROVE / _REJECT, entity
-- 'mapping.platform_l3_link', entity_id '<platform>/<l3_id>'). The bulk psql
-- script writes none. So "a person has decided this" is exactly "the audit
-- ledger has an entry for it", which is what the demotion now honours. It is
-- the same principle the rationale rewrite has always used — a reviewer's own
-- words are never overwritten — extended to the status.
--
-- Everything else in the function is migration 0008's body unchanged. No DDL in
-- handoff/database/schema.sql is edited, and no data row is written by this
-- migration itself: it redefines a function. What it changes is what happens
-- the next time that function is called.

CREATE OR REPLACE FUNCTION mapping.ground_provenance() RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE v_platform integer; v_demoted integer; v_group integer; v_item integer; v_class integer;
BEGIN
  -- Platform -> L3: rationale computed from the verification view. Only rows
  -- still carrying the seeded text are rewritten, so a reviewer's own words and
  -- a synchronisation's carry-forward note are never overwritten.
  WITH grounded AS (
    SELECT v.platform_name, v.release_id, v.l3_id,
           CASE v.grounding
             WHEN 'NAME' THEN
               'Catalogue: L3 ''' || v.l3_platform_name || ''' (' || v.l3_id || ') names this Platform.'
             WHEN 'STRUCTURE' THEN
               'Catalogue structure: ' || v.witnessing_l4_rows || ' Group-bridge row(s) across ' ||
               v.witnessing_groups || ' Group(s) of this Platform use L4 features under L3 ''' ||
               v.l3_platform_name || ''' (' || v.l3_id || ').'
             ELSE
               'Needs review: the catalogue records no name correspondence between this Platform and L3 ''' ||
               v.l3_platform_name || ''' (' || v.l3_id || '), and no Group of this Platform uses an L4 under it. ' ||
               'The seeded pairing could not be verified against the catalogue.'
           END AS new_rationale,
           v.grounding
      FROM mapping.v_platform_bridge_verification v),
  upd AS (
    UPDATE mapping.platform_l3_link b
       SET rationale = g.new_rationale
      FROM grounded g
     WHERE b.platform_name = g.platform_name AND b.release_id = g.release_id AND b.l3_id = g.l3_id
       AND (b.rationale = 'Prototype DATA.xwalk' OR b.rationale LIKE 'Catalogue:%'
            OR b.rationale LIKE 'Catalogue structure:%' OR b.rationale LIKE 'Needs review:%')
    RETURNING 1)
  SELECT count(*) INTO v_platform FROM upd;

  -- A bridge nothing in the data supports does not stay silently approved: it
  -- returns to the review queue. Guarded three times now — the grounding must be
  -- UNVERIFIED, no group row of any status may sit under the L3 (so an approved
  -- or proposed Group can never be orphaned by the demotion), AND no decision on
  -- this bridge may have been recorded in the audit ledger. The third guard is
  -- what makes this safe to run on every deploy: a bulk seed approval leaves no
  -- audit trail and is re-asserted, while a steward's decision in Capability
  -- Mapping Review leaves one and is left alone.
  WITH demote AS (
    UPDATE mapping.platform_l3_link b
       SET mapping_status = 'IN_REVIEW'
      FROM mapping.v_platform_bridge_verification v
     WHERE b.platform_name = v.platform_name AND b.release_id = v.release_id AND b.l3_id = v.l3_id
       AND b.mapping_status = 'APPROVED'
       AND v.grounding = 'UNVERIFIED'
       AND v.witnessing_l4_rows = 0
       AND NOT EXISTS (SELECT 1 FROM audit.audit_event a
                        WHERE a.entity = 'mapping.platform_l3_link'
                          AND a.entity_id = b.platform_name || '/' || b.l3_id
                          AND a.action LIKE 'PLATFORM_LINK\_%')
    RETURNING 1)
  SELECT count(*) INTO v_demoted FROM demote;

  -- Group -> L4: the witness item ids are GSIM facts and stay; the catalogue
  -- contributes what the L4 actually is.
  WITH upd AS (
    UPDATE mapping.group_l4_link g
       SET evidence = 'Catalogue: L4 ''' || l4.feature_name || ''' — sub-capability ' || l4.sub_cap_id ||
                      ' ''' || l2.sub_cap_name || ''' under L3 ''' || l3.platform_name || ''' (' || l4.l3_id ||
                      '). Named by item(s) ' || regexp_replace(g.evidence, '^witnessed by ', '') || '.'
      FROM capref.l4_feature l4
      JOIN capref.l2_subcapability l2 ON l2.release_id = l4.release_id AND l2.sub_cap_id = l4.sub_cap_id
      JOIN capref.l3_platform l3 ON l3.release_id = l4.release_id AND l3.l3_id = l4.l3_id
     WHERE l4.release_id = g.release_id AND l4.l4_key = g.l4_key
       AND g.evidence ~ '^witnessed by SI-'
    RETURNING 1)
  SELECT count(*) INTO v_group FROM upd;

  -- Item narrowing: same catalogue description, anchored to the item's own
  -- Group bridge (the trigger already guarantees it sits inside it).
  WITH upd AS (
    UPDATE mapping.scope_item_feature_link f
       SET rationale = 'Catalogue: narrowed to L4 ''' || l4.feature_name || ''' (sub-capability ' ||
                       l4.sub_cap_id || ', L3 ' || l4.l3_id || ') within the item''s own Group bridge.'
      FROM capref.l4_feature l4
     WHERE l4.release_id = f.release_id AND l4.l4_key = f.l4_key
       AND f.rationale = 'Prototype item-level witness (evidence for narrowing)'
    RETURNING 1)
  SELECT count(*) INTO v_item FROM upd;

  -- Delivery/service classifications: the decision and the item's own facts.
  WITH upd AS (
    UPDATE mapping.scope_item_classification k
       SET rationale = 'Delivery/service activity — no capability binding required (product owner decision, ' ||
                       '2026-08-27). Role ''' || s.role_name || ''', Group ''' || s.platform_name || ' / ' ||
                       s.group_name || '''.'
      FROM gsim.scope_item s
     WHERE s.si_id = k.si_id AND k.domain = 'CAPABILITY'
       AND k.rationale LIKE 'Prototype svc=1%'
    RETURNING 1)
  SELECT count(*) INTO v_class FROM upd;

  RETURN jsonb_build_object('platform_rationales', v_platform, 'platform_demoted', v_demoted,
                            'group_evidence', v_group, 'item_narrowing', v_item,
                            'classifications', v_class);
END $$;

-- Applied here as well as defined: a database that already carries the fourteen
-- re-approved bridges is corrected the moment this migration lands, and any
-- bridge a person has decided on is left exactly as they left it.
SELECT mapping.ground_provenance();
