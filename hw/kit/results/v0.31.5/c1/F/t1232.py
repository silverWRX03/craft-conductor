"""1232: what makes a friend's list say changed: update, and what doesn't."""
from packlib import *
OLD = Path(r"E:\craft-conductor\release-0.31.4-c10\craft-conductor-windows-x64-0.31.4.exe"); NAME, SECOND = "Test 1232", "Test 1410"
if not OLD.exists():  # (on GitHub's computers: the published 0.31.4, checked by its hash)
    OLD.write_bytes(urllib.request.urlopen("https://github.com/silverWRX03/craft-conductor/releases/download/v0.31.4/craft-conductor-windows-x64.exe", timeout=300).read())
if hashlib.sha256(OLD.read_bytes()).hexdigest() != "fa7e7a7b2c3f110e82d0da858df707e3dd1dd3f9bd8876cc482eb0040fff3d72": raise RuntimeError("that's not the published 0.31.4")
t = Test(1232); fr = Friend("t1232"); b = None; sid = ""; JOB = {}
def said(): return dict(map(tuple, fr.joined(b))).get(NAME)
def again(): fr.quit(); fr.join(); fr.open(b); return said()
def update(what):
    """The friend opens Craft Conductor: changed. Update: up to date. After opening it once more still so."""
    s = again(); t.ok(f"{what}: the friend's list says", lambda v: v.startswith("changed: update"), s); b.shot("1232-" + re.sub(r"\W+", "-", what)[:40])
    fr.update(b, NAME); r = fr.add(b); t.eq(f"{what}: Update", r["ends"], [["Prism Launcher", "ready"]]); globals()["b_page"] = boxes(b); fr.back(b); t.eq("then the list says", said(), "up to date"); t.eq("and when it's opened again", again(), "up to date"); return r
try:
    with Pack("changes1232", NAME + " pack") as p:
        hand = p.hand_mod("1.0"); p.hand_mod("2.0"); p.publish(1, {"overrides/config/pack.toml": "a = 1\n", "overrides/kubejs/startup_scripts/items.js": "// one\n"}, [entry("fabric-api"), hand]); w = kit.session(T); b = Browser(); fr.more_env = p.via
        try:
            sid = server(w, NAME, loader="fabric", minecraft="26.1.2", mods=[], friends=True, modpack_version=p.vid(1)); no_trial_start(sid)
            def to(nr): w.post("/api/modpack/check", {}, sid=sid); w.post("/api/modpack/update", {"version": p.vid(nr)}, sid=sid); j = m.idle(w, sid, 900)["last_job"]; say("  ", j.get("message")); assert j["ok"], j
            # set up with 0.31.4, both servers
            now = friendlib.EXE; friendlib.EXE = OLD
            for s, n in ((sid, NAME), ("test-1410", SECOND)):
                fr.quit(); fr.join(invite(w, s)); fr.open(b); r = fr.add(b); t.eq(f"set up with 0.31.4: {n}", r["ends"], [["Prism Launcher", "ready"]])
            fr.quit(); fr.join(); fr.open(b); t.eq("0.31.4's list", sorted(x[1] for x in fr.joined(b)), ["up to date"] * 2); fr.quit(); friendlib.EXE = now
            fr.join(); fr.open(b); t.eq("the friend's Craft Conductor updated to this version, nothing else: the list says", sorted(fr.joined(b)), sorted([[NAME, "up to date"], [SECOND, "up to date"]])); b.shot("1232-new-version"); t.note("this version", b.text("body")[-200:])
            game = fr.game(next(v for k, v in fr.slugs().items() if "1232" in v))
            # another way for friends to connect: a new port
            w.post("/api/settings", {"port": 25835}, sid=sid); m.idle(w, sid, 300); update("a new port"); ports = [x[1].rsplit(":")[-1] for x in servers_dat(game / "servers.dat")]; t.eq("the first server in the friend's multiplayer list has the new port", ports[0], "25835"); t.note("all of the list's entries (the test doesn't speak of an old one that stays)", ports)
            # the modpack's settings and scripts changed
            p.publish(2, {"overrides/config/pack.toml": "a = 2\n", "overrides/kubejs/startup_scripts/items.js": "// two\n"}, [entry("fabric-api"), hand]); to(2); update("the modpack's settings and scripts changed"); t.eq("the friend has the new ones", [(game / "config/pack.toml").read_text(), (game / "kubejs/startup_scripts/items.js").read_text()], ["a = 2\n", "// two\n"])
            # a new version of a mod that's downloaded by hand
            p.publish(3, {"overrides/config/pack.toml": "a = 2\n", "overrides/kubejs/startup_scripts/items.js": "// two\n"}, [entry("fabric-api"), p.hand_mod("2.0")]); to(3); r = update("a new version of a mod that's downloaded by hand")
            t.eq("the friend's page then says to download it themselves, with a link to the new file", b_page.get("Download these yourself"), ["handmod-2.0.jar"]); t.note("what else it asks for", b_page); t.eq("errors on the page", b.js("return S.errors", None, None), []); t.done()
        finally:
            if b: b.close()
            fr.quit()
            if sid: say(drop(kit.session(T), sid))
finally: pass
