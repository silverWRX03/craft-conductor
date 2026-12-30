"""1227, part 5's first half, on a device with real notifications (Chrome, hidden): Craft Conductor settings, Connections, Phone app (and Sounds & notifications) in Español: the list of what the device is told about."""
from flib import *
t = Test(1227); w = kit.session(T); no_devices(w); d = Devices(); N = "t1227phone"
SEE = """await page.goto('about:blank'); await page.goto(arg[0] + '/#craft-conductor'); await page.locator('h1.view-title').waitFor(); await page.waitForTimeout(1500);
  const names = await page.evaluate((x) => x.map((y) => t(y)), arg[1]); const out = {};
  for (const n of names) { const b = page.getByRole('button', {name: n, exact: true}).first(); if (await b.count()) await b.click(); await page.waitForTimeout(2500); out[n] = await page.locator('#main').innerText(); }
  out.list = await page.locator('fieldset.choices').last().locator('label').allInnerTexts(); out.lang = await page.evaluate(() => document.documentElement.lang); return out;"""
try:
    d.open(N, fresh=True, channel='chrome'); d.goto(N); d.signin(N, password()); d.settings(N, d.NOTIFY); d.turn_on(N); en = d.choices(N); d.clear(N); t.eq("a real test message arrives here", [d.send_test(N)[:5], bool(d.wait_for(N, "Notifications work"))], ["Sent:", True]); d.shut(N); time.sleep(2)
    d.open(N, channel='chrome', locale='es-ES'); r = d.js(SEE, [BASE_URL, ["Connections", d.NOTIFY]], N); d.shot("1227-phone-es", N)
    t.eq("the page's language", r["lang"][:2], "es"); t.note("the English list", list(en)); t.note("the list in Spanish", r["list"]); t.eq("as many in both", len(r["list"]), len(en)); t.eq("none of them is in English", [x for x in r["list"] if x.strip() in en], [])
    for k, v in r.items():
        if k not in ("list", "lang"): t.note(k, re.sub(r"\s+", " ", v)[:1500])
finally:
    with contextlib.suppress(Exception): d.shut(N)
    no_devices(w); d.close()
t.done("t1227phone.py, 1227-phone-es.png")
