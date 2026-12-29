#!/bin/sh
# sh wait.sh 1287 : waits (at most 170 s) for that test's result, then shows its log without the long lines
cd "$(dirname "$0")/practice" || exit 1
for i in $(seq 1 26); do grep -q " RESULT " "t$1.log" 2>/dev/null && break; sleep 5; done
date +%T; tail -n "${2:-30}" "t$1.log" | cut -c1-"${3:-420}"
