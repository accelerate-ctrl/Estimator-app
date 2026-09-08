"""Where the brand mark is, for anything on the server that needs to show it.

Two places, tried in order: the built bundle (what the image carries) and the
source tree (what a checkout has before any build). The connector's icon and
/favicon.ico both resolve through here, so they never disagree — and neither
depends on the interface having been built, which the contract tests in CI run
without.
"""
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
MARK_PATH: Path | None = next(
    (p for p in (_ROOT / "frontend" / "dist" / "brand" / "zennify-mark.png",
                 _ROOT / "frontend" / "public" / "brand" / "zennify-mark.png") if p.is_file()),
    None,
)
MARK_URL_PATH = "/brand/zennify-mark.png"
MARK_SIZES = ["399x400"]
