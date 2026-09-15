"""Which way a request came in: the browser, the connector, or a job.

The audit ledger records who did a thing and what; it could not say whether the
person did it on a screen or through Claude (PLAN.md §17.3 named that gap).
The connector's dispatcher marks its in-process requests with a header; the
middleware in main.py reads it into a request-scoped variable; record_audit
writes it into every row's detail. A job that writes audit rows sets it
directly. No DDL: the value lives in the existing jsonb column.
"""
from contextvars import ContextVar

HEADER = "x-estimator-channel"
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
