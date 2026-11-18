"""P12: the isolation gate names every object of migration 0028 exactly, with no pattern.

    python p12_isolation_check.py <repository>
"""
import re, sys
from pathlib import Path
repo = Path(sys.argv[1]); mig = next((repo / "db/migrations").glob("0028_*.sql")); sql = re.sub(r"--[^\n]*", "", mig.read_text())
gate = (repo / "qa/offering_map/isolation_gate.py").read_text()
objs = set()
for m in re.finditer(r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?([\w.]+)", sql, re.I): objs.add(m.group(1))
for m in re.finditer(r"CREATE\s+(?:UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)\s+ON\s+(\w+)\.", sql, re.I): objs.add(f"{m.group(2)}.{m.group(1)}")
for m in re.finditer(r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+([\w.]+)\s*\(", sql, re.I): objs.add(f"fn:{m.group(1)}()")
for m in re.finditer(r"CREATE\s+TRIGGER\s+(\w+)\s.*?\sON\s+([\w.]+)", sql, re.I | re.S): objs.add(f"trg:{m.group(2)}.{m.group(1)}")
for m in re.finditer(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w.]+)", sql, re.I): objs.add(m.group(1))
cons = re.findall(r"ADD\s+CONSTRAINT\s+(\w+)", sql, re.I); fks = re.findall(r"REFERENCES\s+([\w.]+)", sql, re.I)
print("0028:", mig.name, "| objects:", sorted(objs), "| constraints:", cons, "| references:", fks)
print("  CHECK on event types changed:", bool(re.search(r"estimate_event_event_type_check", sql)))
missing = [o for o in objs if f'"{o}"' not in gate]
print("  named in the isolation gate:", [o for o in objs if f'"{o}"' in gate], "| missing:", missing)
pat = [l.strip() for l in gate.splitlines() if "0028" in l or re.search(r'"[^"]*[*%][^"]*"', l)]
print("  gate lines mentioning 0028 or a pattern:", pat[:12])
wild = [l for l in gate.splitlines() if re.search(r'"[\w.:]*[*%][\w.:()]*"', l)]
print("isolation 0028:", "OK" if not missing and not wild else f"missing {missing}, patterns {wild}")
