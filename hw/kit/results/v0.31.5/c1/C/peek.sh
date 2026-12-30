# waits up to 170 s for something new in the round's log or among my fetched GitHub results, then prints both, short
cd /e/craft-conductor/results/v0.31.5; f() { cat c1/C/practice/round_pub.log | grep -v "^quiet" | cut -c1-230; for r in $(ls gh/52643139614/kit-C-*/practice/results.jsonl 2>/dev/null); do /e/craft-conductor/craft-conductor/.venv/Scripts/python.exe -X utf8 -c "
import json,sys
for l in open(sys.argv[1],encoding='utf-8'):
    x=json.loads(l); print(sys.argv[1].split('/')[2],x['id'],x['status'],x['exe'],len(x['checks']),x.get('cant_fail') or '')" $r; done; }
a=$(f); for i in $(seq ${N:-16}); do sleep 10; b=$(f); [ "$a" != "$b" ] && break; done; echo "$b"; tail -1 gh/52643139614.txt | cut -c1-90; date +%T
