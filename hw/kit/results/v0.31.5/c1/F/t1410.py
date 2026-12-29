"""1410: notifications end with Sign out on a phone, go on elsewhere, and come back by themselves when it's paired again. Real push."""
from flib import *
quiet(85, 300); t = Test(1410); w = kit.session(T); no_devices(w); d = Devices(); sid = "test-1410"; P1, P2, PC, MY = "t1410-first", "t1410-second", "t1410-pc", "t1410-mine"
KEPT = ["A friend asks to join, or was let in", "A server crashed, stopped unexpectedly or wouldn't start"]; n = [0]
def ask(who, on, off):
    """A friend asks; the devices in ``on`` must get it (waited for), then the ones in ``off`` have had 6 seconds more. {device: got it}"""
    n[0] += 1; name = f"pal{int(time.time()) % 100000}{n[0]}"; d.clear(*on, *off); ask_to_join(sid, name); r = {x: bool(d.wait_for(x, name)) for x in on}; time.sleep(6)
    r.update({x: any(name in y[1] for y in d.got(x)) for x in off}); t.eq(f"a friend's request {who}: who got it", r, {**{x: True for x in on}, **{x: False for x in off}}); return r
def remote():
    d.settings(PC, "Connections"); d.js("await page.getByRole('button', {name: /Remote access & phones/}).first().click(); await page.locator('#remote .remote-step').last().waitFor()", None, PC)
def phones(): return d.js("return page.locator('#remote .remote-step').last().locator('ul.list strong').allInnerTexts()", None, PC)
try:
    d.open(PC, fresh=True); d.goto(PC); d.signin(PC, password()); d.settings(PC, d.NOTIFY); d.turn_on(PC)
    d.open(MY, phone=True, fresh=True); d.goto(MY); d.signin(MY, password()); d.settings(MY, d.NOTIFY); d.turn_on(MY)
    for p in (P1, P2): d.open(p, phone=True, fresh=True)
    with network(w, "1410: an invite link and two pairing codes") as r:
        invite_person(w, r, "Pia 1410", "pia1410", {sid: caps(w, "Moderator")})
        said = pair_page(d, PC, P1, "Pia 1410", "First phone"); pair_page(d, PC, P2, "Pia 1410", "Second phone")
    t.ok("a phone paired with the code said", lambda v: v.startswith("Craft Conductor") and "Paired ✓" in v, said[:200])
    for p in (P1, P2): d.settings(p, d.NOTIFY); d.turn_on(p)
    d.choose(P1, KEPT); ticked = lambda p: [k for k, on in d.choices(p).items() if on]; mine = ticked(P1); t.eq("the first phone's own choices", mine, sorted(KEPT, key=lambda x: list(d.choices(P1)).index(x)))
    t.eq("Connections, Phone app lists", sorted(x.split(" · ")[0] for x in d.phone_app_list(PC)), ["Android phone"] * 3 + ["Windows computer"])
    ask("with all four on", [P1, P2, PC, MY], [])
    # Sign out on the first phone, under Remote access & phones
    remote(); t.eq("Paired phones lists", sorted(phones()), ["First phone", "Second phone"])
    d.js("""await page.locator('#remote .remote-step').last().locator('li', {hasText: 'First phone'}).getByRole('button', {name: 'Sign out'}).click();
        await page.locator('.toast-dialog').getByRole('button', {name: 'Sign out', exact: true}).click(); await page.locator('#remote .remote-step').last().locator('li', {hasText: 'First phone'}).waitFor({state: 'detached'})""", None, PC)
    t.eq("after Sign out, Paired phones lists", phones(), ["Second phone"]); ask("after the first phone was signed out", [P2, PC, MY], [P1])
    t.eq("Connections, Phone app lists then", sorted(x.split(" · ")[0] for x in d.phone_app_list(PC)), ["Android phone"] * 2 + ["Windows computer"])
    d.goto(P1); t.eq("the first phone opened: it shows", d.state(P1), "login")
    with network(w, "1410: the first phone paired again"): pair_page(d, PC, P1, "Pia 1410", "First phone")
    d.goto(P1); d.state(P1); time.sleep(3); d.settings(P1, d.NOTIFY); t.eq("paired again and opened: notifications are on without pressing anything", d.is_on(P1, 3), True); t.eq("with the same choices", ticked(P1), mine)
    ask("after it was paired again", [P1, P2, PC, MY], [])
    # the owner's password changed, on the owner's page
    new = "Test-" + __import__("secrets").token_urlsafe(12) + "!a"; d.settings(PC, "Sign-in & security")
    d.js("""await page.locator('.card', {has: page.getByRole('heading', {name: 'Sign-in', exact: true})}).getByRole('button', {name: 'Change'}).click(); const s = page.locator('#security'); await s.locator('input').first().fill(arg); await s.locator('input').nth(1).fill(arg);
        await s.getByRole('button', {name: 'Save', exact: true}).click(); await s.waitFor({state: 'detached'})""", new, PC); set_password(new); said = d.toast(PC); time.sleep(4)
    t.eq("the password changed on the page, which said", said, "Your new password is saved")
    ask("after the password changed (no page loaded again)", [PC, P1, P2], [MY])
    d.goto(MY); t.eq("the owner's own phone shows", d.state(MY), "login"); d.signin(MY, new); time.sleep(5); ask("once the owner signed in on that phone", [MY, PC, P1, P2], [])
    # Sign out all
    remote(); d.js("""await page.locator('#remote').getByRole('button', {name: 'Sign out all'}).click(); await page.locator('.toast-dialog').getByRole('button', {name: 'Sign out all', exact: true}).click(); await page.locator('#remote').getByText('No phones paired yet.').waitFor()""", None, PC)
    ask("after Sign out all", [PC, MY], [P1, P2])
    for p in (P1, P2): d.goto(p)
    t.eq("both phones opened: they show", [d.state(P1), d.state(P2)], ["login", "login"]); ask("with both sign-in pages open", [PC, MY], [P1, P2])
    w = kit.session(T)
    with network(w, "1410: a phone paired after Sign out all"): pair_page(d, PC, P2, "Pia 1410", "Second phone")
    time.sleep(4); ask("after the second phone was paired again", [P2, PC, MY], [P1]); t.eq("errors on the pages", d.js("return S.errors", None, None), [])
    for x in (PC, MY): d.settings(x, d.NOTIFY); d.turn_off(x)
    t.done()
finally:
    d.close(); w = kit.session(T)
    for p in w.get("/api/hub/users")["people"]:
        if p["name"] == "Pia 1410": w.post("/api/hub/users/remove", {"id": p["id"]})
