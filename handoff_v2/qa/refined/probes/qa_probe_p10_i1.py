"""QA probe (P10 review, item 7): the to_confirm lookup of gates.to_confirm on a large event log. Everything is rolled back by the conn fixture."""
import time
from conftest import TESTER, make_estimate
from refined_estimates import PLATFORM, add_line
from app.modules import gates

def test_i1_lookup(client, conn):
    est, rev = make_estimate(client, name="I1", headers=TESTER)
    for i in range(2): add_line(client, rev, f"Item {i}", "Developer", 100, platform=PLATFORM, headers=TESTER)
    lines = [r["line_id"] for r in conn.execute("SELECT line_id FROM estimate.estimate_line WHERE revision_id = %s", (rev,)).fetchall()]
    for l in lines:
        conn.execute("INSERT INTO insight.estimate_event (actor_user_id, estimate_id, revision_id, line_id, event_type, after_value) VALUES ('qa', %s, %s, %s, 'LINE_ADDED', '{\"to_confirm\": [\"level\", \"quantity\"]}')", (est, rev, l))
    def timed(label):
        t = time.perf_counter(); out = gates.to_confirm(conn, revision_id=rev); ms = (time.perf_counter() - t) * 1000
        n = conn.execute("SELECT count(*) AS n FROM insight.estimate_event").fetchone()["n"]
        own = conn.execute("SELECT count(*) AS n FROM insight.estimate_event WHERE estimate_id = %s", (est,)).fetchone()["n"]
        print(f"\n{label}: {n} events in the log, {own} of this estimate: to_confirm {ms:.1f} ms -> {len(out)} lines")
    timed("small log")
    conn.execute("""INSERT INTO insight.estimate_event (actor_user_id, estimate_id, line_id, event_type, after_value)
                    SELECT 'qa', md5((g % 3000)::text)::uuid, md5(g::text)::uuid, 'LINE_ADDED', '{"x": 1}' FROM generate_series(1, 300000) g""")
    conn.execute("ANALYZE insight.estimate_event")
    timed("300k events of 3,000 other estimates")
    plan = conn.execute("""EXPLAIN (ANALYZE, COSTS OFF, TIMING OFF) SELECT l.line_id FROM estimate.estimate_line l JOIN estimate.estimate_revision rv ON rv.revision_id = l.revision_id
        JOIN LATERAL (SELECT e.event_id FROM insight.estimate_event e WHERE e.estimate_id = rv.estimate_id AND e.line_id = l.line_id AND e.event_type = 'LINE_ADDED' AND e.after_value ? 'to_confirm' ORDER BY e.event_id DESC LIMIT 1) a ON true
        WHERE l.revision_id = %s""", (rev,)).fetchall()
    print("\n".join(list(r.values())[0] for r in plan))
    # one estimate with a long history of its own
    conn.execute("""INSERT INTO insight.estimate_event (actor_user_id, estimate_id, line_id, event_type, after_value)
                    SELECT 'qa', %s, md5(g::text)::uuid, 'LINE_QTY_CHANGED', '{"x": 1}' FROM generate_series(1, 20000) g""", (est,))
    conn.execute("ANALYZE insight.estimate_event")
    timed("plus 20,000 events of this estimate")
    t = time.perf_counter(); r = client.get(f"/api/revisions/{rev}", headers=TESTER); print(f"GET revision: {(time.perf_counter() - t) * 1000:.0f} ms, status {r.status_code}")
