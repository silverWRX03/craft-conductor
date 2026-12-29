"""What takes the cursor away (wordsLate), and why a page that lost a file isn't opened again: every focus change with who made it, every request."""
import json, os, pathlib, subprocess, sys
p = pathlib.Path("tests/ui_lost_requests.cjs"); s = p.read_text(encoding="utf-8")
def put(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a); s = s.replace(a, b)
put("  const words = /", "  const seen = {}, now_ = Date.now();\n  const words = /")
put("""    const page = await context.newPage();
    page.on('pageerror'""", """    await context.addInitScript(() => {
      const log = window.__log = [], t0 = performance.now(), note = (...a) => log.push([Math.round(performance.now() - t0), ...a]);
      const say = (e) => e && e.tagName ? e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + '.' + String(e.className).slice(0, 30) + (e.closest && e.closest('label') ? ' "' + e.closest('label').textContent.trim().slice(0, 25) + '"' : '') : String(e);
      const who = () => (new Error().stack || '').split('\\n').slice(3, 9).map((x) => x.trim().replace(/https?:\\/\\/[^/]*\\//, '')).join(' < ');
      addEventListener('focusin', (e) => note('in', say(e.target)), true);
      const real = HTMLElement.prototype.focus;
      HTMLElement.prototype.focus = function (...a) { note('focus()', say(this), 'connected ' + this.isConnected, who()); return real.apply(this, a); };
      for (const [proto, name] of [[Element.prototype, 'replaceChildren'], [Element.prototype, 'remove'], [Element.prototype, 'replaceWith'], [Element.prototype, 'append']]) {
        const was = proto[name];
        proto[name] = function (...a) {
          const on = document.activeElement; const r = was.apply(this, a);
          if (on !== document.activeElement) note(name + ' took the focus from', say(on), 'to', say(document.activeElement), who());
          return r;
        };
      }
      const log2 = setInterval(() => { const a = say(document.activeElement); if (a !== window.__last) { window.__last = a; note('active', a); } }, 100);
    });
    const page = await context.newPage();
    page.on('pageerror'""")
put("""      assert.equal(await typed.evaluate((x) => x === document.activeElement), true);
""", """      if (!(await typed.evaluate((x) => x === document.activeElement))) seen.wordsLate = await v.page.evaluate(() => window.__log.slice(-60));
      assert.equal(await typed.evaluate((x) => x === document.activeElement), true);
""")
put("    let since = 0;\n", """    let since = 0;
    page.on('request', (r) => { if (r.resourceType() === 'document') (seen.opens = seen.opens || []).push([String(lost).slice(0, 60), Date.now() - now_]); });
    const d = [], born = Date.now(); (seen.opening = seen.opening || []).push(d);
    page.on('request', (r) => { if (!r.url().includes('/api/')) d.push([Date.now() - born, 'ask', r.resourceType(), new URL(r.url()).pathname]); });
    page.on('requestfailed', (r) => d.push([Date.now() - born, 'FAILED', r.resourceType(), new URL(r.url()).pathname, (r.failure() || {}).errorText]));
    page.on('response', (r) => { if (r.status() !== 200) d.push([Date.now() - born, 'status ' + r.status(), new URL(r.url()).pathname]); });
""")
put("  assert.deepEqual(failed, []);", """  require('node:fs').appendFileSync(process.env.LOST_DIAG, JSON.stringify({ failed, seen }) + '\\n');
  assert.deepEqual(failed, []);""")
p.write_text(s, encoding="utf-8", newline="\n")
out = pathlib.Path("diag.jsonl").resolve(); os.environ["LOST_DIAG"] = str(out)
for i in range(int(sys.argv[1])):
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_ui_lost_requests.py", "tests/test_ui_setup_cursor.py"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(i, r.returncode, r.stdout.strip().splitlines()[-1][:200], flush=True)
    if not out.exists(): print(r.stdout[-3000:].encode("ascii", "replace").decode()); break
for n, l in enumerate(out.read_text(encoding="utf-8").splitlines()):
    d = json.loads(l)
    if not d["failed"]: continue
    print("FAILED", n, json.dumps(d["failed"])[:300])
    print("   OPENED", json.dumps(d["seen"].get("opens")))
    if d["seen"].get("wordsLate"):
        for x in d["seen"]["wordsLate"]: print("   LOG", json.dumps(x)[:700])
    if any("Lost" in x.split(":")[0] or "lost" in x.split(":")[0] for x in d["failed"]):
        for k, o in enumerate(d["seen"].get("opening", [])):
            keep = [x for x in o if x[1] != "ask" or x[2] in ("document", "fetch") or x[3] in ("/i18n.js", "/style.css", "/app.js")]
            print("   OPENING", k, json.dumps(keep)[:1800])
