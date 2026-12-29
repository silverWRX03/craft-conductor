"""1310: the page's words, or what the sign-in page asks first, get lost: the page opens by itself, in its language, with everything."""
from flib import *
from relay import Relay
quiet(85, 240); t = Test(1310); w = kit.session(T); d = Devices(); old = password(); PHONE_URL = f"http://localhost:{PORT + 2}"; relay = Relay(PORT + 2, ("127.0.0.1", PORT), other_device=True)
EN, ES = "Invited? Sign in with your username", "¿Te han invitado? Inicia sesión con tu nombre de usuario"
sign_in = lambda n: d.js("return {label: await page.locator('#login-label').innerText(), under: await page.locator('#login-passkey button').allInnerTexts(), hint: await page.locator('#login-hint').innerText()}", None, n)
try:
    # a browser in Spanish, chosen under Craft Conductor settings, Language; signed out
    d.open("t1310-pc", fresh=True); d.goto("t1310-pc"); d.signin("t1310-pc", old); d.settings("t1310-pc", "Appearance")
    d.js("await Promise.all([page.waitForEvent('load'), page.getByLabel('Language').selectOption('es')]); await page.locator('#logout').waitFor()", None, "t1310-pc"); d.signout("t1310-pc")
    # the developer tools' "Block request URL" is this same call to the browser
    d.js("S.cdp = await page.context().newCDPSession(page); await S.cdp.send('Network.enable'); await S.cdp.send('Network.setBlockedURLs', {urls: ['*/i18n/es.json']}); S.lost = []; page.on('requestfailed', (r) => S.lost.push(new URL(r.url()).pathname + ' ' + r.failure().errorText))", None, "t1310-pc")
    t0 = time.time(); d.js("await page.reload(); await page.locator('#login-passkey .link-btn').waitFor()", None, "t1310-pc"); took = time.time() - t0
    t.ok("i18n/es.json blocked and reloaded: the browser's network list says", lambda v: len(v) >= 2 and all(x.startswith("/i18n/es.json") for x in v), d.js("return S.lost", None, None))
    s = sign_in("t1310-pc"); t.ok("the sign-in page came, in English", lambda v: v["label"] == "Password" and EN in v["under"] and "Forgot it?" in v["hint"], s); t.note("seconds until it was there", round(took, 1)); d.shot("1310-blocked", "t1310-pc")
    d.js("await S.cdp.send('Network.setBlockedURLs', {urls: []}); await page.reload(); await page.locator('#login-passkey .link-btn').waitFor(); await page.waitForTimeout(1500)", None, "t1310-pc")
    t.ok("the block taken away and reloaded: it's in Spanish", lambda v: v["label"] == "Contraseña" and ES in v["under"], sign_in("t1310-pc")); d.shut("t1310-pc")

    # a PIN and a passkey (a browser's own test authenticator stands for the fingerprint reader)
    pin = "".join(__import__("secrets").choice("0123456789") for _ in range(6)); w.post("/api/auth/change", {"mode": "pin", "secret": pin}); m.save_session(w)
    d.open("t1310-key", fresh=True); d.goto("t1310-key"); d.signin("t1310-key", pin)
    d.js("""S.key = await page.context().newCDPSession(page); await S.key.send('WebAuthn.enable'); await S.key.send('WebAuthn.addVirtualAuthenticator', {options: {protocol: 'ctap2', transport: 'internal', hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true}})""", None, "t1310-key")
    d.settings("t1310-key"); d.js("""const b = page.getByRole('button', {name: 'Add fingerprint or face sign-in on this device'}).first();
        if (!await b.isVisible()) for (const s of await page.locator('#main button').all()) if (/Sign-in/.test(await s.innerText())) { await s.click(); break; }
        await b.click(); await page.getByText('Fingerprint or face sign-in added on this device').waitFor()""", None, "t1310-key"); d.shut("t1310-key")

    # the phone: another device for the panel (through a relay that says so, as a reverse proxy does), in Spanish
    d.open("t1310-phone", phone=True, fresh=True, origin=PHONE_URL); d.js("await page.addInitScript(() => { try { localStorage.setItem('craft-conductor-lang', 'es'); } catch (_) {} })", None, "t1310-phone")
    ALL = {"label": "PIN", "under": ["Entrar con huella o rostro", ES, "Emparejar con un código"]}
    everything = lambda v: v["label"] == ALL["label"] and v["under"] == ALL["under"]
    d.goto("t1310-phone", base=PHONE_URL); d.js("await page.getByText(arg).waitFor()", ALL["under"][2], "t1310-phone")
    t.ok("the phone's sign-in page without a gap has", everything, sign_in("t1310-phone")); d.shot("1310-phone", "t1310-phone")
    def gap(after, off):
        """after < 0: the Wi-Fi goes off first and then the page is reloaded (the test's own order); else it goes off so many ms into the reload. On again after ``off`` ms.
        What the page has at the latest 20 seconds after that: words, seconds, and what got lost."""
        r = d.js("""const [after, off] = arg, c = page.context(); S.lost = []; const note = (r) => S.lost.push(new URL(r.url()).pathname); page.on('requestfailed', note); await page.evaluate(() => sessionStorage.removeItem('craft-conductor-page-lost'));  // (each try as on a page of its own; the limit of three loads again in a minute is gaplimit.py's)
            if (after < 0) await c.setOffline(true);
            const going = page.reload({waitUntil: 'commit'}).then(() => 'came', (e) => 'did not come (' + (e.message.match(/ERR_\\w+/) || ['?'])[0] + ')');
            if (after >= 0) { await page.waitForTimeout(after); await c.setOffline(true); }
            await page.waitForTimeout(off); await c.setOffline(false); const on = Date.now(), first = await going; let secs = -1, words = '';
            while (Date.now() - on < 20000) { words = await page.locator('body').innerText().catch(() => ''); if (words.includes('Emparejar con un código')) { secs = (Date.now() - on) / 1000; break; } await page.waitForTimeout(200); }
            page.off('requestfailed', note); return {first, seconds: Math.round(secs * 10) / 10, words: words.replace(/\\s+/g, ' ').slice(0, 300), lost: [...new Set(S.lost)]}""", [after, off], "t1310-phone")
        r["page"] = sign_in("t1310-phone") if r["seconds"] >= 0 else None
        r["ends"] = "everything, in Spanish" if r["page"] and everything(r["page"]) else "in English" if "Pair with a code" in r["words"] else "blank" if not r["words"].strip() or r["words"].strip() == "Skip to main content" else "not all there: " + r["words"]
        say("  ", after, off, short({k: v for k, v in r.items() if k != "page"}, 500))
        if r["ends"] != "everything, in Spanish": d.shot(f"1310-gap-{after}-{off}", "t1310-phone")
        d.goto("t1310-phone", base=PHONE_URL); d.js("await page.getByText(arg).waitFor()", ALL["under"][2], "t1310-phone"); return r
    own = [[off, (r := gap(-1, off))["ends"], r["seconds"]] for off in (1000, 1500, 2000, 1000, 2000)]
    t.ok("Wi-Fi off, reload, on again [after ms, the page then, seconds after it was on]", lambda v: len(v) == 5 and all(x[1] == "everything, in Spanish" and 0 <= x[2] <= 15 for x in v), own)
    seen = {}
    for after in (0, 20, 30, 60, 100, 120, 200, 300, 450):
        for off in (1000, 1500, 2000): seen[f"{after} ms into the reload, off for {off} ms"] = gap(after, off)
    keep(gaps1310=seen); said = {}
    for k, r in seen.items(): said.setdefault(r["ends"], []).append(f"{k}: page {r['first']}, {len(r['lost'])} files lost{' with es.json' if '/i18n/es.json' in r['lost'] else ''}, {r['seconds']} s")
    t.ok("the Wi-Fi going off while the page loads: how the page was 20 seconds after it was on again", lambda v: v == [["everything, in Spanish", 27]], [[k, len(v)] for k, v in said.items()])
    for k, v in said.items(): t.note(f"gaps while it loads that ended '{k}'", v)
    # what's typed meanwhile stays: the sign-in page's own question isn't answered for longer than the page waits
    d.js("await page.evaluate(() => 0)", None, "t1310-phone"); d.js("""S.held = []; S.let = false; S.asked1310 = 0; await page.route(/\\/api\\/auth$/, async (r) => { S.asked1310 = S.asked1310 || await page.evaluate(() => performance.now()); while (!S.let) await new Promise((k) => setTimeout(k, 100)); await r.continue().catch(() => null); }); await page.reload({waitUntil: 'commit'})""", None, "t1310-phone")
    # (measured by the page's own clock, from the question being sent to the sign-in page being there; the whole time since the reload, with loading on a busy PC, is only noted)
    t0 = time.time(); first = d.js("""await page.evaluate(() => { window.f1310 = new Promise((ok) => { const see = () => { const b = document.querySelector('#login-passkey .link-btn'); if (b && b.getClientRects().length) ok(performance.now()); else setTimeout(see, 50); }; see(); }); });
        const [there, asked] = await page.evaluate(async () => { const x = await window.f1310; const e = performance.getEntriesByType('resource').filter((y) => y.name.endsWith('/api/auth')); return [x, e.length ? e[0].startTime : null]; }); return {there, asked, sent: S.asked1310 || null}""", None, "t1310-phone")
    whole = round(time.time() - t0, 1); d.js("await page.locator('#login-password').pressSequentially('12')", None, "t1310-phone"); t.note("seconds from the reload to the sign-in page, loading included", round(first["there"] / 1000, 1)); first = round((first["there"] - first["sent"]) / 1000, 1)
    before = sign_in("t1310-phone")["under"]; d.js("S.let = true; await page.getByText('Emparejar con un código').waitFor(); await page.keyboard.type('34')", None, "t1310-phone")
    t.ok("no answer at all to the sign-in page's question: seconds until the page came without it", lambda v: 10 <= v <= 17, first); t.eq("it had then", before, [ES])
    t.eq("once the answer came, the rest was added and what was typed before and after is", [sign_in("t1310-phone")["under"], d.js("return page.locator('#login-password').inputValue()", None, "t1310-phone")], [ALL["under"], "1234"])
    d.js("await page.unrouteAll({behavior: 'ignoreErrors'})", None, "t1310-phone"); t.eq("errors on the pages", d.js("return S.errors", None, None), [])
finally:
    d.close(); relay.close(); w = kit.session(T); w.post("/api/auth/change", {"mode": "password", "secret": old}); m.save_session(w); say("  the panel's password is its own again:", w.get("/api/hub/remote")["strong"])
t.done()
