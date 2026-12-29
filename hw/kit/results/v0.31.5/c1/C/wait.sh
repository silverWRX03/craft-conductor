# waits up to 172 s for a new result or a FAIL; prints only what's new
cd /e/craft-conductor/results/v0.31.5/c1/C; F=practice/results.jsonl; n=$(wc -l < $F 2>/dev/null || echo 0); f=$(cat practice/t*.log | grep -c "FAIL\|CAN'T\|^[A-Za-z]*Error:"); e=$((SECONDS+172))
while [ $SECONDS -lt $e ]; do
  m=$(wc -l < $F 2>/dev/null || echo 0); g=$(cat practice/t*.log | grep -c "FAIL\|CAN'T\|^[A-Za-z]*Error:")
  if [ "$m" != "$n" ] || [ "$g" -gt "$f" ]; then bash peek.sh 2 | cut -c1-1500; exit; fi; sleep 4
done; echo "$(date +%T) nothing new; $(ls -t practice/t*.log | head -1): $(grep -v '^    \|^$' $(ls -t practice/t*.log | head -1) | tail -1 | cut -c1-160)"
