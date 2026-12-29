#!/bin/bash
# run.sh <id>...: the tests one after another; output in practice/<id>.out (or real/ with CC_PHASE=real)
cd /e/craft-conductor/results/v0.31.5/c1/E; o=practice; [ "$CC_PHASE" = real ] && o=real; mkdir -p $o
for n in "$@"; do timeout ${T:-1500} python t$n.py > $o/$n.out 2>&1; r=$?; echo "exit $r" >> $o/$n.out; echo "$n exit $r: $(grep '===' $o/$n.out | tail -1 | cut -c1-200)"; done
