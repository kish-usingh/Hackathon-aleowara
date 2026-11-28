#!/usr/bin/env bash
# Runs every check and stores evidence under results/ (tests live in tests/, outputs in results/).
set -u
cd "$(dirname "$0")"
PY="${PY:-python3}"
[ -x ../.venv/bin/python ] && PY=../.venv/bin/python
R=results; rm -rf $R/test_output $R/benchmark $R/exports $R/samples $R/workflow_demo; mkdir -p $R/test_output $R/benchmark $R/exports $R/samples $R/screenshots

echo "== pytest ==";           $PY -m pytest -v --junitxml=$R/test_output/junit.xml 2>&1 | tee $R/test_output/pytest_output.txt | tail -5
echo "== benchmark (60 practice decisions vs rule-derived oracle) =="
$PY -m ripple benchmark --out $R/benchmark 2>&1 | tee $R/benchmark/benchmark_summary.txt
echo "== practice run export =="; mkdir -p $R/exports/practice
$PY -m ripple run --out $R/exports/practice > $R/exports/practice/run_log.txt 2>&1; tail -1 $R/exports/practice/run_log.txt
echo "== jury-style unseen file =="; mkdir -p $R/exports/jury_style
$PY -m ripple run --decisions tests/fixtures/jury_style_sample.csv --out $R/exports/jury_style | tee $R/exports/jury_style/run_log.txt
echo "== redaction samples (same decisions, two clearances) =="
$PY -m ripple inbox E026 > $R/samples/inbox_E026_internal_clearance.txt
$PY -m ripple inbox E023 > $R/samples/inbox_E023_confidential_clearance.txt
echo "== ambiguity analysis (how much each alternative reading would change) =="; $PY scripts/ambiguity_analysis.py > $R/ambiguity_analysis.txt; head -1 $R/ambiguity_analysis.txt
echo "== data check =="; $PY -m ripple check-data | tee $R/test_output/check_data.txt
echo "== refund demo data check =="; $PY -m ripple check-data data/PS02_refund_demo.xlsx | tee $R/test_output/check_data_refund_demo.txt | tail -2
echo "== evaluation evidence (executes every scenario) =="; $PY -m ripple report --out $R/evaluation_report.md | tail -2
echo "== runtime self-check ==";  $PY -m ripple selfcheck | tee $R/test_output/selfcheck.txt | tail -3
echo "== approval + email workflow demo (propose -> approve -> emails -> confirm -> acknowledge -> reverse) =="
$PY -m ripple demo --out $R/workflow_demo | tail -22
echo done
