"""(In Chrome, whose push service is Google's. In Edge no HTTP 410 came in the try of 12-28.)
1225: a browser that hands in a push address its push service has closed: Send a test makes a new one by itself."""
from flib import *
t = Test(1225); w = kit.session(T); no_devices(w); d = Devices(); N, LAG, copy = "t1225", "The server keeps lagging", PROFILES / "t1225-copy"; logfile = BASE / "panel.out"
# What the push service answered to every Send a test, with a short number for each address (not the address itself).
WATCH = """S.answers ||= []; page.on('response', async (r) => { if (!r.url().endsWith('/api/hub/phone/test')) return; let h = 0; for (const c of (JSON.parse(r.request().postData() || '{}').endpoint || '')) h = (h * 31 + c.charCodeAt(0)) >>> 0;
    const v = await r.json().catch(() => null), x = ((v || {}).results || [])[0] || {}; S.answers.push([arg, 'address ' + h.toString(16).slice(-5), r.status(), x.status ?? null, x.error || '']); });"""
C = "t1225-control"
try:
    # The control: a fresh profile's first address gets a test. If that fails, Chrome's push service doesn't work on this computer, and the rest says nothing about the program.
    d.open(C, fresh=True, channel='chrome'); d.js(WATCH, "control", C); d.goto(C); d.signin(C, password()); d.settings(C, d.NOTIFY); d.turn_on(C); d.clear(C)
    control = [d.send_test(C), d.wait_for(C, "Notifications work")]; t.note("the control: a fresh Chrome profile, Send a test: [the page says, what arrives]", control); works = control[0].startswith("Sent") and bool(control[1])
    d.turn_off(C); d.shut(C)
    if not works: t.unseen("Chrome's push service doesn't deliver to a fresh profile on this computer either, so this run can't say anything about a dead address")
    d.open(N, fresh=True, channel='chrome'); d.goto(N); d.signin(N, password()); d.settings(N, d.NOTIFY); d.turn_on(N)
    before = d.choose(N, [k for k, on in d.choices(N).items() if on and k != LAG]); t.eq("lagging is unticked, and only that beside the usual one", [k for k, on in before.items() if not on], [LAG, "A server started"])
    time.sleep(3); d.shut(N); time.sleep(2); shutil.rmtree(copy, ignore_errors=True); shutil.copytree(PROFILES / N, copy)
    d.open(N, channel='chrome'); d.goto(N); st = d.state(N); d.settings(N, d.NOTIFY); d.turn_off(N); t.eq("opened again (signed in), Turn off pressed: it's on", [st, d.is_on(N)], ["app", False]); time.sleep(5); d.shut(N); time.sleep(2)
    d.fresh(N); shutil.copytree(copy, PROFILES / N)
    size = logfile.stat().st_size; d.open(N, channel='chrome'); d.js(WATCH, 'the device', N); d.goto(N); d.state(N); d.settings(N, d.NOTIFY); words = d.notes_card(N); offered = "Turn on notifications here" in words
    t.note("with the copied profile back, the page offered", "Turn on notifications here" if offered else "Send a test")
    old = d.js("return page.evaluate(async () => { const s = await (await navigator.serviceWorker.getRegistration()).pushManager.getSubscription(); return s ? s.endpoint.slice(-12) : ''; })", None, N)
    if offered: d.turn_on(N)
    d.clear(N); said = d.send_test(N); t.eq("Send a test pressed once: the page says", said, "Sent: it should appear in a moment")
    t.eq("and the notification arrives", d.wait_for(N, "Notifications work"), [["Craft Conductor", "Notifications work on this device."]]); d.shot("1225-sent", N)
    new = d.js("return page.evaluate(async () => (await (await navigator.serviceWorker.getRegistration()).pushManager.getSubscription()).endpoint.slice(-12))", None, N)
    t.note("the browser still had the old push address when it was opened with the copied profile", bool(old)); t.eq("it's the closed address after the test (false: a new one was made)", old == new, False)
    d.settings(N, d.NOTIFY); t.eq("the choices are the ones from before", d.choices(N), before)
    t.eq("Connections, Phone app lists the device", [x.split(" · ")[0] for x in d.phone_app_list(N)], ["Windows computer"])
    with open(logfile, "rb") as f: f.seek(size); log = f.read().decode("utf-8", "replace")
    lines = [scrub(x) for x in log.splitlines() if "410" in x]
    t.ok("lines with HTTP 410 in the log for it", lambda v: v[0] <= 1, [len(lines), lines]); t.note("what the log said about it", [scrub(x)[-160:] for x in log.splitlines() if "push" in x or "notification" in x][-6:])
    if not lines: t.unseen("the dead address wasn't answered with HTTP 410 this time")
    t.note("each Send a test: [who, which address, the panel's answer, the push service's answer, words]", d.js("return S.answers", None, None))
    if not said.startswith("Sent"): d.settings(N, d.NOTIFY); d.clear(N); t.note("Send a test pressed a second time: [the page says, what arrives]", [d.send_test(N), d.wait_for(N, "Notifications work")])
    d.settings(N, d.NOTIFY); d.turn_off(N); t.eq("errors on the pages", d.js("return S.errors", None, None), []); t.done()
finally: d.close(); shutil.rmtree(copy, ignore_errors=True)
