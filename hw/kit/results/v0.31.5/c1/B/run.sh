#!/bin/sh
# sh run.sh 1223 1270 ...   the tests one after the other; each one's log in practice\ (or here with REAL=1)
cd "$(dirname "$0")" || exit 1
out=practice; [ -n "$REAL" ] && out=.
for id in "$@"; do node run.js "$id" > "$out/t$id.log" 2>&1; tail -1 "$out/t$id.log" | cut -c1-900; done
