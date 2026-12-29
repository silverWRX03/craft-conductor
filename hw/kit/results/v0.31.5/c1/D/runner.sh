#!/bin/bash
# runner.sh: runs the scripts named in practice/todo.txt, a line each (t1258:d_e), first to last; new lines may be added meanwhile. Ends 20 minutes after the last.
cd /e/craft-conductor/results/v0.31.5/c1/D; o=practice; [ "$PHASE" = real ] && o=.; idle=0
while [ $idle -lt 240 ]; do x=$(head -1 $o/todo.txt 2>/dev/null); if [ -z "$x" ]; then idle=$((idle+1)); sleep 5; continue; fi; idle=0; sed -i 1d $o/todo.txt; [ "$x" = END ] && break; bash queue.sh "$x"; done
