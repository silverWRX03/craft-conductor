"""1250: the server's computer has no internet: a friend's Update must not lose the modpack's configs. The panel's internet runs through a small proxy of mine (HTTPS_PROXY, HTTP_PROXY: for
the panel only) that refuses everything while it's "unplugged"; the friend's program has its own internet and still reaches the server, as in the same home."""
from packlib import *
from netproxy import Net
t = Test(1250); net = Net(30174); fr = Friend("t1250"); b = None; sid = ""; NAME = "Test 1250"; MINE = "my_line = 'changed by the friend'"
FILES = {"overrides/config/pack.toml": "first = 1\nsecond = 2\n", "overrides/config/deep/other.json": '{"a": 1}\n', "overrides/kubejs/startup_scripts/items.js": "// the pack's script\n", "overrides/defaultconfigs/x.toml": "x = 1\n"}
try:
    with Pack("offline1250", NAME + " pack", net) as p:
        p.publish(1, FILES, [entry("fabric-api"), entry("appleskin")]); w = kit.session(T); b = Browser(); fr.more_env = p.via
        try:
            sid = server(w, NAME, loader="fabric", minecraft="26.1.2", mods=[], friends=True, modpack_version=p.vid(1)); no_trial_start(sid); link = invite(w, sid)
            fr.join(link); fr.open(b); r = fr.add(b); t.eq("set up from the invite", r["ends"], [["Prism Launcher", "ready"]]); game = fr.game(list(fr.slugs().values())[0]); own = game / "config/pack.toml"
            def have(): return {k.split("/", 1)[1]: (game / k.split("/", 1)[1]).read_text() if (game / k.split("/", 1)[1]).exists() else None for k in FILES}
            own.write_text("first = 1\n" + MINE + "\n"); want = {**{k.split("/", 1)[1]: v for k, v in FILES.items()}, "config/pack.toml": "first = 1\n" + MINE + "\n"}; mods = jars(game)
            t.eq("before: the pack's files, with the friend's line", have(), want); fr.quit()
            p.panel_down(); net.cut(); n = len(net.hosts); p.panel_up(); w = kit.session(T); time.sleep(5)
            fr.join(); fr.open(b); t.note("the server's computer without internet: the list says", fr.joined(b)); fr.update(b, NAME); r = fr.add(b); b.shot("1250-offline", full=True)
            t.ok("Update then: it finishes, or says why not", lambda v: v and v[0][1] in ("ready", "failed") and len(v[0][2]) > 10, r["results"]); t.eq("the pack's configs and scripts and the friend's line", have(), want); t.eq("the mods", jars(game), mods)
            t.ok("the panel really had no internet: sites it asked for and didn't get", lambda v: "refused" in " ".join(v), sorted({" ".join(x) for x in net.hosts[n:]})[:8]); t.note("the progress lines", r["log"][-900:])
            net.mend(); say("  plugged in again; five minutes"); time.sleep(305); fr.quit(); fr.join(); fr.open(b); t.eq("internet back, five minutes later: the list says", [x[1] for x in fr.joined(b)], ["up to date"]); b.shot("1250-list")
            fr.update(b, NAME); r = fr.add(b); t.eq("Update once more", r["ends"], [["Prism Launcher", "ready"]]); t.eq("the pack's files and the friend's line then", have(), want); t.eq("errors on the page", b.js("return S.errors", None, None), []); t.done()
        finally:
            net.mend()
            if b: b.close()
            fr.quit()
            if sid: say(drop(kit.session(T), sid))
finally: net.close()
