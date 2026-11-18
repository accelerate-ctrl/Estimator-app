"""Migration 0027 (PLAN.md §53.9 answer 5, the owner, 2026-11-18): `estimate.estimate_line.to_confirm`, the
Level or quantity a worksheet row left blank and nobody has set on the line since. Nullable; its members are
`level` and `quantity` and nothing else; the schema of record is not edited."""
from pathlib import Path

import pytest

from refined_estimates import raw_line
from test_migration_0026 import _column, _refused, _revision

REPO = Path(__file__).resolve().parents[2]


def test_the_line_has_a_nullable_list_of_what_is_still_to_choose(conn):
    col = conn.execute("""SELECT data_type, udt_name, is_nullable, column_default FROM information_schema.columns
                           WHERE table_schema = 'estimate' AND table_name = 'estimate_line' AND column_name = 'to_confirm'""").fetchone()
    assert col is not None and col["data_type"] == "ARRAY" and col["udt_name"] == "_text" and col["is_nullable"] == "YES" and col["column_default"] is None
    assert _column(conn, "estimate_line", "selected_complexity")["is_nullable"] == "NO" and _column(conn, "estimate_line", "quantity")["is_nullable"] == "NO"


@pytest.mark.parametrize("value", [["level"], ["quantity"], ["level", "quantity"], ["quantity", "level"], None])
def test_it_holds_level_and_quantity_or_nothing(conn, value):
    _est, rev = _revision(conn, name="migration 0027: members")
    line = raw_line(conn, rev, 1)
    conn.execute("UPDATE estimate.estimate_line SET to_confirm = %s WHERE line_id = %s", (value, line))
    assert conn.execute("SELECT to_confirm FROM estimate.estimate_line WHERE line_id = %s", (line,)).fetchone()["to_confirm"] == value


@pytest.mark.parametrize("value", [["hours"], ["level", "role"], ["Level"], []])
def test_it_refuses_anything_else_and_an_empty_list(conn, value):
    _est, rev = _revision(conn, name="migration 0027: refused")
    line = raw_line(conn, rev, 1)
    _refused(conn, "UPDATE estimate.estimate_line SET to_confirm = %s::text[] WHERE line_id = %s", (value, line), constraint="line_to_confirm_members")


def test_a_frozen_revisions_line_keeps_what_it_had(conn):
    _est, rev = _revision(conn, name="migration 0027: frozen")
    line = raw_line(conn, rev, 1)
    conn.execute("UPDATE estimate.estimate_line SET to_confirm = %s WHERE line_id = %s", (["level"], line))
    conn.execute("UPDATE estimate.estimate_revision SET status = 'SUPERSEDED' WHERE revision_id = %s", (rev,))
    _refused(conn, "UPDATE estimate.estimate_line SET to_confirm = NULL WHERE line_id = %s", (line,), constraint="revision_is_frozen")


def test_the_schema_of_record_is_not_edited_and_the_migration_is_written_to_be_applied_twice(conn):
    assert "to_confirm" not in (REPO / "handoff" / "database" / "schema.sql").read_text()
    sql = (REPO / "db" / "migrations" / "0027_line_to_confirm.sql").read_text()
    assert "ADD COLUMN IF NOT EXISTS to_confirm" in sql and "DROP CONSTRAINT IF EXISTS line_to_confirm_members" in sql
    assert conn.execute("SELECT count(*) AS n FROM pg_constraint WHERE conname = 'line_to_confirm_members'").fetchone()["n"] == 1
