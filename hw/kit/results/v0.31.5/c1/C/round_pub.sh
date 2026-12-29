# the last run on the published build: one test at a time, each once the PC is quiet
cd /e/craft-conductor/results/v0.31.5/c1/C; PY=/e/craft-conductor/craft-conductor/.venv/Scripts/python.exe; H=/e/craft-conductor/servers/v0.31.3-win11/h811
q() { for i in $(seq 12); do $PY /e/craft-conductor/helpers/quiet.py 75 300 5 && return 0; done; echo "never quiet: stopped"; exit 1; }
signed() { [ -f $H/.craft-conductor/cloud/rclone.conf ] && [ ! -e $H-first ] || { echo "the sign-in isn't in my home: stopped"; exit 1; }; }
for t in ${A-1328d 1455 1427 1402 1404 1461}; do signed; q; DRIVE=1 $PY run.py $t 2>&1 | cut -c1-600; done
for t in ${B-1328 1331 1403}; do signed; q; DRIVE=1 FRESH=1 $PY run.py $t 2>&1 | cut -c1-600; done
for t in ${L-1238 1271 1385 1316 1317 1384}; do q; FRESH=1 $PY run.py $t 2>&1 | cut -c1-600; done
echo "round done $(date +%T)"
