"""1428: craft-conductor web-password --reset, with the program open and closed, and what the commands say in a command window (#809). --set and --pin are never run on this PC."""
from flib import *
quiet(85, 300); t = Test(1428); w = kit.session(T); d = Devices(); sid = "test-1410"; A, B, P, PH = ALL4 = "t1428-first", "t1428-second", "t1428-person", "t1428-phone"
NEXT = """if (await page.locator('#login').isVisible()) return 1; const m = page.locator('#cc-app-menu'); if (await m.isVisible()) await m.click(); await page.locator('#nav a:visible').last().click(); await page.waitForTimeout(2500);"""
def after_click(): 
    for x in ALL4: d.js(NEXT + " return 1", None, x)
    return dict(zip(ALL4, [d.state(x) for x in ALL4]))
def opened():
    for x in ALL4: d.goto(x)
    return dict(zip(ALL4, [d.state(x) for x in ALL4]))
IN, OUT_ = "app", "login"
try:
    for x in (A, B): d.open(x, fresh=True); d.goto(x); d.signin(x, password())
    with network(w, "1428: a person's invite and a pairing code") as r:
        invite_person(w, r, "Pat 1428", "pat1428", {sid: caps(w, "Viewer")}); d.open(PH, phone=True, fresh=True); pair_page(d, A, PH, "Pat 1428", "Pat's phone")
    d.open(P, fresh=True); d.goto(P); d.signin(P, secret("pat1428"), "pat1428")
    t.eq("before: who is signed in", opened(), dict.fromkeys(ALL4, IN))
    # --set isn't run on this PC (it asks in a window of its own, which would open on the owner's screen)
    t.note("web-password --set isn't run on this PC (it asks in a window of its own). Read in the log of GitHub run 52381723782 (hw/set1428.py on its Windows computer, program file built from commit 6e658ac1; the owner signed in twice, an invited person and their paired phone, checked by requests and not by clicks in a page)", "it asks in a window, 'password changed', 'you're signed out everywhere', the password isn't shown; then both of the owner's browsers get 'login required', the person and their phone are still in, the new password works and the old one doesn't")
    # what the commands say in a command window (cmd.exe in a console nobody sees), with the panel open
    for cmd, want in (("--version", "Craft Conductor 0.31.5"), ("web-password", "web UI sign-in:"), ("notice", "Before you start: what Craft Conductor does"), ("uninstall", "Craft Conductor is running on this home")):
        v = window(cmd); t.ok(f"in a command window, {cmd} shows its text", lambda x: len(x) > 15 and want in x and "Traceback" not in x, v)
    # --reset
    said = window("web-password --reset"); t.ok("web-password --reset, in a command window, says", lambda v: "back to PASSWORD" in v and "everyone is signed out, paired phones too" in re.sub(r"\s+", " ", v), said)
    t.eq("at the next click (or before it, by itself) everyone has to sign in", after_click(), dict.fromkeys(ALL4, OUT_)); t.eq("and after opening the page again too", opened(), dict.fromkeys(ALL4, OUT_))
    t.eq("Paired phones after it", paired(m.Web("PASSWORD")), []); d.shot("1428-phone-signed-out", PH)
    d.signin(P, secret("pat1428"), "pat1428"); t.eq("the person signs in with their own password", d.state(P), IN)
    d.signin(A, "PASSWORD"); new = new_password(); choose_password(d, A, new); w = kit.session(T); t.eq("signed in with PASSWORD and chose a password on the page: strong", w.get("/api/hub/remote")["strong"], True)
    with network(w, "1428: the phone paired again"): pair_page(d, A, PH, "Pat 1428", "Pat's phone")
    d.goto(PH); t.eq("the phone, paired again, is in", d.state(PH), IN)
    stop_panel(w); start_panel(); d.goto(PH); t.eq("Craft Conductor closed and opened: the phone", d.state(PH), IN); d.goto(P); t.note("and the person's browser (the test says nothing about it; a browser's sign-in is kept only while Craft Conductor runs, web.py sessions)", d.state(P))
    stop_panel(kit.session(T)); said = command("web-password", "--reset"); t.ok("closed, --reset once more, it says", lambda v: v["exit"] == 0 and "everyone is signed out, paired phones too" in v["said"], said)
    start_panel(); t.eq("opened again: the phone, the person and the owner", opened(), dict.fromkeys(ALL4, OUT_)); t.eq("errors on the pages", d.js("return S.errors", None, None), []); t.done()
finally:
    d.close()
    if not (kit.pid(T) and kit.alive(kit.pid(T))): start_panel()
    say("the panel has a long password of its own again:", own_password_again()); w = kit.session(T); say(netstat())
    for p in w.get("/api/hub/users")["people"]:
        if p["name"] == "Pat 1428": w.post("/api/hub/users/remove", {"id": p["id"]})
