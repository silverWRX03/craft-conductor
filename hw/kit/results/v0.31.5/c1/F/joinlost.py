"""One file of the friend's page lost once (as when Windows has no socket room for a moment): does the page come by itself? python joinlost.py"""
from packlib import *
fr = Friend("tloop", fresh=False); b = Browser()
CODE = """const [url, file] = arg; let n = 0, loads = 0; const doc = (r) => { if (r.isNavigationRequest()) loads++; }; page.on('request', doc); await page.route((u) => u.pathname.endsWith('/' + file), (r) => n++ ? r.continue() : r.abort('connectionfailed'));
    await page.goto(url); const until = async (ms) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (await page.evaluate(() => !!document.querySelector('#join .card')).catch(() => false)) return Math.round((Date.now() - t0) / 100) / 10; await page.waitForTimeout(200); } return null; };
    const own = await until(40000), words = (await page.locator('body').innerText()).slice(0, 80), l = loads; await page.reload(); const again = await until(8000); await page.unrouteAll({behavior: 'ignoreErrors'}); page.off('request', doc);
    return {'whole by itself after s': own, 'the page then': words, 'loads': l, 'whole after a reload by hand, s': again}"""
try:
    fr.quit(); u = fr.join()
    for f in ("join.js", "i18n.js"): say(f, "lost once:", b.js(CODE, [u, f]))
finally: b.close(); fr.quit()
