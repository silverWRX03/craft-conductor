# waits until the round's log has more than $1 "exit" lines, or is done or stopped (up to 9 min 40)
cd /e/craft-conductor/results/v0.31.5/c1/C; for i in $(seq 58); do l=practice/round_pub.log; [ $(grep -c " exit " $l) -gt $1 ] || grep -q "round done\|stopped" $l && break; sleep 10; done
date +%T; grep " exit \|done\|stopped" practice/round_pub.log | cut -c1-170; grep -h "FAIL\|CAN'T FAIL" practice/t{1328d,1455,1455s,1427,1402,1404,1461,1328,1331,1403}.log | cut -c1-300
