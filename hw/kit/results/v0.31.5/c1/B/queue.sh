#!/bin/sh
# sh queue.sh   takes the ids in practice\queue one after the other ("dry 1229" = a rehearsal without a CurseForge key); ends at "end".
# Never two at once: it waits for a run.sh that still works. practice\hold: nothing new is started.
cd "$(dirname "$0")" || exit 1
while [ ! -e practice/first-batch-over ]; do sleep 5; done
while :; do
  if [ -e practice/hold ] || [ ! -s practice/queue ]; then sleep 5; continue; fi
  line=$(head -1 practice/queue); sed -i 1d practice/queue; set -- $line
  case "$1" in
    end) echo "QUEUE over"; exit 0;;
    dry) echo "$(date +%T) dry $2"; DRY=1 node run.js "$2" > "practice/dry$2.log" 2>&1; echo "dry $2: $(grep RESULT practice/dry$2.log | tail -1 | cut -c1-700)";;
    '') ;;
    *) echo "$(date +%T) $1"; node run.js "$1" > "practice/t$1.log" 2>&1; echo "$1: $(grep 'RESULT\|HELD' practice/t$1.log | tail -1 | cut -c1-700)";;
  esac
done
