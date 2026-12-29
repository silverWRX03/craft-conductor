#!/bin/sh
# sh next.sh <n> : waits (at most 170 s) until the running batch has n results, then shows results, bad checks, checks that can't fail, and stops
cd "$(dirname "$0")/practice" || exit 1
o=/e/caches/tmp/claude/71025b7db5fcb501/9ce6fac5-84c5-454c-a53d-10386f9a67a7/tasks/$(cat ../batch.id).output
for i in $(seq 1 26); do [ "$(grep -c RESULT "$o")" -ge "$1" ] && break; sleep 5; done
date +%T; grep -c RESULT "$o"; f=$(ls -t t*.log | head -1); echo "now: $f"; tail -3 "$f" | cut -c1-260
for g in $(ls -t t*.log | head -"${2:-2}"); do grep -HE "BAD|CAN'T|STOPPED|not seen:|RESULT|never for" "$g" | cut -c1-700; done
