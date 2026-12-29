#!/bin/bash
# show.sh <id> : the check lines and results of a test's log, short
cd "$(dirname "$0")/${P:-practice}"; for i in "$@"; do echo "--- $i"; grep -aE "^[0-9:]{8} +(ok|NOT|FAILED|RESULT|took|quiet|still|page errors|FAILED)|FAILED" t$i.log | cut -c1-${W:-330} | tail -${N:-40}; done
