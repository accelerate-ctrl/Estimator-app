#!/usr/bin/env bash
# Whole-build QA, every step in sequence on estimator_qa (rehearse.sh uses its own database estimator_upgrade).
#   whole_build.sh <commit>
set -u
C=$1; S=/tmp/claude-0/-home-user-Estimator-app/2d47641a-4c66-5175-8b49-f8e0c97b49d1/scratchpad; P=/home/user/Estimator-app/handoff_v2/qa/refined/probes
W=$S/wb_$C; L=$S/qa/wb_$C.txt; O=$S/qa/wb_$C; mkdir -p $O $O/x $O/p12 $O/p13; : > $L
export PGHOST=localhost PGPORT=5432 PGUSER=postgres PGPASSWORD=pg PGDATABASE=estimator_qa ESTIMATOR_ENV=local PYTHONDONTWRITEBYTECODE=1
step() { echo "STEP $1 | EXIT $2 | $3" >> $L; }
git -C /home/user/Estimator-app worktree add -q --detach $W $C
ln -s /home/user/Estimator-app/.venv $W/.venv; ln -s /home/user/Estimator-app/frontend/node_modules $W/frontend/node_modules; ln -s /home/user/Estimator-app/e2e/node_modules $W/e2e/node_modules
cd $W
a=$(sha256sum handoff/database/schema.sql | cut -d' ' -f1); b=$(sha256sum db/migrations/0001_schema.sql | cut -d' ' -f1); [ "$a" = "$b" ]; step "1 0001 identical to schema.sql" $? ""
make db-gate PGDATABASE=estimator_qa > $O/gate.txt 2>&1; step "2 make db-gate" $? "$(grep 'PHASE 0' $O/gate.txt)"
# QA regression probes on the fresh database (each rolled back)
cp $P/qa_probe_p10.py $P/qa_probe_p10b.py $P/p12/qa_probe_p12.py $P/p13/qa_probe_p13.py backend/tests/
(cd backend && QA_OUT=$O/x ../.venv/bin/python -m pytest -q -p no:cacheprovider -s tests/qa_probe_p10b.py tests/qa_probe_p10.py > $O/reg.txt 2>&1; step "QA engine vs files of record (API) + 17 exports" $? "$(grep '^ENGINE' $O/reg.txt)")
(cd backend && QA_OUT=$O/p12 ../.venv/bin/python -m pytest -q -p no:cacheprovider -s tests/qa_probe_p12.py > $O/p12.txt 2>&1; step "QA P12 probe" $? "$(grep 'P12 probe' $O/p12.txt)")
(cd backend && QA_OUT=$O/p13 ../.venv/bin/python -m pytest -q -p no:cacheprovider -s tests/qa_probe_p13.py > $O/p13.txt 2>&1; step "QA P13 probe (plain: no cost)" $? "$(grep -c "cost keys \[\], cost words \[\], Description sheet 'cost' 0, margin words 0" $O/p13.txt) of $(grep -c 'plain D' $O/p13.txt) plain estimates clean")
rm -f backend/tests/qa_probe_p10.py backend/tests/qa_probe_p10b.py backend/tests/qa_probe_p12.py backend/tests/qa_probe_p13.py
/home/user/Estimator-app/.venv/bin/python -I $P/p13/p13_text_check.py $O/p13 > $O/p13_text.txt 2>&1; step "QA P13 text check (T1-T4, O1-O4)" 0 "$(tail -1 $O/p13_text.txt)"
mkdir -p $O/scr; rm -rf $S/qa/x; cp -r $O/x $S/qa/x
(cd $S/qa/xl && /home/user/Estimator-app/.venv/bin/python step_ab.py > $O/stepab.txt 2>&1; step "QA exports recalculated (LibreOffice) vs cached, app, independent" $? "$(grep -c 'cached != recalculated: 0 | error values: 0' $O/stepab.txt) of $(grep -c formulas $O/stepab.txt) files clean; $(grep -E 'vs app rows: [1-9]|summary: [1-9]|phases: [1-9]|independent: [1-9]' $O/stepab.txt | wc -l) with differences")
/home/user/Estimator-app/.venv/bin/python - "$O" > $O/plaincost.txt 2>&1 <<'PY'
import sys, zipfile, re, glob
fs = glob.glob(sys.argv[1] + "/x/*_plain.xlsx") + glob.glob(sys.argv[1] + "/p12/*_plain.xlsx")
bad = [(f, n) for f in fs for n in zipfile.ZipFile(f).namelist() if re.search(rb"cost", zipfile.ZipFile(f).read(n), re.I) or (n == "xl/workbook.xml" and b'state="hidden"' in zipfile.ZipFile(f).read(n))]
print(f"{len(fs)} plain files; parts with cost or a hidden sheet: {len(bad)} {bad[:3]}")
PY
step "QA plain exports: no cost, no hidden sheet" $? "$(cat $O/plaincost.txt)"
(cd $P/p12 && QA_SCRATCH=$S/qa /home/user/Estimator-app/.venv/bin/python p12_export_check.py $O/p12 > $O/p12x.txt 2>&1; step "QA P12 exports (H11-H13, Counts as edit)" $? "$(tail -1 $O/p12x.txt)")
/home/user/Estimator-app/.venv/bin/python -I $P/p12/p12_isolation_check.py $W > $O/iso.txt 2>&1; step "QA isolation gate names 0028 exactly" $? "$(tail -1 $O/iso.txt)"
(cd backend && timeout 3000 ../.venv/bin/python -m pytest -q -p no:cacheprovider -rfs > $O/suite.txt 2>&1; step "3 backend suite" $? "$(tail -1 $O/suite.txt)")
make openapi-check > $O/openapi.txt 2>&1; step "4 make openapi-check" $? "$(grep -i match $O/openapi.txt | tail -1)"
make offering-gates PGDATABASE=estimator_qa > $O/og.txt 2>&1; step "5 make offering-gates" $? "$(grep -E 'all hard gates pass|SYNC CONFIRMED' $O/og.txt | tr '\n' ' ')"
.venv/bin/python db/measure_budgets.py > $O/budgets.txt 2>&1; step "6 db/measure_budgets.py" $? "$(grep 'inside budget' $O/budgets.txt) $(grep 'v2_over_budget' $O/budgets.txt)"
(cd frontend && npx tsc --noEmit > $O/tsc.txt 2>&1; step "7 tsc --noEmit" $? ""; npx vite build > $O/vite.txt 2>&1; step "8 vite build" $? "$(grep -o 'built in [0-9.]*s' $O/vite.txt)")
make db-fresh migrate bootstrap seed PGDATABASE=estimator_qa > $O/fresh.txt 2>&1; step "9 make db-fresh migrate bootstrap seed" $? ""
(cd e2e && CI=true npx playwright test > $O/e2e.txt 2>&1; step "10 CI=true npx playwright test (every spec)" $? "$(grep -E '^ +[0-9]+ (passed|failed|skipped|flaky)' $O/e2e.txt | tr -s ' ' | tr '\n' ' ')")
HOME=$S/qa .venv/bin/python handoff_v2/qa/export/recalc.py > $O/recalc.txt 2>&1; step "11 handoff_v2/qa/export/recalc.py" $? "$(tail -1 $O/recalc.txt)"
REHEARSAL_WORK=$O/rehearse_work bash qa/release/rehearse.sh estimator_upgrade > $O/rehearse.txt 2>&1; step "12 qa/release/rehearse.sh (database estimator_upgrade)" $? "$(grep -cE '^ *(PASS|ok)' $O/rehearse.txt) PASS lines, $(grep -cE '^ *FAIL' $O/rehearse.txt) FAIL lines"
# the upgrade from 2.0.0 through 0028, by RUNBOOK 2b, with my own estimates (last: it rebuilds estimator_qa at 2.0.0)
(cd $S/wt_old && make db-gate PGDATABASE=estimator_qa > $O/gate200.txt 2>&1; cd backend && PYTHONPATH=$PWD ../.venv/bin/python $P/p12/upg200_seed_p12.py $O/upg.json > $O/upg_seed.txt 2>&1; step "QA upgrade: 2.0.0 database and estimates" $? "$(grep 'PHASE 0' $O/gate200.txt)")
(make migrate PGDATABASE=estimator_qa > $O/upg_mig.txt 2>&1 && make bootstrap PGDATABASE=estimator_qa > /dev/null 2>&1 && python3 seed/load_estimating_rules.py > $O/upg_rules.txt 2>&1 && make verify-grants PGDATABASE=estimator_qa > $O/upg_grants.txt 2>&1 && make v2-schema-tests PGDATABASE=estimator_qa > $O/upg_schema.txt 2>&1; step "QA upgrade: RUNBOOK 2b step 1 (gate job)" $? "$(grep -E '^applied|complete' $O/upg_mig.txt | tr '\n' ' ') | $(grep -c WARNING $O/upg_rules.txt) warning | $(grep -c 'PASS(G' $O/upg_grants.txt) grant checks | $(grep 'v2 schema tests' $O/upg_schema.txt)")
(cd backend && PYTHONPATH=$PWD ../.venv/bin/python $P/p10b/upg200_check.py $O/upg.json > $O/upg_check.txt 2>&1; step "QA upgrade: steps 2-8 (window, publish, recalculated)" $? "$(grep -c 'calculate 409 RULES_NEED_PUBLISHING' $O/upg_check.txt) calculates refused, $(grep -c 'try 409 RULES_NEED_PUBLISHING' $O/upg_check.txt) tries refused; $(grep 'runs written in the window' $O/upg_check.txt); $(grep '^publish 200' $O/upg_check.txt | cut -c1-110)")
(cd backend && PYTHONPATH=$PWD ../.venv/bin/python $P/p12/upg200_p12_after.py $O/upg.json > $O/upg_p12.txt 2>&1; step "QA upgrade: 0028 on a 2.0.0 library line (H11-H13)" $? "$(grep -c PASS $O/upg_p12.txt) of 3 PASS; $(grep 'scope_item unchanged' $O/upg_p12.txt)")
echo DONE >> $L
