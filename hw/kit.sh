#!/bin/bash
# bash hw/kit.sh <tester> "<ids>": one tester's scripts on a borrowed GitHub computer, in the same places as on the PC they were written on (drive E:).
T=$1; IDS=$2; X=/e/craft-conductor; C=$X/results/v0.31.5/c1/$T; export PYTHONIOENCODING=utf-8 PYTHONUTF8=1
git fetch -q --depth 1 origin testing/hw-0315 && git checkout -q FETCH_HEAD -- hw/kit && echo "scripts of $(git rev-parse --short FETCH_HEAD)"  # (the newest ones: a job can wait for hours)
mkdir -p $X/results/v0.31.5/c1/$T/{practice,shots} $X/servers/v0.31.4-win11/gate-home/.craft-conductor/java $X/servers/_slots $X/release-0.31.4-c10 $X/craft-conductor /e/caches/tmp
cp -r hw/kit/* $X/; cp prog/craft-conductor-windows-x64.exe $X/release-0.31.4-c10/; [ -f prog/next.exe ] && mkdir -p $X/next && cp prog/next.exe $X/next/craft-conductor-windows-x64.exe; mkdir -p $X/wt-rel0315; cp -r src tests testing $X/wt-rel0315/
(cd $X/craft-conductor && echo '{"private":true}' > package.json && npm i --silent --no-audit --no-fund playwright@1.63.0 2>&1 | tail -n 2); (cd $X/bots && npm ci --silent --no-audit --no-fund 2>&1 | tail -n 2)
python -m venv $X/craft-conductor/.venv; (python $X/helpers/loopback_guard.py > /dev/null 2>&1 &)
cd $C; python $X/helpers/kit0315.py up $T || { tail -n 30 panel.out; exit 1; }
for id in $IDS; do echo "::group::$T $id"; date +%T
  if [ -f "$id" ]; then case $id in *.py) timeout 2400 python $id;; *.js) timeout 2400 node $id;; *) timeout 2400 bash $id;; esac 2>&1 | tail -n 40 | cut -c1-500; echo "::endgroup::"; continue; fi
  case $T in
    A) timeout 2400 node t$id.js > practice/t$id.log 2>&1;;
    B) timeout 5000 node run.js $id > practice/t$id.log 2>&1;;
    C) FRESH=0 timeout 2400 python run.py $id;;
    D) s=${id%%:*}; a=""; [[ $id == *:* ]] && a=$(echo "${id#*:}" | tr _ ' '); timeout 2400 node t$s.js $a > practice/t$s.log 2>&1;;
    E|F) timeout 2400 python t$id.py > practice/t$id.log 2>&1;;
  esac; echo "exit $?"; tail -n ${LINES_SHOWN:-60} practice/t${id%%:*}.log | cut -c1-700; echo "::endgroup::"; done
python $X/helpers/kit0315.py down $T; echo "==== results"; cut -c1-1500 practice/results.jsonl || true
