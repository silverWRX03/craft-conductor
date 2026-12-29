"""#811's limit: the page of the control panel loses files five times within a minute (the connection goes 30 to 60 ms into the load, for a second). Each time it must be whole again, the later
ones once the oldest of three loads again is a minute old. Prints when it loaded and when it was whole."""
from flib import *
d = Devices()
try:
    d.open("gaplimit", phone=True, fresh=True); d.js("S.g = await page.context().newCDPSession(page); await S.g.send('Network.enable'); await page.goto(arg); await page.getByText('Password').first().waitFor()", BASE_URL + "/", "gaplimit")
    r = d.js("""const net = (offline) => S.g.send('Network.emulateNetworkConditions', {offline, latency: 0, downloadThroughput: -1, uploadThroughput: -1}), wait = (ms) => new Promise((k) => setTimeout(k, ms));
        const t0 = Date.now(), at = () => Math.round((Date.now() - t0) / 100) / 10, loads = [], out = []; page.on('request', (r) => { if (r.isNavigationRequest() && r.frame() === page.mainFrame()) loads.push(at()); });
        const whole = () => page.evaluate(() => typeof currentName !== 'undefined' && document.querySelector('#login') && document.querySelector('#login').getClientRects().length > 0 && !window.pageLost).catch(() => false);
        for (let i = 0; out.length < 5 && i < 40; i++) {   // (a gap that lost no script doesn't count)
            let lost = 0; const note = (r) => { if (r.url().endsWith('.js')) lost++; }; page.on('requestfailed', note); const from = at(); page.reload({waitUntil: 'commit'}).catch(() => null); await wait(30 + (i % 4) * 10); await net(true); await wait(1000); await net(false); page.off('requestfailed', note);
            if (!lost) { await wait(1500); continue; }
            let w = -1; const limit = out.length < 3 ? 15000 : 100000, s = Date.now(); while (Date.now() - s < limit) { if (await whole()) { w = at(); break; } await wait(200); } out.push({from, lost, whole: w}); }
        return {out, loads}""", None, "gaplimit")
    for x in r["out"]: say("lost", x["lost"], "scripts at", x["from"], "s; whole at", x["whole"], "s")
    say("all loads at", r["loads"])
finally: d.close()
