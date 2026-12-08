"""Which way a request came in: the browser, the connector, or a job.

The audit ledger records who did a thing and what; it could not say whether the
person did it on a screen or through Claude (PLAN.md §17.3 named that gap).
The connector's dispatcher marks its in-process requests with a header; the
middleware in main.py reads it into a request-scoped variable; record_audit
writes it into every row's detail. A job that writes audit rows sets it
directly. No DDL: the value lives in the existing jsonb column.

THE HEADER IS ONLY BELIEVED IN PROCESS. It used to be read from any inbound
request, so any signed-in caller could stamp `channel = connector` on their own
audit rows — which is the one claim this field exists to make. The dispatcher
now sends a token minted per process at start-up and never sent anywhere else;
a request that does not carry it is the browser whatever its header says.
"""
from contextvars import ContextVar

HEADER = "x-estimator-channel"
TOKEN_HEADER = "x-estimator-channel-token"
CHANNELS = ("browser", "connector", "job")

_channel: ContextVar[str] = ContextVar("estimator_channel", default="browser")


def current() -> str:
    return _channel.get()


def set_channel(value: str):
    if value not in CHANNELS:
        value = "browser"
    return _channel.set(value)


def reset(token) -> None:
    _channel.reset(token)


# WHICH CLIENT OF THE CONNECTOR (PLAN.md §63, D5). A save in the artifact and a write from a Claude chat both
# arrive through the connector and both said `channel: connector`, so the ledger could not tell them apart. A
# call may now say which it is; the connector passes it here and record_audit writes it beside the channel.
#
# IT IS A LABEL THE CALLER WROTE, AND NOTHING ELSE. It is one of two fixed words, it is believed only on the
# connector's own in-process request (the same token as the channel), it is never read when deciding what a
# person may do, and a row without it is a caller that did not say. It is not evidence against the caller's
# own word: a chat can call itself the artifact. What it gives is which of the two a well-behaved client was.
CLIENT_HEADER = "x-estimator-client"
CLIENTS = ("artifact", "chat")
CLIENT_SPEC = {"type": "string", "enum": list(CLIENTS),
               "description": "Optional. Which client is making this change: 'artifact' (the Estimator page in Claude) or "
                              "'chat' (a Claude conversation). Recorded beside the change in the audit log so it can be "
                              "traced; it is a label only and gives no permission."}

_client: ContextVar[str | None] = ContextVar("estimator_client", default=None)


def client() -> str | None:
    return _client.get()


def set_client(value: str | None):
    return _client.set(value if value in CLIENTS else None)


def reset_client(token) -> None:
    _client.reset(token)
