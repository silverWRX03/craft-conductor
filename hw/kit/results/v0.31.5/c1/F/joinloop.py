"""The friend's page that stays at "Loading the server's details…": Craft Conductor opened and closed N times on a friend's computer, as a person does; every request of its page is noted.
python joinloop.py [times] [friend] [--setup]   (--setup: each time the friend is new, sets the server "Test 1235 other" up first, and then closes and opens it)"""
from packlib import *

SETUP = "--setup" in sys.argv; A = [x for x in sys.argv[1:] if x != "--setup"]; N = int(A[0]) if A else 40; TAG = A[1] if len(A) > 1 else "tloop"; fr = Friend(TAG, fresh=SETUP)
if SETUP: w = kit.session(T); sid = server(w, "Test 1235 other"); w.post("/api/client", {"enabled": True}, sid=sid); LINK = w.post("/api/client/new-link", {"days": 1}, sid=sid)["links"]["local"]; b = Browser(); bad = 0
CODE = """const [url] = arg, out = [], t0 = Date.now(), at = () => Date.now() - t0, name = (r) => new URL(r.url()).pathname.split('/').slice(2).join('/') || '(page)';
    const on = {request: (r) => out.push([at(), 'asked', name(r)]), requestfailed: (r) => out.push([at(), 'FAILED', name(r), (r.failure() || {}).errorText]), requestfinished: async (r) => { const s = await r.response().catch(() => null); out.push([at(), 'came', name(r), s && s.status()]); }};
    for (const k in on) page.on(k, on[k]); let went = 'ok'; await page.goto(url, {timeout: 20000}).catch((e) => { went = String(e.message).split('\\n')[0].replace(/http\\S+/g, '<page>'); });
    const fine = await page.waitForFunction(() => !/Loading the server/.test((document.querySelector('#join') || {innerText: 'Loading the server'}).innerText) && !!document.querySelector('#join .card'), null, {timeout: 12000}).then(() => true, () => false); const ms = at();
    await page.waitForTimeout(300); for (const k in on) page.off(k, on[k]); let again = null;
    if (!fine) { await page.reload({timeout: 15000}).catch(() => null); again = await page.waitForFunction(() => !!document.querySelector('#join .card'), null, {timeout: 12000}).then(() => true, () => false); }
    return {went, fine, ms, out, again}"""
try:
    for i in range(N):
        if SETUP: fr.quit(); fr = Friend(TAG, fresh=True); fr.join(LINK); fr.open(b); fr.add(b)
        fr.quit(); u = fr.join(); r = b.js(CODE, [u]); not_there = sorted({x[2] for x in r["out"] if x[1] == "asked"} - {x[2] for x in r["out"] if x[1] == "came"})
        failed = [x for x in r["out"] if x[1] == "FAILED"]
        if not r["fine"] or failed or r["went"] != "ok" or i % 10 == 0: say(i + 1, "fine" if r["fine"] else "STUCK", r["ms"], "ms;", r["went"], "; failed:", failed, "; asked and never came:", not_there, "; after a reload fine:", r["again"])
        if not r["fine"]: bad += 1; [print("      ", x) for x in r["out"]]
    say(f"stuck {bad} of {N}")
finally: b.close(); fr.quit()
