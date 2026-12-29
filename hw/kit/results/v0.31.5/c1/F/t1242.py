"""1242: a removed device stays off until someone turns it on there again. Real push (Microsoft's service, Edge profiles)."""
from flib import *
t = Test(1242); w = kit.session(T); no_devices(w); d = Devices(); LAG = "The server keeps lagging"
sid = server(w, "Test 1410", loader="vanilla", minecraft="26.1.2", properties={"white-list": "true"})
try:
    d.open("t1242-phone", phone=True, fresh=True); d.open("t1242-pc", fresh=True)
    for n in ("t1242-phone", "t1242-pc"): d.goto(n); d.signin(n, password()); d.settings(n, d.NOTIFY); d.turn_on(n)
    d.shot("1242-on", "t1242-phone")
    t.eq("after Turn on notifications here the phone says they're on", d.is_on("t1242-phone"), True)
    names = [x.split(" · ")[0] for x in d.phone_app_list("t1242-pc")]
    t.eq("Connections, Phone app lists both devices", sorted(names), ["Android phone", "Windows computer"])
    ask_to_join(sid, "frienda1")
    t.ok("before Remove a friend's request arrives on the phone", lambda v: any("frienda1 asks to join" in x[1] for x in v), d.wait_for("t1242-phone", "frienda1"))
    # Remove, on the owner's page
    d.settings("t1242-pc", "Connections")
    d.js("""const li = page.locator('.card', {has: page.getByRole('heading', {name: 'Phone app', exact: true})}).locator('ul.list li', {hasText: 'Android phone'});
        await li.getByRole('button', {name: 'Remove'}).click(); await li.waitFor({state: 'detached'})""", None, "t1242-pc")
    t.eq("Remove was pressed there: the page said", d.toast("t1242-pc"), "Removed"); d.clear("t1242-phone", "t1242-pc")
    for n in (1, 2):
        d.shut("t1242-phone"); d.open("t1242-phone", phone=True); d.goto("t1242-phone"); st = d.state("t1242-phone"); time.sleep(3)
        d.settings("t1242-phone", d.NOTIFY); words = d.notes_card("t1242-phone")
        t.ok(f"closed and opened again ({n}): the phone is signed in and offers Turn on notifications here", lambda v: v[0] == "app" and "Turn on notifications here" in v[1] and "Notifications are on" not in v[1], [st, words])
        t.eq(f"the list then ({n})", [x.split(" · ")[0] for x in d.phone_app_list("t1242-pc")], ["Windows computer"])
        ask_to_join(sid, f"friendb{n}"); pc = d.wait_for("t1242-pc", f"friendb{n}"); time.sleep(8)
        t.ok(f"a friend's request then ({n}): the computer that's still on got it", lambda v: any(f"friendb{n} asks to join" in x[1] for x in v), pc)
        t.eq(f"and the phone got ({n})", d.got("t1242-phone"), [])
    d.shot("1242-off", "t1242-phone")
    d.settings("t1242-phone", d.NOTIFY); d.turn_on("t1242-phone"); t.eq("Turn on notifications here pressed: it says they're on", d.is_on("t1242-phone"), True)
    t.eq("Send a test: the page says", d.send_test("t1242-phone"), "Sent: it should appear in a moment")
    t.ok("and the test arrives on the phone", lambda v: v == [["Craft Conductor", "Notifications work on this device."]], d.wait_for("t1242-phone", "Notifications work"))
    t.eq("it's in the list again", sorted(x.split(" · ")[0] for x in d.phone_app_list("t1242-pc")), ["Android phone", "Windows computer"])
    t.eq("errors on the pages", d.js("return S.errors", None, None), [])
    for n in ("t1242-phone", "t1242-pc"): d.settings(n, d.NOTIFY); d.turn_off(n)
    t.done()
finally: d.close()
