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
import argparse, collections, concurrent.futures as cf, csv, os, sys, urllib.parse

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


def harvest() -> collections.Counter:
    """Every Reference_URL in the four workbooks, counted by how many rows use it."""
    seen: collections.Counter = collections.Counter()
    for path in PILLARS:
        if not os.path.isfile(path):
            sys.exit(f"missing source workbook: {path}\n"
                     "This reads the checksum-verified sources; it cannot run without them.")
        for tab, kind in TABS.items():
            try:
                df = pd.read_excel(path, sheet_name=tab, dtype=object)
            except ValueError:
                continue                      # a tab a given Pillar does not carry
            if "Reference_URL" not in df.columns:
                continue
            for v in df["Reference_URL"]:
                if isinstance(v, str) and v.strip():
                    seen[(v.strip(), kind)] += 1
    return seen


def probe(session: requests.Session, url: str, timeout: float) -> dict:
    """HEAD first, then GET — a good many documentation sites answer 405 or 403
    to HEAD and serve the page perfectly well to GET, and reporting those as
    dead would send someone to rewrite an address that works."""
    for method in ("HEAD", "GET"):
        try:
            r = session.request(method, url, allow_redirects=True, timeout=timeout,
                                headers={"User-Agent": UA})
        except requests.RequestException as e:
            if method == "GET":
                return {"status": 0, "final_url": "", "note": type(e).__name__}
            continue
        if method == "HEAD" and (r.status_code in (403, 405, 501) or r.status_code >= 500):
            continue                          # give GET its turn before believing it
        return {"status": r.status_code, "final_url": r.url,
                "note": "redirected" if r.url.rstrip("/") != url.rstrip("/") else ""}
    return {"status": 0, "final_url": "", "note": "unreachable"}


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
    ap.add_argument("--workers", type=int, default=8, help="kept low on purpose: this is somebody else's site")
    args = ap.parse_args()

    counts = harvest()
    rows = collections.defaultdict(lambda: {"rows": 0, "kinds": set()})
    for (url, kind), n in counts.items():
        rows[url]["rows"] += n
        rows[url]["kinds"].add(kind)
    urls = sorted(rows)
    if args.host:
        urls = [u for u in urls if urllib.parse.urlsplit(u).netloc == args.host]
    if not urls:
        sys.exit("no addresses matched")

    print(f"{len(urls)} distinct addresses, used by {sum(rows[u]['rows'] for u in urls)} catalogue rows")
    print(f"checking with {args.workers} workers, {args.timeout}s timeout\n")

    session = requests.Session()
    results = {}
    with cf.ThreadPoolExecutor(max_workers=args.workers) as pool:
        jobs = {pool.submit(probe, session, u, args.timeout): u for u in urls}
        alt = {pool.submit(probe, session, t, args.timeout): (u, t)
               for u in urls if (t := with_type5(u))}
        for fut in cf.as_completed(list(jobs) + list(alt)):
            if fut in jobs:
                results.setdefault(jobs[fut], {})["stored"] = fut.result()
            else:
                u, _ = alt[fut]
                results.setdefault(u, {})["as_opened"] = fut.result()

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    dead = []
    with open(args.out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["url", "status_stored", "status_as_opened_by_app", "final_url",
                    "catalogue_rows", "used_by", "note"])
        for u in urls:
            r = results.get(u, {})
            s = r.get("stored", {})
            a = r.get("as_opened")
            w.writerow([u, s.get("status", 0), a.get("status", "") if a else "",
                        s.get("final_url", ""), rows[u]["rows"],
                        "+".join(sorted(rows[u]["kinds"])), s.get("note", "")])
            ok = 200 <= s.get("status", 0) < 400
            if a and 200 <= a.get("status", 0) < 400:
                ok = True
            if not ok:
                dead.append((rows[u]["rows"], s.get("status", 0), a.get("status") if a else None, u))

    live = len(urls) - len(dead)
    print(f"reachable : {live}")
    print(f"DEAD      : {len(dead)}  ({sum(d[0] for d in dead)} catalogue rows depend on them)")
    if dead:
        print("\nworst first — catalogue rows, status(stored), status(as the app opens it), address")
        for n, s, a, u in sorted(dead, reverse=True)[:40]:
            print(f"  {n:6d}  {s or 'ERR':>3}  {str(a) if a is not None else '  -':>4}   {u}")
        if len(dead) > 40:
            print(f"  … and {len(dead) - 40} more")
    print(f"\nfull report: {args.out}")
    return 1 if dead else 0


if __name__ == "__main__":
    sys.exit(main())
