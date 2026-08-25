#!/usr/bin/env python3
"""Extract the prototype's DATA script from the standalone HTML.

The seed loader reads the prototype's `const DATA = {...}` script for the
PROPOSED bridge evidence (TRD-DAT-012). That script is delivered embedded in
handoff/reference/prototype_estimator_standalone.html as a gzip-compressed,
base64-encoded asset under the id below (PLAN.md §1.8, confirmed with the
product owner). This step extracts it and refuses to continue unless the
extracted data matches the facts register exactly, so the evidence can never
drift silently:

  387 items, 8 crosswalk platforms carrying 61 platform->L3 rows,
  575 item links, 27 svc=1 items (NO_CAPABILITY_LINK).
"""
import base64
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HTML = REPO / "handoff" / "reference" / "prototype_estimator_standalone.html"
ASSET_ID = "755636da-b2d2-4d29-9de9-f9f229811a85"
DEFAULT_OUT = REPO / "build" / "prototype_data.js"

EXPECTED = {"items": 387, "xwalk_platforms": 8, "xwalk_rows": 61, "item_links": 575, "svc_items": 27}


def parse_data_object(script: str) -> dict:
    i = script.index("const DATA = ") + len("const DATA = ")
    depth = 0
    for j in range(i, len(script)):
        if script[j] == "{":
            depth += 1
        elif script[j] == "}":
            depth -= 1
            if depth == 0:
                return json.loads(script[i : j + 1])
    raise ValueError("unbalanced DATA object")


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    html = HTML.read_text(encoding="utf-8", errors="replace")
    m = re.search(
        r'"' + re.escape(ASSET_ID) + r'":\{"mime":"application/javascript",'
        r'"compressed":true,"data":"([A-Za-z0-9+/=]+)"',
        html,
    )
    if not m:
        print(f"ABORT: asset {ASSET_ID} not found in {HTML.name}", file=sys.stderr)
        return 1

    raw = gzip.decompress(base64.b64decode(m.group(1)))
    script = raw.decode("utf-8")
    data = parse_data_object(script)

    actual = {
        "items": len(data.get("items", [])),
        "xwalk_platforms": len(data.get("xwalk", {})),
        "xwalk_rows": sum(len(v) for v in data.get("xwalk", {}).values()),
        "item_links": sum(len(it.get("subs", [])) for it in data.get("items", [])),
        "svc_items": sum(1 for it in data.get("items", []) if it.get("svc") == 1),
    }
    if actual != EXPECTED:
        print(
            "ABORT: extracted prototype data does not match the facts register — stopping:\n"
            f"  expected {EXPECTED}\n  actual   {actual}",
            file=sys.stderr,
        )
        return 1

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(raw)
    print(
        json.dumps(
            {"out": str(out), "sha256": hashlib.sha256(raw).hexdigest(), **actual},
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
