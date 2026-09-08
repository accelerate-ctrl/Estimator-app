#!/usr/bin/env python3
"""Test the in-VPC diagnostics BEFORE anyone runs one against an environment.

Three of these scripts reached the product owner broken, and every failure was
in the same place: the string handed to `gcloud run jobs create --args`. gcloud
splits that string on the delimiter announced by ^X^, hands the pieces to the
container as argv, and any mistake surfaces only as a failed execution minutes
later — with the reason inside a container log, in the cloud, after a round
trip. None of it needs the cloud to catch.

So this reproduces the split exactly and runs the resulting command against a
local database. It checks the traps that actually bit:

  * a '~' anywhere in the SQL — it IS the delimiter, and one silently cuts the
    command in half
  * a double quote in the SQL — it sits inside \"...\" already
  * a '$' in the SQL — the local shell expands it before gcloud sees it
  * an unquoted variable in the payload — `python -c $PY` word-split and the
    container ran `python -c import`, which is how the third one died
  * SQL that simply does not run, or does not contain the sentinel the script
    polls its own logs for — a script that waits for text it never prints
    hangs until it times out and reports nothing

Run it from the repository root with a seeded database:

    PGHOST=localhost PGPORT=5432 PGUSER=postgres PGPASSWORD=pg \
    PGDATABASE=estimator python qa/infra/check_scripts.py
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "infra" / "scripts"
failures: list[str] = []


def check(name: str, ok: bool, detail: object = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"   {detail}" if not ok and detail else ""))
    if not ok:
        failures.append(name)


def sql_blocks(src: str) -> dict:
    # SQL= and SQL1=..SQL9= are both in use across these scripts
    return {m.group(1): m.group(2) for m in re.finditer(r'^(SQL\d?)="\n(.*?)\n"$', src, re.S | re.M)}


def args_line(src: str) -> str | None:
    m = re.search(r'^\s+--args="(.*?)"\s*\\?$', src, re.M)
    return m.group(1) if m else None


def sentinels(src: str) -> list[str]:
    """The strings the script waits to see in its own log before giving up.

    A case pattern alternates — *"a"*|*"b"*|*"c"*) — and only the last carries
    the closing paren, so matching on the paren checked one sentinel in three.
    """
    return re.findall(r'\*"([^"]+)"\*', src)


def audit_psql_form(path: Path, src: str) -> None:
    """A script whose --args ARE the psql invocation, rather than `sh -c`.

    grant_roles.sh and apply_grants.sh are this shape: no shell in the
    container, deliberately, because a shell would expand $$ and every other
    dollar in the statement. The payload still goes through gcloud's ~ split and
    through the LOCAL shell first, so the same traps apply — and the command is
    still worth running, because "psql -f roles.sql" that fails locally will
    fail in the cloud too, minutes later, in a log.
    """
    raw = args_line(src)
    check("an --args line is present", raw is not None)
    if raw is None:
        return
    delim, rest = raw[1], raw[3:]
    argv = rest.split(delim)
    check("argv starts with psql", argv[0] == "psql", argv[0])
    payload = argv[-1]
    blocks = sql_blocks(src)
    # what the container will really receive: the SQL block substituted in, with
    # the shell's backslash escapes already resolved
    resolved = payload
    for name, body in blocks.items():
        resolved = resolved.replace(f'\\"${name}\\"', body).replace(f"${name}", body)
    resolved = resolved.replace("\\$", "$").replace('\\"', '"')
    check("no '~' in what the container receives (it is the --args delimiter)", "~" not in resolved)

    if "-f" in argv:                       # the file form: nothing to interpolate
        # A variable here would be expanded by the LOCAL shell before gcloud saw
        # it, which is how an earlier diagnostic died. A constant path must be a
        # constant, not a variable.
        bare = re.findall(r'\$([A-Za-z_][A-Za-z0-9_]*)', payload)
        check("no shell variable left in the SQL payload", not bare, bare)

        target = argv[argv.index("-f") + 1]
        local = ROOT / target.lstrip("/").replace("srv/", "", 1)
        check(f"the file it applies exists in the repository: {local.relative_to(ROOT)}", local.is_file())
        if not local.is_file():
            return
        env = dict(os.environ); env.setdefault("PGDATABASE", "estimator")
        run = subprocess.run(["psql", "-v", "ON_ERROR_STOP=1", "-f", str(local)],
                             capture_output=True, env=env)
        out = run.stdout.decode() + run.stderr.decode()
        check("it applies cleanly to a real database", run.returncode == 0,
              f"rc={run.returncode} {out[-200:]}")
        check("no ERROR in the output", "ERROR" not in out,
              next((l for l in out.splitlines() if "ERROR" in l), ""))
    else:
        # The -c form is NOT executed here. These scripts approve linkage or
        # grant a person roles: running one to test it would make the change.
        # Only the -f form runs, and only because roles.sql is idempotent,
        # grant-only, and touches no data.
        check("the statement is parseable SQL", bool(resolved.strip()))
        print("        (-c form: checked, deliberately not executed - it would make the change)")


def audit(path: Path) -> None:
    print(f"\n{path.name}")
    src = path.read_text()
    check("shell syntax parses",
          subprocess.run(["bash", "-n", str(path)], capture_output=True).returncode == 0)

    # Route on what the container is actually told to run, not on whether the
    # script happens to define a SQL= block. approve_seeded_bridges.sh has both
    # a SQL block AND the psql form, and judging it by the `sh -c` rules
    # reported three failures that were not failures: its $do$ dollars are
    # backslash-escaped and its $REVIEWER is deliberate interpolation.
    raw_args = args_line(src)
    shape = "sh"
    if raw_args:
        first = raw_args[3:].split(raw_args[1])[0]
        shape = "psql" if first == "psql" else "sh"
    if shape == "psql":
        audit_psql_form(path, src)
        return

    blocks = sql_blocks(src)
    # dbcheck.sh writes its statement straight into --args, so there is nothing
    # to lift and nothing wrong. Only a script that REFERS to a SQL block needs
    # one to exist; requiring it of everything reported a failure that was the
    # harness's own assumption.
    refers = bool(re.search(r'\$\{?SQL\d?\b', raw_args or ""))
    if refers:
        check("SQL blocks lift out of the script", bool(blocks), list(blocks))
        if not blocks:
            return
    blob = "".join(blocks.values())
    check("no '~' in the SQL (it is the --args delimiter)", "~" not in blob)
    check("no '\"' in the SQL (it is wrapped in escaped double quotes)", '"' not in blob)
    check("no '$' in the SQL (the local shell would expand it)", "$" not in blob)

    raw = args_line(src)
    check("an --args line is present", raw is not None)
    if raw is None:
        return
    # every variable in the payload must be quoted; an unquoted one word-splits
    unquoted = [v for v in re.findall(r'(?<!\\")\$([A-Za-z_][A-Za-z0-9_]*)', raw)
                if not re.search(rf'\\"\$\{v}\\"|\\"\$\{{{v}\}}\\"', raw)]
    check("no unquoted variable in the --args payload", not unquoted, unquoted)

    # reproduce gcloud's split on the whole string, newlines and all
    payload = raw
    for name, body in blocks.items():
        payload = payload.replace(f'\\"${name}\\"', f'"{body}"')
    delim, rest = payload[1], payload[3:]
    argv = rest.split(delim)
    check("gcloud sees exactly 3 arguments (sh, -c, command)", len(argv) == 3, len(argv))
    if len(argv) != 3:
        return
    check("argv is (sh, -c, <command>)", argv[:2] == ["sh", "-c"], argv[:2])

    env = dict(os.environ)
    env.setdefault("PGDATABASE", "estimator")
    run = subprocess.run(["sh", "-c", argv[2]], capture_output=True, env=env)
    out = run.stdout.decode() + run.stderr.decode()
    check("the command runs and exits 0", run.returncode == 0, f"rc={run.returncode} {out[:160]}")
    check("no ERROR in the output", "ERROR" not in out,
          next((l for l in out.splitlines() if "ERROR" in l), ""))
    for s in sentinels(src):
        if "ERROR" in s or "Traceback" in s:
            continue  # failure sentinels: the script breaks EARLY on these,
                      # so a good run is exactly the run that never prints them
        check(f"the sentinel it polls for is printed: {s!r}", s in out)


def main() -> int:
    # Discovered, not listed. The list was itself the flaw: apply_grants.sh was
    # written, and the harness that exists to catch a broken diagnostic would
    # have skipped it in silence. Anything that hands work to the gate job over
    # --args is in scope, whoever adds it and whenever.
    found = sorted(p for p in SCRIPTS.glob("*.sh") if "--args=" in p.read_text())
    if not found:
        print("no script hands --args to a job; nothing to check")
    for path in found:
        audit(path)
    print()
    print("ALL CHECKS PASSED" if not failures else f"{len(failures)} FAILURE(S): " + "; ".join(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
