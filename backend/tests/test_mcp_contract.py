"""The connector's catalogue against this application's own OpenAPI document.

The `lifecycle_status` defect was a tool declaring a property the route does not
have. FastAPI does not 422 an unknown body field or an unknown query parameter —
it drops it — so that class of bug is a silent no-op, and the catalogue walk,
which asserts that every tool *reaches* its route, cannot see it. This can: it
compares every tool's method, path, property names and required set against the
document the application generates from its own routes, with no database and no
requests.
"""
import os

os.environ.setdefault("ESTIMATOR_ENV", "local")
os.environ.setdefault("ESTIMATOR_SESSION_SECRET", "test-secret-for-signing-only")

import pytest  # noqa: E402

from app.main import create_app  # noqa: E402
from app.mcp.tools import CATALOGUE  # noqa: E402


@pytest.fixture(scope="module")
def spec():
    return create_app().openapi()


def _operation(spec, tool):
    path = spec["paths"].get(tool.path)
    assert path is not None, f"{tool.name}: no route serves {tool.path}"
    op = path.get(tool.method.lower())
    assert op is not None, f"{tool.name}: {tool.path} does not accept {tool.method}"
    return op


def _route_fields(spec, op) -> tuple[set, set, set]:
    """(query names, body names, required body names) for one operation."""
    query = {p["name"] for p in op.get("parameters", []) if p.get("in") == "query"}
    path_params = {p["name"] for p in op.get("parameters", []) if p.get("in") == "path"}
    body, required = set(), set()
    content = (op.get("requestBody") or {}).get("content", {})
    ref = (content.get("application/json") or {}).get("schema", {}).get("$ref")
    if ref:
        model = spec["components"]["schemas"][ref.rsplit("/", 1)[-1]]
        body = set(model.get("properties", {}))
        required = set(model.get("required", []))
    return query | path_params, body, required


@pytest.mark.parametrize("tool", CATALOGUE, ids=lambda t: t.name)
def test_every_declared_property_is_something_the_route_accepts(spec, tool):
    op = _operation(spec, tool)
    query, body, _ = _route_fields(spec, op)
    # an argument the connector answers itself (app/mcp/compact.py) is not the route's and is never sent to it,
    # so it cannot be a silent no-op there; the test below holds the connector to answering it
    declared = set(tool.properties) - set(tool.connector_only)
    unknown = sorted(declared - query - body - set(tool.path_params))
    assert not unknown, (
        f"{tool.name} declares {unknown}, which {tool.method} {tool.path} does not accept. "
        "FastAPI drops an unknown field rather than refusing it, so this would be a silent no-op.")


@pytest.mark.parametrize("tool", CATALOGUE, ids=lambda t: t.name)
def test_every_field_the_route_requires_is_declared(spec, tool):
    op = _operation(spec, tool)
    _, _, required = _route_fields(spec, op)
    missing = sorted(required - set(tool.properties))
    assert not missing, f"{tool.name} cannot supply {missing}, which {tool.path} requires."


@pytest.mark.parametrize("tool", CATALOGUE, ids=lambda t: t.name)
def test_every_path_placeholder_is_a_declared_property(tool):
    missing = sorted(p for p in tool.path_params if p not in tool.properties)
    assert not missing, f"{tool.name}: {missing} sits in the path and cannot be supplied."
    assert all(p in tool.required for p in tool.path_params), \
        f"{tool.name}: a path parameter is optional, so the placeholder can survive into the URL."


@pytest.mark.parametrize("tool", CATALOGUE, ids=lambda t: t.name)
def test_a_get_never_ships_its_arguments_in_a_body(spec, tool):
    if tool.method not in ("GET", "DELETE"):
        return
    _, query, body = tool.split({p: "x" for p in tool.properties})
    assert body is None
    assert set(query) == set(tool.properties) - set(tool.path_params)


def test_the_enums_a_tool_offers_are_the_enums_the_route_takes():
    """An enum the route does not share is a 404 or a 422 the walk cannot see,
    because a guessed value is only wrong at runtime."""
    from app.modules.data_quality import DQ_VIEWS
    from app.mcp.tools import BY_NAME
    assert BY_NAME["data_quality_view"].properties["view"]["enum"] == list(DQ_VIEWS)


def test_an_explicit_null_survives_into_the_body_when_the_schema_allows_one():
    from app.mcp.tools import BY_NAME
    tool = BY_NAME["set_scope_item_classification"]
    _, _, body = tool.split({"si_id": "SI-DC-037", "classification": None, "reason": "clear it"})
    assert "classification" in body and body["classification"] is None
    # and a property that is merely absent is still dropped
    _, _, body = tool.split({"si_id": "SI-DC-037", "reason": "clear it"})
    assert "classification" not in body


def test_a_write_that_cannot_be_undone_says_so_in_its_annotation():
    """A client that auto-approves non-destructive writes reads this, not prose."""
    from app.mcp.tools import BY_NAME
    for name in ("create_revision", "remove_line", "publish_candidate", "set_scope_item_lifecycle"):
        assert BY_NAME[name].annotations()["destructiveHint"] is True, name


def test_no_tool_claims_a_role_the_application_does_not_gate_on():
    """The decide_* routes are gated on identity.GOVERNED, which is ADMIN alone.
    A description naming a Reviewer role sends someone holding exactly that role
    into a blanket 403 and tells them it is a bug."""
    from app.identity import GOVERNED
    assert GOVERNED == ("ADMIN",)
    for tool in CATALOGUE:
        assert "Reviewer role" not in tool.description, tool.name


def test_an_argument_the_connector_answers_never_reaches_the_route():
    """`detail`, `topics` and `client` belong to the connector. `detail` is on the tools that can answer in summary,
    `topics` on the explanation, `client` on every tool that writes and on no other; the server takes them out
    before the route's arguments are split, and what is left is exactly what the route is sent."""
    from app.mcp import compact
    with_detail = sorted(t.name for t in CATALOGUE if "detail" in t.connector_only)
    assert with_detail == ["calculate_revision", "get_revision", "search_scope_items", "try_revision_settings"]
    assert [t.name for t in CATALOGUE if "topics" in t.connector_only] == ["explain_revision"]
    assert all(("client" in t.connector_only) is t.writes for t in CATALOGUE)
    for tool in CATALOGUE:
        assert set(tool.connector_only) <= {"detail", "topics", "client"}
        if "detail" in tool.connector_only:
            assert tool.shape in compact.SHAPES
        if not tool.connector_only:
            continue
        args = {name: "x" for name in tool.required} | {name: "x" for name in tool.connector_only}
        own = {name: args.pop(name) for name in tool.connector_only if name in args}
        url, query, body = tool.split(args)
        assert set(own) == set(tool.connector_only)
        assert not (set(tool.connector_only) & set(query)) and not (set(tool.connector_only) & set(body or {})), tool.name
