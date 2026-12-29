#!/bin/bash
# w.sh: wait up to 130 s for a new line in the queue's log, then show it and what the running script says
cd /e/craft-conductor/results/v0.31.5/c1/D; o=practice; [ "$PHASE" = real ] && o=.; n=$(wc -l < $o/queue.log); for i in $(seq 1 26); do [ $(wc -l < $o/queue.log) -gt $n ] && break; sleep 5; done
tail -n +$((n+1)) $o/queue.log; python /e/craft-conductor/helpers/mcslot.py show; f=$(ls -t $o/t*.log | head -1); echo "-- $f"; tail -4 $f | cut -c1-260; date +%T
