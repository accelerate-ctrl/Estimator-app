# Zennify Estimator — Claude Code handoff package

Start here: `CLAUDE_CODE_PROMPT.md` (the build prompt) and `CLAUDE.md` (repository guardrails; copy it to the repository root).

| Folder | Content |
|---|---|
| docs/ | The seven design documents (Markdown): Backend Schema, UI/UX Brief, PRD, TRD, Data Schema Diagram note, Application Flows, TRD Estimate Storage and Intelligence Layer |
| database/ | `schema.sql` (schema of record, executes on PostgreSQL 16), `validation.sql` (acceptance tests, all passing on the real data), `ERD.mmd` (full entity diagram) |
| discovery/ | `FACTS_REGISTER.json` (every verified number), `load_backend.py` (reference seed loader), `prototype_witness_unresolved.json` |
| sources/ | The real GSIM workbook, the four Pillar workbooks (Capability Catalogue v7.1), the catalogue Evidence Pack, the Offerings GTM document, and `SHA256SUMS.txt` |
| reference/ | The prototype (standalone HTML), its extracted UI source and its verbatim version 0 engine. Behavioural reference only, never a data source |
| flows/ | Rendered flow images referenced by the documents |

Lucid ERD (four tables): https://lucid.app/lucidchart/707c9311-877b-4fe8-bbb6-1bc609910e1e/edit
