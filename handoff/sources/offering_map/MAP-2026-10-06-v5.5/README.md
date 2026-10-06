# Scope Item <-> Productised Offering mapping - MAP-2026-10-06-v5.5 - start here
- `CLAUDE_CODE_FOLLOWUP_v5.5.md` - the next message for the existing Claude Code session (v5.2 -> v5.5: offering layer isolated in schema `offering`; Data Modernization houses 21 data-product offerings under one Data Modernization capability).
- `history/CLAUDE_CODE_REPLY_v5.2_sent.md` - the previous message, already sent.
- `Final_Scope_Item_Offering_Mapping_v5.4.xlsx` - human-readable: Mapping, Scope_Items, Offerings (incl. data-product offerings), Capabilities, Traceability, Pending_Rulings, Not_Estimable, Tech_Stack.
- `schema.sql` (schema `offering`; reads `gsim.scope_item` and never touches the GSIM -> Capability Catalogue mapping) + `data/*.csv` (rebuilt by `build_reference_data.py` and `build_final_mapping.py`) - the offering-layer foundation; 8 productised offerings; Data Modernization houses 21 data-product offerings; capabilities are a separate column. `data/final_mapping.csv` is the mapping table; `data/links.csv` holds every link (one item may serve many offerings).
- `services.py`, `router.py`, `autolink.py`, `validate.py`, `resolver.py`, `membership.py` - reference behaviour.
- `schema_relationships.mermaid` - the relationship diagram; `tools/pg_verify.py` - runs the schema, seed data and relationship probes on real PostgreSQL (`pip install pgserver psycopg2-binary`); `tools/repo_isolation_check.py <Estimator repo>` - proves nothing outside schema `offering` changes in the real Estimator database.
- `ACCEPTANCE_CRITERIA.md`, `tests/` (82 tests) - the build gate. Run: `pip install pandas scikit-learn pytest` then `pytest` and `pytest -m slow`.
- `evidence/` - catalog comparison behind the mapping decisions.
