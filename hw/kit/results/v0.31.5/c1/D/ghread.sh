#!/bin/bash
# ghread.sh <run>: my jobs of that run on GitHub's computers: true and false checks per script, and what isn't a pass
cd /e/craft-conductor/results/v0.31.5/gh/$1 || exit 1
for f in $(ls -d kit-D-* | sort -t- -k3 -n | while read k; do ls $k/practice/t*.log 2>/dev/null; done); do [ -s "$f" ] || continue; echo "$(echo $f | sed 's/kit-D-//; s/.practice//') OK $(grep -c '] OK ' $f) BAD $(grep -c '] BAD' $f) $(grep -m1 ' FAILED: ' $f | cut -c1-230)"; grep '] BAD' $f | cut -c1-420; done
