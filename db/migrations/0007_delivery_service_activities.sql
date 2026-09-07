-- =====================================================================================
-- 0007 — Delivery and service activities are what they are, and say so
--
-- Product owner's decision, 2026-08-27: an item with no capability link is a
-- delivery or service activity. It is not obliged to reach a capability or a
-- Productised Offering, and when someone filters the capability rail it must
-- say "Delivery / Service" rather than disappear or, worse, appear under
-- capabilities it does not deliver.
--
-- WHAT WAS WRONG. Migration 0004 built the suppression a service activity
-- needs: v_scope_item_feature and v_scope_item_offering both drop an item whose
-- CAPABILITY classification is APPROVED 'SERVICE_ACTIVITY'. The seed, written
-- before that vocabulary existed, records the same evidence (the prototype's
-- svc=1 flag) as 'NO_CAPABILITY_LINK' — so the suppression never fired. Fifteen
-- delivery activities inherited their Group's whole bridge: seven of them nine
-- sub-capabilities across five or six L1 capabilities, and 86 Productised
-- Offering rows between them, 8.2 each. "Executive Readout" came back beside
-- the capabilities it was written to deliver.
--
-- WHAT THIS DOES. seed/load_backend.py now writes SERVICE_ACTIVITY on a fresh
-- database. This migration corrects a database that was already seeded, and
-- adds the register and the filter the interface needs to name these items
-- rather than hide them. No DDL in handoff/database/schema.sql changes.
-- =====================================================================================

-- 1. Correct the classification already recorded. The evidence is unchanged —
--    the rationale still names the prototype's svc=1 flag — and only the code
--    it was filed under moves to the vocabulary that now exists. Idempotent.
UPDATE mapping.scope_item_classification
   SET classification = 'SERVICE_ACTIVITY'
 WHERE domain = 'CAPABILITY'
   AND classification = 'NO_CAPABILITY_LINK'
   AND rationale LIKE 'Prototype svc=1%';

-- 2. The register: what these items are, in one place, whatever route reads it.
--    A classification that is still PROPOSED is shown as proposed rather than
--    hidden, because a reviewer has to be able to see what is waiting for them.
CREATE OR REPLACE VIEW mapping.v_delivery_service_item AS
SELECT s.si_id, s.platform_name, s.group_name, s.template_name, s.role_name,
       k.classification, k.rationale, k.mapping_status, k.origin,
       k.reviewed_by, k.reviewed_at
  FROM gsim.scope_item s
  JOIN mapping.scope_item_classification k
    ON k.si_id = s.si_id AND k.domain = 'CAPABILITY' AND k.classification = 'SERVICE_ACTIVITY'
 WHERE s.lifecycle_status = 'PUBLISHED';

COMMENT ON VIEW mapping.v_delivery_service_item IS
  'Scope Items sold as delivery or service work. They carry hours and belong in an estimate; they carry no capability binding and no Productised Offering, and the capability rail names them rather than dropping them.';

-- 3. The filter, in the shape the other three rails already use, so the
--    interface reaches it exactly as it reaches Platform, Capability and
--    Offering. Only an APPROVED classification filters — the same rule that
--    governs every other row in mapping.
CREATE OR REPLACE FUNCTION mapping.filter_delivery_service()
RETURNS TABLE (si_id text) LANGUAGE sql STABLE AS $$
  SELECT DISTINCT d.si_id FROM mapping.v_delivery_service_item d
   WHERE d.mapping_status = 'APPROVED';
$$;

COMMENT ON FUNCTION mapping.filter_delivery_service() IS
  'The fourth thing you can filter the catalogue by: work that is delivered rather than built.';
