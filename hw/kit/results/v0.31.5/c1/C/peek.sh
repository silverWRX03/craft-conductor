cd /e/craft-conductor/results/v0.31.5/c1/C; date +%T; O=$(ls -t /e/caches/tmp/claude/71025b7db5fcb501/9ce6fac5-84c5-454c-a53d-10386f9a67a7/tasks/*.output | head -1)
[ -f practice/results.jsonl ] && /e/craft-conductor/craft-conductor/.venv/Scripts/python.exe -X utf8 -c "
import json
for l in list(open('practice/results.jsonl',encoding='utf-8'))[-4:]:
    r=json.loads(l); print(r['id'],r['status'],len(r.get('checks',[])),'checks', '| cannot fail:',r.get('cant_fail') if r.get('cant_fail') else '-', '|' , r['evidence'][:900] if r['status']!='pass' else '')
"
L=$(ls -t practice/t*.log | head -1); echo "-- $L"; grep -n "FAIL\|CAN'T\|Error:\|FAILED\|OBSERVED" $L | cut -c1-900; grep -v "^    \|^$" $L | tail -${1:-2} | cut -c1-350
