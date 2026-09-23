#!/usr/bin/env python3
"""Measure whether a read issued the instant a write returns sees that write.

WHAT THIS EXISTS FOR (PLAN.md §24). FastAPI runs a `yield` dependency's exit
code AFTER the response is sent. The commit used to live there — in get_db's
`with pool.connection()` — so the client could hold a 200 for a write whose
COMMIT had not run. A browser's follow-up read goes out on the SAME keep-alive
socket microseconds later, is served on a DIFFERENT pooled connection, and could
see the state from before its own write. The interface then rendered a list
without the row it had just been told was created, and nothing refetches, so it
stayed missing until the person reloaded the page.

Two details decide whether this reproduces, and getting either wrong hides it:

  KEEP-ALIVE. An earlier probe used urllib, which opens a fresh TCP connection
  per call. The handshake alone was wider than the window, and it measured 0%
  across 80 writes on a machine where the real rate was 15%. This reuses one
  socket, as a browser does.

  REAL CONTENDED CORES. On an idle machine the commit lands before the next
  request is parsed and the rate is 0%. It needs CPU pressure from separate
  PROCESSES — Python threads share the GIL and do not load the machine.

  Pin the server, PostgreSQL and the load onto two cores to stand in for a
  two-vCPU CI runner:

      for p in $(pgrep -u postgres postgres); do taskset -pc 0,1 $p; done
      taskset -pc 0,1 $(pgrep -f 'uvicorn app.main:app')
      for i in $(seq 6); do taskset -c 0,1 python -c 'while True: pass' & done
      taskset -c 0,1 python qa/concurrency/read_after_write.py 60

  Measured on this repository: 15% of writes before the fix, 0% after it, on
  the same harness.

The identity needs the Administrator role, and every write registers an account
that stays in the database — run it against a scratch database, never a real one.
"""
import http.client
import json
import os
import sys
import time

HOST = os.environ.get("ESTIMATOR_HOST", "localhost")
PORT = int(os.environ.get("ESTIMATOR_PORT", "8123"))
WHO = os.environ.get("ESTIMATOR_DEV_USER", "race-admin@zennify.com")
HEADERS = {"X-Dev-User": WHO, "Content-Type": "application/json"}


def main(n: int) -> int:
    conn = http.client.HTTPConnection(HOST, PORT)      # ONE socket, kept alive

    def call(method, path, body=None):
        conn.request(method, path, json.dumps(body) if body is not None else None, HEADERS)
        response = conn.getresponse()
        return response.status, json.loads(response.read() or b"null")

    status, _ = call("GET", "/api/admin/users")
    if status != 200:
        print(f"cannot read the user list as {WHO}: HTTP {status}. "
              f"Grant it ADMIN, or set ESTIMATOR_DEV_USER.", file=sys.stderr)
        return 2

    missed, lags = 0, []
    for i in range(n):
        email = f"raw{i}-{int(time.time() * 1e6)}@zennify.com"
        status, _ = call("POST", "/api/admin/users", {"email": email})
        if status >= 400:
            print(f"write refused: HTTP {status}", file=sys.stderr)
            return 2
        started = time.perf_counter()
        _, listed = call("GET", "/api/admin/users")
        if any(u["email"] == email for u in listed["users"]):
            continue
        missed += 1
        while True:                                    # how late was it?
            _, again = call("GET", "/api/admin/users")
            if any(u["email"] == email for u in again["users"]):
                lags.append((time.perf_counter() - started) * 1000)
                break
            if time.perf_counter() - started > 5:
                lags.append(float("inf"))
                break

    rate = 100 * missed / n if n else 0
    print(f"writes: {n}   reads that missed their own write: {missed}  ({rate:.0f}%)")
    if lags:
        landed = [x for x in lags if x != float("inf")]
        print(f"   the row appeared {min(landed):.1f}-{max(landed):.1f} ms later"
              if landed else "   the row never appeared")
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 60))
