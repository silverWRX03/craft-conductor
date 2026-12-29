#!/bin/bash
# run.sh <id> [<id>...]: the scripts one after the other, each with one command: python t<id>.py; the output in practice/t<id>.out
cd /e/craft-conductor/results/v0.31.5/c1/F
for id in "$@"; do python t$id.py > practice/t$id.out 2>&1; echo "$id: $(grep -E '^\[ *[0-9]+s\] === [0-9]+: ' practice/t$id.out | tail -1)$(grep -E '^[A-Za-z.]*(Error|Exception)' practice/t$id.out | tail -1 | cut -c1-200)"; done
