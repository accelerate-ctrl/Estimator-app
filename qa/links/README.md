# Reference link checking

`Reference_URL` is `[SOURCE]` data. It lives in four columns of the Pillar
workbooks — Tab4 (L3), Tab5 (L4 features), Tab10 (offerings), Tab12 (offering /
sub-capability matrix) — and is copied into `capref` and `offref` verbatim by
`seed/load_backend.py`. Capability Review shows it as the evidence behind an L4
row. It is the only external link the application renders.

**It cannot be corrected by editing the database.** The workbooks are pinned in
`handoff/sources/SHA256SUMS.txt` and verified on every seed; a corrected address
is a new version of a source workbook, ingested through Reference
Synchronisation, with its new checksum recorded. Hand-typing a replacement into
`capref.l4_feature` would be reversed by the next sync and would violate the
rule that reference data comes only from the checksum-verified sources.

So a correction has to rest on measurement. That is what this is for.

    python qa/links/check_reference_links.py                      # all 382 addresses
    python qa/links/check_reference_links.py --host help.salesforce.com
    python qa/links/check_reference_links.py --out build/reference_links.csv

It reads the workbooks rather than the database, so it needs no Cloud SQL
connection and runs anywhere the repository is checked out and the network is
reachable. It writes nothing back.

## Reading the output

One row per DISTINCT address. 13,330 catalogue rows share 382 addresses, so the
distinct set is the whole job and 35x smaller. Each row carries how many
catalogue rows depend on that address, so a dead one is ranked by what it costs.

**Three verdicts, and only one of them is actionable.**

| Verdict | Codes | What it means |
|---|---|---|
| `OK` | 2xx, 3xx | the address answers |
| `DEAD` | **404, 410 only** | the page is gone; this is what a correction works from |
| `UNVERIFIED` | 401, 403, 406, 429, 451, 5xx, 0 | the check failed, which is a fact about the check |

This distinction is not pedantry — it was learned the expensive way. The first
version of this tool called anything non-2xx dead and reported 82 dead addresses
covering 3,544 catalogue rows. Roughly 40% of those rows were its own doing:
every ncino.com address answered `429` because eight workers were hitting one
host at once, and Tableau, Collibra and developer.salesforce.com answered `403`
because they refuse an automated client. Correcting the source workbook against
that list would have rewritten addresses that work perfectly well.

So: it now walks **one address at a time per host**, `--delay` seconds apart,
parallel only ACROSS hosts, and retries a `429` honouring `Retry-After`. A `429`
that survives the retries is still `UNVERIFIED`, never `DEAD` — it means we
asked too fast, which is our problem and not the vendor's.

A `403` usually means the vendor's WAF refused a script. Those need a human with
a browser, not a rewrite. Check them by hand before touching the workbook.

`status_with_type5` is filled only with `--check-app-form`, and only for
Salesforce Help `articleView` addresses. The interface used to append `type=5`
before opening them and no longer does; the column is kept so the question can
be re-tested with evidence if anyone proposes the append again.
