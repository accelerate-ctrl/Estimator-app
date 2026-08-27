-- Stage D: reviewing the seeded linkage, Group by Group (PLAN.md §9.6).
--
-- The bulk approval stays — it is how 889 rows reach a rail at all, and
-- infra/scripts/approve_seeded_bridges.sh refuses to run it unless its three
-- review queries come back clean. What the bulk pass cannot do is *look* at
-- anything: it approves what the prototype's evidence proposed, in one act, for
-- every Group at once.
--
-- This table is the record of the other thing — a named person opening one
-- Group, reading the catalogue evidence beside each row, and saying either "this
-- is right" or "this is right now that I have corrected it". It is deliberately
-- not derivable from reviewed_by on the linkage rows, because the bulk pass
-- stamps those; a Group is reviewed only when someone says so about the Group.
--
-- Per release: a new Capability Catalogue release restates the evidence, so the
-- verdict is about (Platform, Group, release) and a Group falls back into the
-- worklist when the catalogue moves under it.
--
-- Registered in PLAN.md §9.3 as S11. No DDL in handoff/database/schema.sql is
-- edited.

CREATE TABLE IF NOT EXISTS mapping.group_review (
  platform_name text NOT NULL,
  group_name    text NOT NULL,
  release_id    integer NOT NULL REFERENCES capref.capability_release(release_id),
  verdict       text NOT NULL CHECK (verdict IN ('CONFIRMED', 'CORRECTED')),
  note          text,
  reviewed_by   text NOT NULL,
  reviewed_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (platform_name, group_name, release_id),
  FOREIGN KEY (platform_name, group_name) REFERENCES gsim.scope_item_group(platform_name, group_name)
);

COMMENT ON TABLE mapping.group_review IS
  'One row per Group per catalogue release: a named person looked at this Group''s linkage and said so. CONFIRMED = the seeded evidence was right; CORRECTED = it was not, and they changed it before saying so.';

-- The worklist, and the answer to "has every Group been looked at once?" — the
-- Stage D acceptance criterion. A Group with no linkage at all still appears:
-- an unbridged Group is exactly the kind of thing a reviewer should see.
CREATE OR REPLACE VIEW dq.v_groups_awaiting_review AS
SELECT g.platform_name, g.group_name, r.release_id,
       count(DISTINCT s.si_id) AS items,
       count(DISTINCT l.l4_key) FILTER (WHERE l.mapping_status = 'APPROVED') AS approved_l4_rows,
       count(DISTINCT l.l4_key) FILTER (WHERE l.mapping_status <> 'APPROVED') AS undecided_l4_rows
  FROM gsim.scope_item_group g
  CROSS JOIN (SELECT release_id FROM capref.capability_release WHERE is_current) r
  LEFT JOIN gsim.scope_item s
    ON s.platform_name = g.platform_name AND s.group_name = g.group_name AND s.lifecycle_status = 'PUBLISHED'
  LEFT JOIN mapping.group_l4_link l
    ON l.platform_name = g.platform_name AND l.group_name = g.group_name AND l.release_id = r.release_id
 WHERE NOT EXISTS (SELECT 1 FROM mapping.group_review v
                    WHERE v.platform_name = g.platform_name AND v.group_name = g.group_name
                      AND v.release_id = r.release_id)
 GROUP BY g.platform_name, g.group_name, r.release_id;

DO $grants$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_app') THEN
    GRANT SELECT, INSERT, UPDATE, DELETE ON mapping.group_review TO estimator_app;
    GRANT SELECT ON dq.v_groups_awaiting_review TO estimator_app;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_readonly') THEN
    GRANT SELECT ON mapping.group_review, dq.v_groups_awaiting_review TO estimator_readonly;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'estimator_sync') THEN
    GRANT SELECT ON mapping.group_review, dq.v_groups_awaiting_review TO estimator_sync;
  END IF;
END $grants$;
