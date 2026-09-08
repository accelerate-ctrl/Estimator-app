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

## When HTTP cannot answer: `render_check.mjs`

Some hosts answer identically for a live page and a dead one, because the page
is assembled in the browser. help.salesforce.com is one: all 100 catalogue
addresses returned `200` while the product owner, in a browser, was reading
"not found".

`check_reference_links.py` detects the shape — it fetches one deliberately
nonsensical address per host, and demotes any 200 that comes back the same size
to `UNVERIFIED` with the note `SHELL`. **`SHELL` means the server told us
nothing.** It is not a verdict on the page and never a reason to rewrite an
address.

To get a verdict, render it:

    cd e2e
    npm ci && npx playwright install chromium        # first time only
    node ../qa/links/render_check.mjs --from-csv ../build/reference_links.csv

    # or just the host in question
    node ../qa/links/render_check.mjs --host help.salesforce.com \
         --from-csv ../build/reference_links.csv

It loads each `UNVERIFIED` address in Chromium, waits for the client-side render,
and compares the RESULTING TEXT against the rendered text of a nonsense address
on the same host. Two pages that read the same after rendering, when one of them
cannot exist, are the same page — a not-found notice. No guess about which words
a given vendor puts on it. Output is `<report>_rendered.csv` with `LIVE`,
`DEAD` or `UNVERIFIED` and the similarity score behind each call.

Run it from `e2e/` — that is where Playwright is installed, and an ES module
resolves imports from its own directory, so the working directory is what makes
it findable. If the preinstalled Chromium is not the revision Playwright expects,
it falls back to `$PLAYWRIGHT_BROWSERS_PATH/chromium` rather than asking you to
reinstall a browser that is plainly there.

### Two controls, because one cannot tell you the instrument is broken

`render_check.mjs` renders **two** reference pages per host before it judges
anything:

- the **negative** control — an address that cannot exist, so we learn what this
  host's not-found page reads like;
- the **positive** control — the host's own front page, which certainly does
  exist.

If those two read the same, the browser is not seeing content: a cookie wall, a
region chooser, a bot challenge or a login page is standing in front of
everything, and every address would come back "identical to not-found" whether
or not it is. The run says `THE INSTRUMENT IS BLIND HERE` and reports the whole
host `UNVERIFIED`.

This guard exists because a run returned **100 dead and 0 live** on
help.salesforce.com. That may well be true — the product owner had already found
one of those articles missing in a browser — but a corpus of 100 curated
documentation links with no survivors at all is also the exact shape of a
control that matches everything, and the tool could not tell the difference.
Now it can, and it prints the two control titles and how far apart they are so
you can see the judgement rather than take it.

The report carries `rendered_text_start` — the first 160 characters each address
actually rendered — so a verdict can be read rather than trusted.

## The application no longer shows these addresses

As of v1.16.0 the interface renders **no** catalogue reference link. The
measurement is why: 45 addresses answer 404 outright and a rendered check put
every Salesforce Help address in the same condition, so what the screen offered
as evidence mostly was not. A dead address presented as a source is worse than
no address at all.

The data is untouched — `Reference_URL` is still in the four workbooks and in
`capref`/`offref`, and no seed, sync or validation behaviour changed. Restoring
the link is a small change to `CapabilityReview.tsx` whenever the addresses are
corrected. These tools are how you would know they had been.
