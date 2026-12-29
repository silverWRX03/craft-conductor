# ROUND=ROUND5 bash round.sh tests...: waits for the new build, then the panel and the queue
cd /e/craft-conductor/results/v0.31.5/c1/C; PY=/e/craft-conductor/craft-conductor/.venv/Scripts/python.exe
until [ -e /e/craft-conductor/release-0.31.4-c10/${ROUND:-ROUND5} ]; do sleep 5; done
rm -f down.flag; sha256sum /e/craft-conductor/release-0.31.4-c10/craft-conductor-windows-x64.exe | cut -c1-12
$PY /e/craft-conductor/helpers/kit0315.py up C
FRESH=1 exec $PY run.py "$@"
