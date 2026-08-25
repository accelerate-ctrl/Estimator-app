"""Header badge: the current catalogue release with its file checksums."""
from conftest import TESTER


def test_current_release_is_v71_with_four_files(client):
    r = client.get("/api/reference/release", headers=TESTER).json()
    assert r["release_label"] == "v7.1"
    assert len(r["source_files"]) == 4
    assert all(len(f["sha256"]) == 64 for f in r["source_files"])
