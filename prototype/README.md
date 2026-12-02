# Estimator prototype

A self-contained estimating app published as a Claude artifact. It is separate from the governed
Estimator: see `PLAN.md` §55 for what it is, what differs and what awaits approval.

- `estimator/` is the artifact, file for file (`index.html` explains each file).
- `tests/engine_golden.mjs` holds the page's engine to the governed engine's 23 golden vectors:

      cd prototype && npm install --no-save decimal.js@10.4.3 && node tests/engine_golden.mjs

To publish a change, republish the changed files of `estimator/` to the artifact. `rules.json` and
`library.json` are copies; refresh them when the rule set, the rate card or the library changes.
