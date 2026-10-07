"""Every table the API writes, and every function it calls, is granted to the
application role — checked mechanically against the database, because the test
suite connects as a superuser and could not see the scout's refused SET ROLE
(PLAN.md §39, §41 J6). The scan parses the application's SQL for INSERT / UPDATE
/ DELETE targets and schema-qualified function calls and asks the catalogue
whether estimator_app holds the privilege.
"""
import pathlib
import re

APP = pathlib.Path(__file__).resolve().parents[1] / "app"
WRITE = re.compile(r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+([a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*)", re.I)
CALL = re.compile(r"\b((?:govern|estimate|integrity|offering|mapping|gsim|insight|audit|capref|dq)\.[a-z_][a-z0-9_]*)\s*\(", re.I)
# the jobs run as estimator_sync; the API's own code is everything else
JOBS = "/jobs/"


def _api_sources():
    for f in APP.rglob("*.py"):
        if JOBS in str(f):
            continue
        yield f.read_text(encoding="utf-8")


def test_every_table_the_api_writes_is_granted_to_estimator_app(conn):
    needed: dict[str, set] = {}
    for src in _api_sources():
        for m in WRITE.finditer(src):
            needed.setdefault(m.group(2).lower(), set()).add(m.group(1).split()[0].upper())
    assert len(needed) > 30   # the scan found the application
    grants: dict[str, set] = {}
    for r in conn.execute("SELECT table_schema || '.' || table_name AS t, privilege_type AS p FROM information_schema.role_table_grants WHERE grantee = 'estimator_app'").fetchall():
        grants.setdefault(r["t"], set()).add(r["p"])
    tables = {r["t"] for r in conn.execute("SELECT table_schema || '.' || table_name AS t FROM information_schema.tables").fetchall()}
    missing = sorted((t, op) for t, ops in needed.items() if t in tables for op in ops if op not in grants.get(t, set()))
    assert missing == [], f"estimator_app lacks: {missing}"


def test_every_function_the_api_calls_is_executable_by_estimator_app(conn):
    called = set()
    for src in _api_sources():
        called |= {m.group(1).lower() for m in CALL.finditer(src)}
    existing = {r["f"] for r in conn.execute(
        "SELECT n.nspname || '.' || p.proname AS f FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')").fetchall()}
    allowed = {r["f"] for r in conn.execute(
        "SELECT n.nspname || '.' || p.proname AS f FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') AND has_function_privilege('estimator_app', p.oid, 'EXECUTE')").fetchall()}
    missing = sorted(f for f in called if f in existing and f not in allowed)
    assert missing == [], f"estimator_app cannot execute: {missing}"


def test_the_api_process_sets_no_role_it_is_not_a_member_of_in_the_cloud():
    """The one SET ROLE to estimator_sync left in the API is behind the in-process
    guard that answers 503 where the cloud shape is configured (PLAN.md §39)."""
    hits = []
    for f in APP.rglob("*.py"):
        if JOBS in str(f):
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if 'execute("SET ROLE estimator_sync")' in line:     # the statement itself, not a comment about it
                hits.append(f"{f.relative_to(APP)}:{i}")
    assert len(hits) == 1 and hits[0].startswith("modules/sync.py:"), hits
