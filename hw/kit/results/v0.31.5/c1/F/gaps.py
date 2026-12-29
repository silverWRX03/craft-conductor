"""How often a gap in the connection while the control panel loads leaves the page blank or in English (found with 1310): a phone-sized Edge in Spanish on the
sign-in page, scripts kept by the browser from the visit before (kept) or not (first visit), without a brake or at 4G speed (the browser's own "Fast 4G": 9 Mbit/s, 165 ms).
python gaps.py [tries for each moment]"""
from flib import *
N = int(sys.argv[1]) if len(sys.argv) > 1 else 1; d = Devices(); out = []; quiet(85, 300)
try:
    d.open("gaps", phone=True, fresh=True); d.js("await page.addInitScript(() => { try { localStorage.setItem('craft-conductor-lang', 'es'); } catch (_) {} }); S.g = await page.context().newCDPSession(page); await S.g.send('Network.enable')", None, "gaps")
    ONE = """const [kept, speed, part, off, usual] = arg, wait = (ms) => new Promise((k) => setTimeout(k, ms));
        const line = speed === '4G' ? {latency: 165, downloadThroughput: 9e6 / 8 * 0.9, uploadThroughput: 1.5e6 / 8 * 0.9} : {latency: 0, downloadThroughput: -1, uploadThroughput: -1};
        const net = (offline) => S.g.send('Network.emulateNetworkConditions', {offline, ...line});
        const words = () => page.locator('body').innerText().catch(() => ''), there = (w) => w.includes('Emparejar') || w.includes('Contraseña') && w.includes('invitado');
        const until = async (ms) => { const t = Date.now(); let w = ''; while (Date.now() - t < ms) { w = await words(); if (there(w)) return [Date.now() - t, w]; await wait(50); } return [-1, w]; };
        await net(false); await page.goto('about:blank'); await page.goto(S.base, {timeout: 90000}); await until(30000);
        if (!kept) await S.g.send('Network.clearBrowserCache'); await page.evaluate(() => sessionStorage.removeItem('craft-conductor-page-lost'));  // (each try is a page of its own: at most 3 loads again in a minute, #811)
        const loads = []; const doc = (r) => { if (r.isNavigationRequest() && r.frame() === page.mainFrame()) loads.push(Date.now()); }; page.on('request', doc); const lost = []; const note = (r) => lost.push(new URL(r.url()).pathname); page.on('requestfailed', note); const t0 = Date.now();
        const going = page.reload({waitUntil: 'commit', timeout: 60000}).then(() => 'came', () => 'did not come');
        if (part === null) { await going; const [ms] = await until(60000); page.off('requestfailed', note); page.off('request', doc); return {usual: ms < 0 ? -1 : Date.now() - t0}; }
        await wait(part * usual); await net(true); await wait(off); await net(false); const first = await going, [ms, w] = await until(15000), at15 = loads.length; const later = ms < 0 ? (await until(45000))[0] : 0; page.off('requestfailed', note); page.off('request', doc);
        const scripts = lost.filter((x) => x.endsWith('.js')).length;
        return {first, loads: at15 - 1, later: later > 0 ? 15 + later / 1000 : later, scripts, lostWords: lost.filter((x) => x.endsWith('es.json')).length, seconds: ms / 1000, ends: ms >= 0 ? 'fine' : /Sign in|Password|PIN/.test(w) ? 'in English' : w.trim() && w.trim() !== 'Skip to main content' ? 'other: ' + w.replace(/\\s+/g, ' ').slice(0, 100) : 'blank'}"""
    d.js("S.base = arg", BASE_URL + "/", "gaps")
    for speed in ("no brake", "4G"):
        for kept in (True, False):
            usual = sorted(d.js(ONE, [kept, speed, None, 0, 0], "gaps")["usual"] for _ in range(3))[1]; say(f"{speed}, scripts {'kept' if kept else 'not kept'}: the page is there after {usual} ms")
            for off in (1000, 2000):
                for part in (0.1, 0.25, 0.4, 0.55, 0.7, 0.85):
                    for _ in range(N):
                        r = d.js(ONE, [kept, speed, part, off, usual], "gaps"); r.update(speed=speed, kept=kept, part=part, off=off, usual=usual); out.append(r); say("  ", part, off, r["first"], "scripts lost", r["scripts"], "->", r["ends"], r["seconds"], "| loaded again", r["loads"], "| fine later, after s:", r["later"])
    # a file that can't be had for two minutes: how often the page opens itself again
    LONG = """const [what] = arg, loads = [], doc = (r) => { if (r.isNavigationRequest() && r.frame() === page.mainFrame()) loads.push(Date.now()); }; await S.g.send('Network.emulateNetworkConditions', {offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1});
        await page.goto(S.base); page.on('request', doc); await page.route((u) => u.pathname === what, (r) => r.abort()); const t0 = Date.now(); await page.reload({waitUntil: 'commit'}); await page.waitForTimeout(130000);
        const seen = (await page.locator('body').innerText().catch(() => '')).replace(/\\s+/g, ' ').slice(0, 300); await page.unrouteAll({behavior: 'ignoreErrors'}); let back = -1; const t1 = Date.now();
        while (Date.now() - t1 < 90000) { const w = await page.locator('body').innerText().catch(() => ''); if (w.includes('Contraseña')) { back = (Date.now() - t1) / 1000; break; } await page.waitForTimeout(500); }
        page.off('request', doc); const at = loads.map((x) => Math.round((x - t0) / 100) / 10).slice(1); return {at, most: Math.max(0, ...at.map((x) => at.filter((y) => y >= x && y < x + 60).length)), seen, back}"""
    for what in ("/app.js", "/style.css", "/i18n/es.json"):
        r = d.js(LONG, [what], "gaps"); say(f"{what} can't be had for 130 s: loaded again after s", r["at"], "| most in a minute:", r["most"], "| the page then:", r["seen"], "| fine by itself after s:", r["back"]); out.append({"long": what, **r})
finally:
    d.close(); (OUT / "gaps.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
say("==== in how many of how many tries")
for speed in ("no brake", "4G"):
    for kept in (True, False):
        for off in (1000, 2000):
            x = [r for r in out if "long" not in r and (r["speed"], r["kept"], r["off"]) == (speed, kept, off)]; c = {}
            for r in x: c[r["ends"]] = c.get(r["ends"], 0) + 1
            print("   most loads again in one try:", max([r["loads"] for r in x] or [0]), "| tries that loaded again:", sum(r["loads"] > 0 for r in x), "| not fine after 60 s:", sum(r["ends"] != "fine" and r["later"] < 0 for r in x))
            say(f"{speed}, scripts {'kept' if kept else 'first visit'}, gap {off / 1000:g} s: {len(x)} tries:", c)
