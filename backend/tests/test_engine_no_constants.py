"""ENG-004 (the code search): no rule constant is written into backend/app/engine. Every number
comes from params. The only numeric literals the package may contain are 0 and 1 (and the
Decimal quantums "0.01" / "0.000001", which are strings)."""
import ast
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1] / "app" / "engine"
FORBIDDEN = {0.25, 40, 80, 400, 1200, 5, 20, 2, 0.5, 0.05, 0.1, 10, 6, 3, 8}


def test_no_rule_constant_in_the_engine():
    offences = []
    for path in sorted(ENGINE.glob("*.py")):
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                if node.value not in (0, 1):
                    offences.append(f"{path.name}:{node.lineno}: {node.value!r}")
    assert not offences, "numeric literals other than 0 and 1 in the engine:\n" + "\n".join(offences)
    assert not any(v in (0, 1) for v in FORBIDDEN)
