cd /e/craft-conductor/results/v0.31.5/c1/C; PY=/e/craft-conductor/craft-conductor/.venv/Scripts/python.exe
until grep -q "1319 exit" "/e/caches/tmp/claude/71025b7db5fcb501/9ce6fac5-84c5-454c-a53d-10386f9a67a7/tasks/b87daadpc.output"; do sleep 5; done
$PY clean.py test-1219 test-1238 test-1271; $PY run.py 1316 1238 1271 1384 1219 1330 1322 1320 1317 1303 1240 1409 1411 1321
