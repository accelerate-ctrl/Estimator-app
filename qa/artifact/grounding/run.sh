#!/usr/bin/env bash
# The 34 checks of frontend/src/artifact/grounding.ts (the library check, reading a document in parts, the
# audit of an answer), against api.ts here: a stand-in for the page's connector client with a three-item library.
# Run from anywhere after `npm ci` in frontend/:   qa/artifact/grounding/run.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; front="$here/../../../frontend"
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
cp "$front/src/artifact/grounding.ts" "$here"/api.ts "$here"/test.ts "$here"/test2.ts "$work/"
for t in test test2; do
  (cd "$front" && npx esbuild "$work/$t.ts" --bundle --platform=node --outfile="$work/$t.cjs" --log-level=error)
  node "$work/$t.cjs"
done
