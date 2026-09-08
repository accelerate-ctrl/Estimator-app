"""Check every catalogue reference link, and say which are dead.

WHY THIS EXISTS. `Reference_URL` is [SOURCE] data: four columns of the Pillar
workbooks (Tab4 L3, Tab5 L4, Tab10 offerings, Tab12 offering/sub-capability
matrix), copied into the database verbatim and shown in Capability Review as the
evidence behind an L4 row. The product owner reported that the Salesforce Help
addresses answer 404. Correcting them means editing a checksum-verified source
workbook, so the correction has to rest on measurement, not on anybody's memory
of what the address used to be. This measures.

It reads the workbooks, not the database, so it runs anywhere the repository is
checked out and the network is reachable — Cloud Shell, a laptop, a Cloud Run
job. It writes nothing back: the output is a report for a person to act on.

    python qa/links/check_reference_links.py                 # every distinct URL
    python qa/links/check_reference_links.py --host help.salesforce.com
    python qa/links/check_reference_links.py --out build/reference_links.csv

WHAT IT REPORTS. One row per DISTINCT url — 13,211 rows in the database share
378 addresses, so checking the distinct set is the whole job and 35x smaller.
For each: the status the address answers with, where it redirects to, and how
many catalogue rows depend on it, so a dead address is ranked by what it costs.

Salesforce Help is checked BOTH ways. The application appends `type=5` to an
articleView link before opening it (CapabilityReview.tsx). Whether that helps,
hurts or does nothing has never been measured; this settles it per address.
"""
import argparse, collections, concurrent.futures as cf, csv, os, sys, time, urllib.parse

import pandas as pd
import requests

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SOURCES = os.path.join(_REPO, "handoff", "sources")
PILLARS = [os.path.join(_SOURCES, f"Pillar_{i}_Comprehensive_Capability_Mapping_v7.1.xlsx") for i in range(1, 5)]

# the same four tabs and the same column the loader reads (seed/load_backend.py)
TABS = {"4_L3_Detailed": "L3", "5_L4_Detailed_Features": "L4",
        "10_Productized_Offerings": "offering", "12_Offering_SubCap_Matrix": "offering-L2"}

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")   # some vendor sites refuse an unknown agent outright


def harvest() -> tuple[collections.Counter, dict]:
    """Every Reference_URL in the four workbooks, counted by how many rows use
    it, and located: which workbook, which tab, which spreadsheet rows. A
    correction has to be made in the source, so knowing an address is dead is
    only half of it — you also have to find every cell that holds it."""
    seen: collections.Counter = collections.Counter()
    where: dict = collections.defaultdict(list)
    for path in PILLARS:
        if not os.path.isfile(path):
            sys.exit(f"missing source workbook: {path}\n"
                     "This reads the checksum-verified sources; it cannot run without them.")
        book = os.path.basename(path).replace("_Comprehensive_Capability_Mapping_v7.1.xlsx", "")
        for tab, kind in TABS.items():
            try:
                df = pd.read_excel(path, sheet_name=tab, dtype=object)
            except ValueError:
                continue                      # a tab a given Pillar does not carry
            if "Reference_URL" not in df.columns:
                continue
            col = list(df.columns).index("Reference_URL") + 1
            for i, v in enumerate(df["Reference_URL"]):
                if isinstance(v, str) and v.strip():
                    seen[(v.strip(), kind)] += 1
                    # +2: pandas is 0-based and the sheet's first row is the header
                    where[v.strip()].append((book, tab, col, i + 2))
    return seen, where


# How a status is read. Only 404 and 410 mean "this address is gone"; everything
# else that is not a success is a statement about the CHECK, not about the page.
# The first run of this tool conflated them and reported 82 dead addresses, of
# which roughly 40% of the affected rows were its own rate limiting (every
# ncino.com address came back 429 because eight workers hit one host at once)
# and vendor bot-blocking (403 from Tableau, Collibra, developer.salesforce.com).
# Correcting a source workbook against that list would have rewritten addresses
# that work. Hence the three verdicts, and hence one host at a time.
DEAD_CODES = {404, 410}
BLOCKED_CODES = {401, 403, 406, 429, 451}


def verdict(status: int) -> str:
    if 200 <= status < 400:
        return "OK"
    if status in DEAD_CODES:
        return "DEAD"
    if status in BLOCKED_CODES or status >= 500 or status == 0:
        return "UNVERIFIED"
    return "UNVERIFIED"


def control_url(url: str) -> str:
    """The same address with a deliberately nonsensical target.

    A site that answers 200 for this is not answering about the page — it is
    serving a shell and resolving the content in the browser. help.salesforce.com
    is exactly this shape: 100 catalogue addresses came back 200 while the
    product owner, in a browser, was looking at "not found".

    Read the result carefully. SHELL means the SERVER TELLS US NOTHING, not that
    the page is gone: a live article and a dead one are byte-identical over HTTP
    on a site like this. It is a reason to stop trusting the 200, and a reason to
    render the page (render_check.mjs) — never a reason to rewrite an address."""
    u = urllib.parse.urlsplit(url)
    q = urllib.parse.parse_qsl(u.query)
    if q:
        bogus = [(k, "zz.claude_control_not_a_real_target.htm" if i == 0 else v)
                 for i, (k, v) in enumerate(q)]
        return urllib.parse.urlunsplit(u._replace(query=urllib.parse.urlencode(bogus)))
    path = u.path.rstrip("/") + "/zz-claude-control-not-a-real-page"
    return urllib.parse.urlunsplit(u._replace(path=path))


def body_of(session: requests.Session, url: str, timeout: float) -> tuple[int, int]:
    """Status and body length. Length is the cheapest fingerprint that
    distinguishes a real page from a shell, and it needs no guess about which
    words a given vendor puts on its not-found page."""
    try:
        r = session.get(url, allow_redirects=True, timeout=timeout,
                        headers={"User-Agent": UA})
        return r.status_code, len(r.content)
    except requests.RequestException:
        return 0, -1


def probe(session: requests.Session, url: str, timeout: float, retries: int = 3) -> dict:
    """HEAD first, then GET — a good many documentation sites answer 405 or 403
    to HEAD and serve the page perfectly well to GET, and reporting those as
    dead would send someone to rewrite an address that works.

    A 429 is retried, honouring Retry-After when the server sends one. A 429 that
    survives the retries is reported UNVERIFIED, never DEAD: it means we asked
    too fast, which is a fact about us."""
    last = {"status": 0, "final_url": "", "note": "unreachable"}
    for attempt in range(retries + 1):
        for method in ("HEAD", "GET"):
            try:
                r = session.request(method, url, allow_redirects=True, timeout=timeout,
                                    headers={"User-Agent": UA})
            except requests.RequestException as e:
                last = {"status": 0, "final_url": "", "note": type(e).__name__}
                if method == "GET":
                    break
                continue
            if method == "HEAD" and (r.status_code in (403, 405, 501) or r.status_code >= 500):
                continue                      # give GET its turn before believing it
            last = {"status": r.status_code, "final_url": r.url,
                    "note": "redirected" if r.url.rstrip("/") != url.rstrip("/") else ""}
            break
        if last["status"] != 429 or attempt == retries:
            return last
        wait = 5.0 * (attempt + 1)
        try:                                  # the server may say how long to wait
            wait = max(wait, float(r.headers.get("Retry-After", 0)))
        except (ValueError, TypeError, UnboundLocalError):
            pass
        time.sleep(min(wait, 30.0))
    return last


def with_type5(url: str) -> str | None:
    """The address the application actually opens, when it differs."""
    u = urllib.parse.urlsplit(url)
    if u.netloc != "help.salesforce.com" or "/articleView" not in u.path:
        return None
    q = urllib.parse.parse_qs(u.query)
    if "type" in q:
        return None
    return urllib.parse.urlunsplit(u._replace(query=u.query + "&type=5"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(_REPO, "build", "reference_links.csv"))
    ap.add_argument("--host", help="only addresses on this host")
    ap.add_argument("--timeout", type=float, default=25.0)
    ap.add_argument("--hosts-at-once", type=int, default=8,
                    help="how many DIFFERENT hosts to work on at once; one address at a time within each")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between two requests to the same host")
    ap.add_argument("--no-soft-404", action="store_true",
                    help="skip the soft-404 control (a 200 that is really a shell page)")
    ap.add_argument("--check-app-form", action="store_true",
                    help="also check Salesforce Help addresses with type=5 appended (the interface no "
                         "longer does this; kept to re-test the question if anyone proposes it again)")
    args = ap.parse_args()

    counts, where = harvest()
    rows = collections.defaultdict(lambda: {"rows": 0, "kinds": set()})
    for (url, kind), n in counts.items():
        rows[url]["rows"] += n
        rows[url]["kinds"].add(kind)
    urls = sorted(rows)
    if args.host:
        urls = [u for u in urls if urllib.parse.urlsplit(u).netloc == args.host]
    if not urls:
        sys.exit("no addresses matched")

    by_host = collections.defaultdict(list)
    for u in urls:
        by_host[urllib.parse.urlsplit(u).netloc].append(u)

    print(f"{len(urls)} distinct addresses across {len(by_host)} hosts, "
          f"used by {sum(rows[u]['rows'] for u in urls)} catalogue rows")
    print(f"{args.hosts_at_once} hosts at once, one address at a time per host, "
          f"{args.delay}s apart — being hammered is not the same as being gone\n")

    results: dict[str, dict] = {}

    def walk(host: str) -> None:
        """One host, one address at a time. Politeness is not decoration here:
        the previous version's parallel hits on a single host produced 429s that
        it then reported as dead addresses.

        Where the host answers 200, one nonsense address is fetched too. If a
        real page comes back the same size as the nonsense one, the host is
        serving a shell and deciding in the browser — a 200 that means nothing.
        The control is fetched once per host, not once per address."""
        session = requests.Session()
        control: tuple[int, int] | None = None
        for i, u in enumerate(by_host[host]):
            if i:
                time.sleep(args.delay)
            r = {"stored": probe(session, u, args.timeout)}
            if args.check_app_form and (t := with_type5(u)):
                time.sleep(args.delay)
                r["as_opened"] = probe(session, t, args.timeout)
            if not args.no_soft_404 and verdict(r["stored"].get("status", 0)) == "OK":
                if control is None:
                    time.sleep(args.delay)
                    control = body_of(session, control_url(u), args.timeout)
                c_status, c_len = control
                if 200 <= c_status < 400 and c_len > 0:
                    time.sleep(args.delay)
                    _, real_len = body_of(session, u, args.timeout)
                    # within 2% of the size of a page that cannot exist
                    if real_len > 0 and abs(real_len - c_len) <= max(64, c_len * 0.02):
                        r["stored"]["note"] = "SHELL — server answers the same for a nonsense address"
                        r["stored"]["soft404"] = True
            results[u] = r

    with cf.ThreadPoolExecutor(max_workers=max(1, args.hosts_at_once)) as pool:
        list(pool.map(walk, sorted(by_host)))

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    buckets = collections.defaultdict(list)
    with open(args.out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["url", "verdict", "status", "status_with_type5", "final_url",
                    "catalogue_rows", "used_by", "note"])
        for u in urls:
            r = results.get(u, {})
            st = r.get("stored", {"status": 0, "note": "not checked"})
            alt = r.get("as_opened")
            v = "UNVERIFIED" if st.get("soft404") else verdict(st.get("status", 0))
            w.writerow([u, v, st.get("status", 0), alt.get("status", "") if alt else "",
                        st.get("final_url", ""), rows[u]["rows"],
                        "+".join(sorted(rows[u]["kinds"])), st.get("note", "")])
            buckets[v].append((rows[u]["rows"], st.get("status", 0), st.get("note", ""), u))

    def tally(v: str) -> tuple[int, int]:
        return len(buckets[v]), sum(b[0] for b in buckets[v])

    for label, v in (("reachable ", "OK"), ("DEAD      ", "DEAD"), ("unverified", "UNVERIFIED")):
        n, r = tally(v)
        print(f"{label}: {n:4d} addresses  {r:6d} catalogue rows")

    if buckets["DEAD"]:
        print("\nGONE — 404 or 410. This is the list a correction works from.")
        print("catalogue rows, status, address")
        for n, st, _, u in sorted(buckets["DEAD"], reverse=True):
            print(f"  {n:6d}  {st}  {u}")

    if buckets["UNVERIFIED"]:
        print("\nNOT ESTABLISHED either way — do not rewrite these on this evidence.")
        print("A 403 is usually a vendor refusing an automated client; a 429 that survived")
        print("the retries means we still asked too fast; 0 means the request never completed.")
        print("catalogue rows, status, note, address")
        for n, st, note, u in sorted(buckets["UNVERIFIED"], reverse=True)[:25]:
            print(f"  {n:6d}  {st or 'ERR'}  {note[:18]:18s}  {u}")
        if len(buckets["UNVERIFIED"]) > 25:
            print(f"  … and {len(buckets['UNVERIFIED']) - 25} more, all in the report")

    sf = [u for u in urls if "help.salesforce.com" in u]
    if sf:
        def _v(u: str) -> str:
            st = results.get(u, {}).get("stored", {})
            return "SHELL" if st.get("soft404") else verdict(st.get("status", 0))
        vs = collections.Counter(_v(u) for u in sf)
        print(f"\nSalesforce Help ({len(sf)} addresses): " +
              ", ".join(f"{k} {n}" for k, n in sorted(vs.items())))

    # the correction worksheet: every cell in the sources that holds a dead
    # address, so a person can find and replace it without hunting
    loc_path = args.out.replace(".csv", "_locations.csv")
    if not loc_path.endswith("_locations.csv"):
        loc_path = args.out + ".locations.csv"
    actionable = {u for _, _, _, u in buckets["DEAD"]}
    with open(loc_path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["url", "workbook", "sheet", "column", "row", "catalogue_rows_for_this_url"])
        for _, _, _, u in sorted(buckets["DEAD"], reverse=True):
            for book, tab, col, row in where.get(u, []):
                w.writerow([u, book, tab, col, row, rows[u]["rows"]])
    cells = sum(len(where.get(u, [])) for u in actionable)
    print(f"\nfull report      : {args.out}")
    print(f"cells to correct : {loc_path}  ({cells} cells across the four workbooks)")
    return 1 if buckets["DEAD"] else 0


if __name__ == "__main__":
    sys.exit(main())
