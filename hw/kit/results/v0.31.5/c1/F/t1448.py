"""1448 (#811): the control panel in Spanish on a phone; the connection drops for one to two seconds while the page loads, ten times and more, earlier and later. Each time the page opens by itself,
in its language and with its style: within 15 seconds, or, when it had opened itself again three times within a minute already, once that minute is over."""
from flib import *
quiet(85, 240); t = Test(1448); d = Devices(); N = "t1448-phone"
GAP = """const [after, off, wait] = arg, c = page.context(); let mine = true; const lost = [], own = [], fail = (r) => lost.push(new URL(r.url()).pathname), doc = (r) => { if (r.isNavigationRequest() && r.frame() === page.mainFrame()) { if (mine) mine = false; else own.push(Date.now()); } };
    const soon = (p) => Promise.race([p.catch(() => false), new Promise((k) => setTimeout(() => k(false), 5000))]);
    const whole = () => soon(page.evaluate(() => { const l = document.querySelector('#login-label'); return !window.pageLost && !!l && l.getClientRects().length > 0 && l.innerText === 'Contraseña' && document.body.innerText.includes('¿Te han invitado?')
        && [...document.styleSheets].length === 3 && [...document.styleSheets].every((s) => { try { return s.cssRules.length > 0; } catch (_) { return false; } }) && getComputedStyle(document.body).fontFamily.includes('Roboto'); }));
    page.on('requestfailed', fail); page.on('request', doc); const came = after < 0 ? page.waitForResponse((r) => r.request().isNavigationRequest(), {timeout: 20000}).catch(() => null) : null; page.reload({waitUntil: 'commit'}).catch(() => null); if (came) await came; else await page.waitForTimeout(after); await c.setOffline(true); await page.waitForTimeout(off); await c.setOffline(false);
    const on = Date.now(); let fine = null; while (Date.now() - on < wait * 1000) { if (await whole()) { fine = Date.now(); break; } await page.waitForTimeout(150); }
    if (fine) { await page.waitForTimeout(1200); if (!await whole()) fine = null; } page.off('requestfailed', fail); page.off('request', doc); return {on, fine, own, lost: [...new Set(lost)]}"""
try:
    d.open(N, phone=True, fresh=True); d.js("await page.addInitScript(() => { try { localStorage.setItem('craft-conductor-lang', 'es'); } catch (_) {} })", None, N); d.goto(N); d.js("await page.getByText('¿Te han invitado?').waitFor()", None, N)
    before, tries, late = [], [], 0; moments = [20, 40, 60, 90, 30, 140, 200, 300, 50, 450]
    while len(tries) < 10 or (late == 0 and len(tries) < 18):   # (after the ten: scripts lost quickly one after the other, until the page has to wait)
        after, off = (moments[len(tries)] if len(tries) < 10 else -1), (1000, 1500, 2000)[len(tries) % 3]
        r = d.js(GAP, [after, off, 100], N); before = [x for x in before if x < r["on"]]; recent = [x for x in before if r["on"] - x < 60000]
        # (the page itself lost: the browser shows its own error page and loads again when the connection is back. That isn't the page's doing, so it doesn't count as "opened itself again")
        by_browser = "/" in r["lost"] and not any(x.endswith((".js", ".css")) for x in r["lost"]); r["own"] = [] if by_browser else r["own"]
        took = None if r["fine"] is None else round((r["fine"] - r["on"]) / 1000, 1); limited = len(recent) >= 3 and bool(r["own"]) and took is not None and took > 5
        limit = 15 if len(recent) < 3 else round(max(0, before[-3] + 60000 - r["on"]) / 1000 + 15, 1); late += limited; before += r["own"]
        tries.append({"after ms": after if after >= 0 else "as soon as the page itself is there", "off ms": off, "files lost": len(r["lost"]), "opened itself again": len(r["own"]), "by the browser": by_browser, "whole after s": took, "at the latest": limit}); say("  ", tries[-1])
    bad = [x for x in tries if x["whole after s"] is None or x["whole after s"] > x["at the latest"]]; t.eq(f"{len(tries)} gaps while the page loads: the ones after which it wasn't whole in time, in Spanish and with its style", len(bad), 0)
    if bad: t.note("these", bad)
    t.eq("gaps that lost files of the page: at least five of them", sum(x["files lost"] > 0 for x in tries) >= 5, True); t.eq("the page opened itself again after at least three of them", sum(x["opened itself again"] > 0 for x in tries) >= 3, True)
    most = max(sum(1 for y in before if x <= y < x + 59000) for x in before) if before else 0; t.eq("it never opened itself again more than three times in a minute", 0 < most <= 3, True)
    t.eq("at least once it had to wait for the minute to be over, and was whole then", late >= 1, True); t.note("each gap", [[x["after ms"], x["off ms"], x["files lost"], x["opened itself again"], x["whole after s"]] for x in tries]); d.shot("1448-end", N)
    t.eq("errors on the page", [x for x in d.js("return S.errors", None, None) if "is not defined" not in x and "of undefined" not in x and "of null" not in x], []); t.done()
finally: d.close()
