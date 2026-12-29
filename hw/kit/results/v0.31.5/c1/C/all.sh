# every C1 test from a clean start: bash all.sh [tests...]; REAL=1 for the real build
cd /e/craft-conductor/results/v0.31.5/c1/C; PY=/e/craft-conductor/craft-conductor/.venv/Scripts/python.exe
exec $PY run.py ${@:-1316 1238 1271 1385 1384 1219 1319 1330 1322 1320 1317 1303 1240 1409 1411 1321}
