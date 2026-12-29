#!/bin/bash
# queue.sh <script> ... : one after another, each with its own log; a line per script in queue.log. "t1258:a_b" passes a and b.
# (while down.flag is here, a new build is being put in its place: nothing starts until the flag is gone)
cd /e/craft-conductor/results/v0.31.5/c1/D; out=practice; [ "$PHASE" = real ] && out=.
for x in "$@"; do while [ -e down.flag ]; do sleep 3; done; s=${x%%:*}; a=""; l=$s; [[ $x == *:* ]] && { a=$(echo "${x#*:}" | tr _ ' '); l=$s-${x#*:}; }
  python /e/craft-conductor/helpers/quiet.py 85 240 5 > /dev/null 2>&1  # (a PC that is busy for minutes makes the panel answer late)
  timeout 3000 node $s.js $a > $out/$l.log 2>&1; rc=$?; echo "$(date +%T) $s $a exit $rc | OK $(grep -c '] OK ' $out/$l.log) BAD $(grep -c '] BAD' $out/$l.log) $(grep -m1 FAILED $out/$l.log | cut -c1-200)" >> $out/queue.log; done
