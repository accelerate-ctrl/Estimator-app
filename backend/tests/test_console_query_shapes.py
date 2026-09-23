"""The query console must run what was typed, or refuse — never a prefix of it.

_check_statement masks string and dollar-quoted literals to spaces so that
semicolons and keywords inside them cannot be read as syntax. It then used to
rstrip the MASK and cut the real SQL at that length, so a statement ENDING in a
literal had the literal eaten: the commonest shape a person types,
`WHERE col = 'value'`, ran as `WHERE col =` and answered "syntax error at end
of input" (PLAN.md §25). It failed safe — a prefix of a SELECT cannot become a
write — but silently wrong is harder to diagnose than refused.
"""
import psycopg
import pytest

from app.modules.console import _check_statement

RUNS_VERBATIM = [
    "SELECT si_id, platform_name FROM gsim.scope_item WHERE platform_name = 'Data Cloud'",
    "SELECT 'a label'",
    "SELECT 'x' AS a",
    "SELECT a FROM t WHERE p = 'Data Cloud' LIMIT 3",
    "SELECT ';x' AS a, 1",
    "SELECT $$dollar quoted$$",
    "SELECT e'escaped \\' quote'",
    "WITH q AS (SELECT 1 AS n) SELECT * FROM q WHERE n = 1",
    "SELECT 1 -- a trailing comment",
]


@pytest.mark.parametrize("sql", RUNS_VERBATIM)
def test_the_statement_is_not_truncated(sql):
    assert _check_statement(sql) == sql


@pytest.mark.parametrize("sql,expected", [
    ("SELECT 1;", "SELECT 1"),
    ("SELECT 1 ;   ", "SELECT 1"),
    ("SELECT 1;;", "SELECT 1"),
    ("  SELECT 'v'  ", "SELECT 'v'"),
])
def test_a_trailing_semicolon_or_blank_is_still_removed(sql, expected):
    assert _check_statement(sql) == expected


@pytest.mark.parametrize("sql", [
    "SELECT 1; SELECT 2",
    "SELECT 1; DROP TABLE gsim.scope_item",
    "UPDATE gsim.scope_item SET level_1_hours = 0",
    "INSERT INTO gsim.scope_item VALUES (1)",
    "   ",
    ";",
])
def test_what_was_refused_before_is_refused_still(sql):
    """The guard is the reason this screen is safe; widening it was never the fix."""
    with pytest.raises(Exception):
        _check_statement(sql)


def test_a_data_modifying_cte_is_refused_by_the_database_not_this_check(conn):
    """Worth being exact about which layer stops what.

    _check_statement reads the leading keyword, so a WITH that hides an UPDATE
    passes it — and is then refused by the READ ONLY transaction the console
    opens before running anything (console.database_query). That backstop is
    the reason the guard can stay a simple one, so this test pins it: if the
    read-only transaction ever stopped being opened, the statement check alone
    would not save us."""
    assert _check_statement(
        "WITH w AS (UPDATE gsim.scope_item SET level_1_hours = 0 RETURNING 1) SELECT * FROM w")

    conn.execute("SET TRANSACTION READ ONLY")
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        conn.execute("WITH w AS (UPDATE gsim.scope_item SET level_1_hours = 0 RETURNING 1) SELECT * FROM w")


# ---- the role guard, and the quoting that used to walk straight past it ----

ROLE_ESCAPES = [
    "select set_config('role','postgres',false)",
    'select "set_config"(\'role\',\'postgres\',false)',          # the bypass
    'select pg_catalog."set_config"(\'role\',\'postgres\',false)',
    'select "SET_CONFIG"(\'role\',\'postgres\',false)',
    'select "set_config" (\'role\',\'postgres\',false)',
    "select 1; set role postgres",
]


@pytest.mark.parametrize("sql", ROLE_ESCAPES)
def test_a_statement_that_would_change_the_role_is_refused(sql):
    """PostgreSQL resolves "set_config" and set_config to the same function.
    The first version of this guard read the ordinary mask, which blanks
    quoted identifiers — so quoting the name hid it completely and the role
    really did change inside the statement while the answer's `ran_as` field
    went on reporting the confinement it had just left (PLAN.md §25.5)."""
    with pytest.raises(Exception):
        _check_statement(sql)


@pytest.mark.parametrize("sql", [
    "SELECT 'set_config is a fine word' AS a",
    "SELECT a FROM t WHERE x = 'set role'",
    "SELECT reset_val FROM t",
    'SELECT "my column" FROM t',
    'SELECT "set_config_log" FROM t',
])
def test_the_guard_does_not_refuse_an_innocent_statement(sql):
    assert _check_statement(sql) == sql


def test_the_escape_is_real_so_the_guard_is_load_bearing(conn):
    """Proof the guard is not theatre: run the statement it refuses and watch
    the role change. If this ever stops changing the role — a dedicated login
    role for the console, say — the guard could be retired."""
    conn.execute("SET ROLE estimator_app")
    assert conn.execute("SELECT current_role AS r").fetchone()["r"] == "estimator_app"
    conn.execute("SELECT set_config('role', 'postgres', true)")
    assert conn.execute("SELECT current_role AS r").fetchone()["r"] == "postgres"
