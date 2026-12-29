"""1454 (#818): the friend's page ("Set up Minecraft") opens itself again when one of its files got lost, on its own and not more than three times a minute.
Each file is lost once, as when Windows has no socket room for a moment (the browser never gets an answer); then every one of four loads in a row loses a script."""
from packlib import *
t = Test(1454); FILES = ["join.js", "i18n.js", "rich.js", "pager.js", "style.css", "craft-conductor-theme.css", "craft-conductor-modern.css"]
fr = Friend("t1454"); b = Browser(); w = kit.session(T); sid = server(w, "Test 1410", minecraft="26.1.2", properties={"white-list": "true"}); w.post("/api/client", {"enabled": True}, sid=sid)
CODE = """const [url, file, times, wait] = arg; let t0 = Date.now(); const at = () => Math.round((Date.now() - t0) / 100) / 10, loads = []; let lost = 0; const doc = (r) => { if (r.isNavigationRequest() && r.frame() === page.mainFrame()) loads.push(at()); };
    const soon = (p) => Promise.race([p.catch(() => false), new Promise((k) => setTimeout(() => k(false), 5000))]);
    const whole = () => soon(page.evaluate(() => !!document.querySelector('#join .card') && !/Loading the server/.test(document.querySelector('#join').innerText) && !window.pageLost && [...document.styleSheets].length === 3 && [...document.styleSheets].every((s) => { try { return s.cssRules.length > 0; } catch (_) { return false; } })));
    await page.goto('about:blank'); page.on('request', doc); await page.route((u) => u.pathname.endsWith('/' + file), (r) => lost < times && r.request().resourceType() !== 'fetch' ? (lost++, r.abort('connectionfailed')) : r.continue());  // (the page's own question whether the file is back is let through)
    t0 = Date.now();  // (from the moment the page is opened)
    await page.goto(url, {timeout: 20000}).catch(() => null); let fine = null; while (Date.now() - t0 < wait * 1000) { if (lost >= times && await whole()) { fine = at(); break; } await page.waitForTimeout(100); }
    await page.waitForTimeout(3000); const still = await whole(), title = await page.locator('h1').first().innerText({timeout: 3000}).catch(() => ''); await page.unrouteAll({behavior: 'ignoreErrors'}); page.off('request', doc); const n = loads.length;
    await soon(page.evaluate(() => { try { sessionStorage.removeItem('craft-conductor-page-lost'); } catch (_) {} })); return {fine, still, title, loads, lost}"""
try:
    fr.join(invite(w, sid)); u = fr.url(); fr.open(b); NAME = b.text("h1")
    t.eq("the page without a loss is for", NAME, "Test 1410")
    for f in FILES:
        r = b.js(CODE, [u, f, 1, 40]); say("  ", f, r); t.eq(f"{f} lost once: [whole by itself, stays so, its title, how often it loaded]", [r["fine"] is not None and r["fine"] < 15, r["still"], r["title"], len(r["loads"])], [True, True, NAME, 2])
    r = b.js(CODE, [u, "join.js", 4, 110]); say("  ", r); x = r["loads"]
    t.eq("join.js lost four times in a row: [whole by itself, its title, how often it loaded]", [r["fine"] is not None, r["title"], len(x)], [True, NAME, 5])
    t.ok("then the fourth time it opens itself again waits until the first is a minute old (seconds between them)", lambda v: 59 <= v <= 66, round(x[4] - x[1], 1) if len(x) == 5 else -1); t.note("when it loaded, in seconds", x)
    fr.open(b); r = fr.add(b); t.eq("after all that Minecraft is set up from the page", r["ends"], [["Prism Launcher", "ready"]]); t.eq("errors on the page", [e for e in b.js("return S.errors", None, None) if "is not defined" not in e], []); t.done()
finally: b.close(); fr.quit()
