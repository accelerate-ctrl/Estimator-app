"""The Model Context Protocol surface: this application, as a Claude connector.

Three modules, and the split is the point:

  tokens.py  what a bearer token is here, and why it can never be a session
  oauth.py   the authorisation server Claude talks to before it talks to us
  tools.py   the tools themselves, and the one way they are allowed to run
  server.py  the JSON-RPC endpoint at /mcp

The rule the whole surface is built around: **the connector is not a second
way into this application.** Every tool call is dispatched as an ordinary HTTP
request through this same app, carrying a session for the person who authorised
the connector. So the role checks in require_roles, the database triggers, the
snapshot rules and the audit writes all apply exactly as they do when that
person uses the interface — because it is the same code path. A tool cannot
approve a bridge that the person could not approve in Capability Mapping
Review, and when it does approve one the audit ledger records their address,
not a service account's.
"""
