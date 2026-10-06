# Scope Item <-> Productised Offering mapping - MAP-2026-10-06-v5.2 - start here
- `CLAUDE_CODE_REPLY.md` - the reply to paste into the existing Claude Code session (answers its writeback; v5.2 supersedes v5).
- `Final_Scope_Item_Offering_Mapping_v5.2.xlsx` - human-readable: Mapping, Scope_Items, Offerings, Pending_Rulings, Not_Estimable, Tech_Stack.
- `schema.sql` + `data/*.csv` - the offering-layer foundation. `data/final_mapping.csv` is the mapping table; `data/links.csv` holds every link (one item may serve many offerings).
- `services.py`, `router.py`, `autolink.py`, `validate.py`, `resolver.py`, `membership.py` - reference behaviour.
- `ACCEPTANCE_CRITERIA.md`, `tests/` (50 tests) - the build gate. Run: `pip install pandas scikit-learn pytest` then `pytest` and `pytest -m slow`.
- `evidence/` - catalog comparison behind the mapping decisions.
