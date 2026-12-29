"""1467 (#855): the server changes a mod's version and its name while a friend's page is open: loaded again (F5), and simply left open, Add to my
launchers gives the friend what the server has. The same steps with the published 0.31.4 at the friend's are the counter-check: there it's the old mod.
The program under test is CC_EXE, or the kit's."""
import urllib.request
import elib
from elib import *
from prep import SERVERS
NAME, NEW, LATER = "Test 1467", "Otter Bay 1467", "Heron Bay 1467"
NOW, OLD = elib.EXE, kit.KIT_EXE.with_name("craft-conductor-windows-x64-0.31.4.exe")
if not OLD.exists():  # (on GitHub's computers: the published 0.31.4, checked by its hash)
    OLD.write_bytes(urllib.request.urlopen("https://github.com/silverWRX03/craft-conductor/releases/download/v0.31.4/craft-conductor-windows-x64.exe", timeout=300).read())
if hashlib.sha256(OLD.read_bytes()).hexdigest() != "fa7e7a7b2c3f110e82d0da858df707e3dd1dd3f9bd8876cc482eb0040fff3d72": raise RuntimeError("that's not the published 0.31.4")


def both_ways(w, b, sid, exe, tag):
    """What was seen: the page's name after F5; from the friend's folder, after each setup, the game's name, the names in its server list and its balm."""
    rename(w, sid, NAME, renew=False); first = hold(w, sid, "balm", 1); elib.EXE = exe; fr = Friend(tag); v = {"first": first}
    def folder():
        d, = [x for x in (fr.prism / "instances").iterdir() if (x / "instance.cfg").exists()]; c = ini(d / "instance.cfg")
        return {"name": c.get("name", c.get("General/name")), "list": [x[0] for x in servers_dat(d / ".minecraft" / "servers.dat")], "balm": [x for x in jars(d / ".minecraft") if x.startswith("balm")]}
    try:
        fr.join(invite(w, sid)); fr.open(b); v["opened"] = b.text(".join-head h1")
        v["second"] = hold(w, sid, "balm", 0); rename(w, sid, NEW, renew=False); v["server"] = [m.installed(w, sid)]
        fr.open(b); v["page"] = b.text(".join-head h1"); b.shot(f"1467-{tag}-f5"); v["f5"] = [fr.add(b)["ends"], folder()]
        # once more: the page is open before the change (loaded once then, as its button stays grey after a setup that went well); after the change only its button is pressed
        fr.open(b); b.js("await page.evaluate(() => { window.leftOpen = 1; })"); v["before"] = b.text(".join-head h1")
        v["third"] = hold(w, sid, "balm", 2); rename(w, sid, LATER, renew=False); v["server"].append(m.installed(w, sid))
        v["open"] = [fr.add(b)["ends"], folder()]
        v["same page"] = b.js("return page.evaluate(() => window.leftOpen === 1)"); b.shot(f"1467-{tag}-open"); return v
    finally: fr.quit(); elib.EXE = NOW


if __name__ == "__main__":
    t = Test(1467); w = kit.session(T); b = Browser(); sid = ""; READY = [["Prism Launcher", "ready"]]
    try:
        sid = server(w, NAME, **SERVERS["Test 1413"]); no_trial_start(sid)
        v = both_ways(w, b, sid, NOW, "t1467")
        t.ok("three versions of balm, one after the other on the server", lambda x: len({y for y in x if y.startswith("balm")}) == 3, [v["first"], v["second"], v["third"]])
        t.note("the server's mods after each change", v["server"]); t.eq("the invite opened: the page shows", v["opened"], NAME)
        t.eq("the server changed, the page loaded again (F5): it shows", v["page"], NEW)
        t.eq("Add to my launchers", v["f5"][0], READY); t.eq("in the friend's folder: the version the server has", v["f5"][1]["balm"], [v["second"]])
        t.eq("in the friend's folder: the game's name, read as Prism does, and the names in its server list", [v["f5"][1]["name"], v["f5"][1]["list"]], [NEW, [NEW]])
        t.eq("once more: the page open before the change shows", v["before"], NEW); t.eq("the server changed, Add to my launchers on the open page", v["open"][0], READY); t.eq("it was the same page, not loaded again", v["same page"], True)
        t.eq("in the friend's folder: the version the server has now", v["open"][1]["balm"], [v["third"]])
        t.note(f"the name there then (the server is {LATER} by now; the test asks only for the version here)", [v["open"][1]["name"], v["open"][1]["list"]])
        o = both_ways(w, b, sid, OLD, "t1467old")
        t.eq("counter-check, 0.31.4 at the friend's: F5: the page's name, what the setup says, the mod", [o["page"], o["f5"][0], o["f5"][1]["balm"]], [NAME, READY, [o["first"]]])
        t.eq("counter-check, 0.31.4 at the friend's: the page left open: what the setup says, the mod", [o["open"][0], o["open"][1]["balm"]], [READY, [o["first"]]])
        t.done("t1467.py, 1467-*.png")
    finally:
        b.close(); elib.EXE = NOW
        if sid and "--keep" not in sys.argv: say(drop(w, sid))
