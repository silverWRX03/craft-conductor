cd /e/craft-conductor/results/v0.31.5
for n in $(seq 1 115); do
  left=""; for i in 1257 1288 1298 1301 1286 1287 1302 1431 1439 1435 1357 1356 1360 1421 1337; do grep -q "^kit-B-[0-9]* $i " gh/52528222116.txt || left="$left $i"; done
  [ -z "$left" ] && break
  tail -1 gh/52528222116.txt | grep -q "^run completed" && break
  sleep 30
done
echo "left:$left"; grep "^kit-B" gh/52528222116.txt | grep -v " pass" | cut -c1-400; tail -1 gh/52528222116.txt | cut -c1-500
