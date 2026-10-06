import sys, pathlib, pytest, pandas as pd
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
D = ROOT / "data"
@pytest.fixture(scope="session")
def data():
    return {n: pd.read_csv(D / f"{n}.csv") for n in ["scope_items", "offerings", "capabilities", "mapping", "links", "gap_clusters", "routing_rules", "new_item_cases"]}
@pytest.fixture(scope="session")
def linker():
    from autolink import AutoLinker
    return AutoLinker()
