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

`status_stored` is the address as the workbook holds it. `status_as_opened_by_app`
is filled only for Salesforce Help `articleView` addresses, and only mattered
while the interface appended `type=5` to them; it is kept because it is the
cheapest way to re-test that question if anyone proposes the append again.

**A status of `0` is not a 404.** It means the request never completed, and the
`note` column says why — `ProxyError`, `ConnectTimeout`, `SSLError`. An
environment with restricted egress reports `0` for everything and proves
nothing. Run this somewhere with real outbound access, and check the note column
before believing any address is dead.
