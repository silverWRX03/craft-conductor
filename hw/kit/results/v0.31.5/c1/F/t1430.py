"""1430: a pack that has config/a.toml under overrides and under client-overrides: friends get the second, in every launcher."""
from packlib import *
t = Test(1430); fr = Friend("t1430"); b = None; w = None; sid = ""; ONE, TWO = 'text = "server and players"\n', 'text = "players"\n'
try:
    with Pack("both1430", "Both 1430") as p:
        p.publish(1, {"overrides/config/a.toml": ONE, "client-overrides/config/a.toml": TWO, "overrides/config/b.toml": 'text = "b"\n'}); w = kit.session(T); b = Browser(); fr.more_env = p.via
        try:
            sid = server(w, "Test 1430", loader="fabric", minecraft="26.1.2", mods=[], friends=True, modpack_version=p.vid(1)); no_trial_start(sid)
            t.eq("the server's own config/a.toml", (HOME / "servers" / sid / "server/config/a.toml").read_text(), ONE)
            fr.join(invite(w, sid)); fr.open(b); fr.tick(b, "prism", "modrinth", "curseforge"); r = fr.add(b); b.shot("1430", full=True)
            t.eq("set up for all three", sorted(r["ends"]), [["CurseForge", "ready"], ["Modrinth App", "ready"], ["Prism Launcher", "ready"]])
            game = fr.game(list(fr.slugs().values())[0]); t.eq("the game folder in Prism: config/a.toml, b.toml", [(game / "config/a.toml").read_text(), (game / "config/b.toml").read_text()], [TWO, 'text = "b"\n'])
            files_ = made(fr); t.eq("files made", sorted(files_), [".mrpack", ".zip"])
            for k, f in files_.items():
                z = inside(f); t.eq(f"in the {k}: overrides/config/a.toml, and every other a.toml in it", [z.get("overrides/config/a.toml", b"").decode(), [n for n in z if n.endswith("a.toml") and n != "overrides/config/a.toml"]], [TWO, []])
                t.eq(f"in the {k}: overrides/servers.dat has the server", [x[0] for x in list_in(f, fr.dir)], ["Test 1430"])
            t.ok("handed out by the stand-in (requests)", lambda v: v >= 2 and v < 100000, p.handed_out()); t.ok("what the program opened (stubs)", lambda v: v == ["explorer.exe"], sorted({x[1] for x in fr.opened()} - {"browser.exe"})); t.done()
        finally:
            if b: b.close()
            fr.quit()
            if sid: say(drop(w, sid))
finally: pass
