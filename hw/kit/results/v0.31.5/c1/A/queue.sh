#!/bin/bash
# Runs the ids in queue.txt one after another (a line each, "id args"); lines can be added while it runs. Ends when it's empty.
cd "$(dirname "$0")"; D=${A_REAL:+.}; D=${D:-practice}
while [ -s queue.txt ]; do read -r id args < queue.txt; sed -i 1d queue.txt; [ -z "$id" ] && continue
  echo "$(date +%T) start $id $args" >> $D/queue.log; [ -s $D/t$id.log ] && cat $D/t$id.log >> $D/older-logs.txt; node t$id.js $args > $D/t$id.log 2>&1; rc=$?; echo "$(date +%T) end $id exit $rc" >> $D/queue.log; done
echo "$(date +%T) queue empty" >> $D/queue.log
