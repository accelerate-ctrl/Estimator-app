"""Make a job answer SIGTERM.

A Cloud Run job's container runs `python -m app.jobs.<name>` as PID 1, and
CPython installs a handler for SIGINT only — never SIGTERM. The kernel DISCARDS
a signal sent to PID 1 of a namespace when PID 1 has no handler for it, so
nothing inside the container can stop a job: not Cloud Run's own shutdown, and
not the entrypoint's watchdog, which exists to take the container down when the
Cloud SQL Auth Proxy dies underneath it.

Reproduced in a PID namespace: with a handler, PID 1 shuts down; without one,
the job ran to completion while the watchdog signalled it (PLAN.md §25.5).

Without this a job whose proxy died kept running with every database call
failing until the 1800s task timeout — and since max_retries is 0, it never
reached register.finish, leaving exactly the orphaned RUNNING row that the
explicit max_retries was set to prevent.
"""
import logging
import signal
import sys

log = logging.getLogger("estimator.jobs")


def stop_on_sigterm() -> None:
    """Exit non-zero when asked to stop.

    SystemExit unwinds the stack, so `register.recorded`'s except branch still
    runs and the register row is closed FAILED with a reason rather than left
    RUNNING for ever. Idempotent: installing it twice is harmless, and it is a
    no-op off the main thread (where signal handlers cannot be installed)."""
    def _stop(signum, _frame):
        log.error("received signal %s; stopping", signum)
        sys.exit(143)                      # 128 + SIGTERM, the conventional code

    try:
        signal.signal(signal.SIGTERM, _stop)
    except ValueError:
        # not the main thread: nothing to install, and nothing that needs it
        pass
