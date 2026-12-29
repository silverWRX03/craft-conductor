"""Why "signInSlowerByKeyboard" ran out of time once (run 52443995660): the same browser test over and over, with the times each page needed."""
import collections, os, pathlib, subprocess, sys
p = pathlib.Path("tests/ui_lost_requests.cjs"); s = p.read_text(encoding="utf-8")
def put(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a); s = s.replace(a, b)
put("  const words = /", "  const seen = [];\n  const words = /")
put("    for (const url of [words, auth]) {", """    const born = Date.now(), at_ = () => ((Date.now() - born) / 1000).toFixed(1);
    const d = { what: String(what), how: String(how).slice(0, 40), docs: [], auth: [], lost: [], friend: '-', stack: (new Error().stack.match(/at (?:Object\\.)?(\\w+) \\(/g) || []).join(' ') }; seen.push(d);
    page.on('request', (r) => { if (r.resourceType() === 'document') d.docs.push(at_()); if (/\\/api\\/auth$/.test(r.url())) d.auth.push(at_()); });
    page.on('requestfailed', (r) => { if (['script', 'stylesheet', 'document'].includes(r.resourceType())) d.lost.push(at_() + ' ' + new URL(r.url()).pathname + ' ' + (r.failure() || {}).errorText); });
    page.getByText(friend).waitFor({ timeout: 90000 }).then(() => { d.friend = at_(); }, () => {});
    for (const url of [words, auth]) {""")
put("  assert.deepEqual(failed, []);", """  require('node:fs').appendFileSync(process.env.LOST_DIAG, JSON.stringify({ failed, seen }) + '\\n');
  assert.deepEqual(failed, []);""")
p.write_text(s, encoding="utf-8", newline="\n")
out = pathlib.Path("diag.jsonl").resolve(); os.environ["LOST_DIAG"] = str(out)
bad = 0
for i in range(int(sys.argv[1])):
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_ui_lost_requests.py"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    bad += r.returncode != 0; print(i, r.returncode, r.stdout.strip().splitlines()[-1][:200], flush=True)
import json
worst = collections.Counter()
for n, l in enumerate(out.read_text(encoding="utf-8").splitlines()):
    d = json.loads(l)
    if d["failed"]: print("FAILED", n, d["failed"])
    for v in d["seen"]:
        again = len(v["docs"]) > 1 or v["lost"]
        slow = "auth" in v["what"] and v["friend"] != "-" and float(v["friend"]) > 18
        if again or slow or (d["failed"] and "auth" in v["what"]):
            print("  ", n, "opened at", v["docs"], "asked at", v["auth"], "there at", v["friend"], "lost", v["lost"][:4], v["what"][:16], v["how"][:30])
    worst["shown after (s): " + str(max([int(float(v["friend"])) for v in d["seen"] if "auth" in v["what"] and v["friend"] != "-"], default=-1))] += 1
print(dict(worst), "failed rounds:", bad)
