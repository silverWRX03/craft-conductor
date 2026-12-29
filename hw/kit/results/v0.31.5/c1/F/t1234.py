"""1234: the friend's update breaks off half-way because the network goes. "The network" of the friend's program is a small proxy of mine on 127.0.0.1 (HTTPS_PROXY and HTTP_PROXY, for that
program only): cutting it breaks every download off and lets nothing new through, as a pulled cable does, to Modrinth and to the server's own download port alike."""
from packlib import *
from netproxy import Net
MODS = ["appleskin", "balm", "waystones", "jade", "ferrite-core", "lithium", "clumps", "krypton"]; OWN = "my-own-mod.jar"
t = Test(1234); w = kit.session(T); net = Net(30174); fr = Friend("t1234"); fr.more_env = net.env; b = Browser(); sid = ""
def on_server(): return jars(HOME / "servers" / sid / "server")
B = {}
def modfile(slug, n): B.setdefault(slug, builds(slug, "26.1.2", "fabric")); return B[slug][n][2]
def check(what, game, names, count):
    """One file of each mod (as many as at first), all of them the server's, and the friend's own."""
    have = [x for x in jars(game) if x != OWN]; t.eq(what + ": [how many, files that aren't the server's]", [len(have), sorted(set(have) - set(names))], [count, []]); t.eq("the friend's own mod file is there as it was", (game / "mods" / OWN).read_text() if (game / "mods" / OWN).exists() else None, "the friend's own")
def by_hand():
    """A mod the friend downloads by hand gets a new version on the server: the page names the old file to delete until it's gone."""
    fr2 = Friend("t1234b"); s2 = ""
    try:
        with Pack("hand1234", "Test 1234 hand pack") as p:
            old, new = p.hand_mod("1.0"), p.hand_mod("2.0"); p.publish(1, {"overrides/config/pack.toml": "a = 1\n"}, [entry("fabric-api"), old]); p.publish(2, {"overrides/config/pack.toml": "a = 1\n"}, [entry("fabric-api"), new]); w = kit.session(T); fr2.more_env = p.via
            try:
                s2 = server(w, "Test 1234 hand", loader="fabric", minecraft="26.1.2", mods=[], friends=True, modpack_version=p.vid(1)); no_trial_start(s2)
                fr2.join(invite(w, s2)); fr2.open(b); r = fr2.add(b); t.eq("a mod to download by hand: the page's link leads to", boxes(b).get("Download these yourself"), ["handmod-1.0.jar"])
                g = fr2.game(list(fr2.slugs().values())[0]); shutil.copy2(p.data / "handmod-1.0.jar", g / "mods" / "handmod-1.0.jar"); fr2.back(b)
                w.post("/api/modpack/check", {}, sid=s2); w.post("/api/modpack/update", {"version": p.vid(2)}, sid=s2); j = m.idle(w, s2, 900)["last_job"]; assert j["ok"], j
                def upd(): fr2.quit(); fr2.join(); fr2.open(b); fr2.joined(b); fr2.update(b, "Test 1234 hand"); fr2.add(b); return boxes(b)
                a = upd(); b.shot("1234-delete", full=True); t.eq("a new version on the server, Update: the page's link leads to", a.get("Download these yourself"), ["handmod-2.0.jar"]); t.eq("and at the end it names the old file to delete", a.get("Delete these files yourself"), ["handmod-1.0.jar"]); t.eq("which it left to the friend: the file is still there", "handmod-1.0.jar" in jars(g), True)
                shutil.copy2(p.data / "handmod-2.0.jar", g / "mods" / "handmod-2.0.jar"); a = upd(); t.eq("the new one put there, at the next Update the old one is named again", a.get("Delete these files yourself"), ["handmod-1.0.jar"])
                (g / "mods" / "handmod-1.0.jar").unlink(); a = upd(); t.eq("deleted: the next Update names", a.get("Delete these files yourself", "nothing"), "nothing"); t.eq("the mod's file is there once, the server's version", [x for x in jars(g) if x.startswith("handmod")], ["handmod-2.0.jar"])
            finally:
                fr2.quit()
                if s2 and "--keep" not in sys.argv: say(drop(kit.session(T), s2))
    finally: pass
try:
    sid = server(w, "Test 1234", loader="fabric", minecraft="26.1.2", mods=["fabric-api", *MODS], friends=True); no_trial_start(sid)
    if w.get("/api/status", sid=sid)["state"] != "stopped": m.stop(w, sid)
    several = [x for x in MODS if modfile(x, 0) and len(B[x]) >= 3][:6]; t.eq("at least three of the mods have older builds to go back to", len(several) >= 3, True); t.note("these", several)
    for x in several: hold(w, sid, x, 1, update=False)
    update_server(w, sid); old = on_server()
    fr.join(invite(w, sid)); fr.open(b); r = fr.add(b); t.eq("set up", r["ends"], [["Prism Launcher", "ready"]]); game = fr.game(list(fr.slugs().values())[0]); first = jars(game)
    (game / "mods" / OWN).write_bytes(b"the friend's own")
    for x in several: hold(w, sid, x, 0, update=False)
    update_server(w, sid); new = on_server(); t.eq("the server then has the newest file of each of them, which it hadn't before", [modfile(x, 0) in new and modfile(x, 0) not in old for x in several], [True] * len(several)); t.note("the new files", sorted(set(new) - set(old)))
    fr.back(b); fr.joined(b); fr.update(b, "Test 1234")
    # the cable goes once two of the new files have come in
    came = lambda: sorted(set(jars(game)) & set(new) - set(old)); net.when = lambda host, n: "modrinth" in host and len(came()) >= 2
    r = fr.add(b); half = came(); t.ok("the network cut half-way: the update", lambda v: v and v[0][1] == "failed", r["results"]); b.shot("1234-cut", full=True)
    t.eq("some of the new files had come in by then, and not all", 0 < len(half) < len(set(new) - set(old)), True); t.note("how many, of how many", [len(half), len(set(new) - set(old))]); t.note("what the page says", r["log"][-700:])
    back = next(x for x in several if any(modfile(x, 0) == f for f in half)); hold(w, sid, back, 1); now = on_server(); t.note("rolled back on the server meanwhile", back)
    t.ok("the server's files then", lambda v: modfile(back, 1) in v and modfile(back, 0) not in v, now)
    net.mend(); fr.back(b); say(fr.joined(b)); fr.update(b, "Test 1234"); r = fr.add(b); t.eq("connected again, Update", r["ends"], [["Prism Launcher", "ready"]])
    check("the game's mods", game, now, len(first)); t.eq("the mod that was rolled back is there once, the server's version", [x for x in jars(game) if x in [modfile(back, n) for n in range(len(B[back]))]], [modfile(back, 1)]); b.shot("1234-after", full=True); by_hand(); t.eq("errors on the page", b.js("return S.errors", None, None), []); t.done()
finally:
    b.close(); fr.quit(); net.close()
    if sid and "--keep" not in sys.argv: say(drop(kit.session(T), sid))
