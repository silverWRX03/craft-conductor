"""1361: a friend's own file with the name of a resource pack of the server's modpack stays theirs. A real modpack: OptiFine for
Fabric 2.2 (Minecraft 1.21.1) has the resource pack It's All Connected, 2.2.1 doesn't."""
from elib import *
NAME, SLUG, ONE, TWO, RP = "Test 1361", "optifine-for-fabric", "2.2", "2.2.1", "It's All Connected v1.1.zip"
# (left out, as its owner could: Concurrent Chunk Management Engine needs Java 22 on a server, this Minecraft has 21; Async is an alpha)
OUT_MODS = ["mods/c2me-fabric-mc1.21.1-0.3.0+alpha.0.314.jar", "mods/async-0.1.6+alpha.4-1.21.1.jar"]
if __name__ == "__main__":
    t = Test(1361); w = kit.session(T); fr = Friend("t1361", prism=False, official=True); b = Browser(); sid = ""
    try:
        v = {x["version_number"]: x for x in modrinth(f"/project/{SLUG}/version", game_versions=["1.21.1"], loaders=["fabric"])}
        sid = server(w, NAME, loader="fabric", minecraft="1.21.1", mods=[], friends=True, modpack_version=v[ONE]["id"], modpack_exclude=OUT_MODS); no_trial_start(sid)
        t.eq("the server's modpack", w.get("/api/modpack", sid=sid)["pack"]["version"], v[ONE]["id"])
        mine = b"This is a file of my own.\n" * 40; game = fr.mc / "craft-conductor" / "test-1361"; (game / "resourcepacks").mkdir(parents=True); (game / "resourcepacks" / RP).write_bytes(mine)

        def own(): return (game / "resourcepacks" / RP).read_bytes().decode("latin-1")[:26] if (game / "resourcepacks" / RP).is_file() else "gone"
        def lines(r): return [x.strip() for x in r["log"].split("\n") if RP in x]
        fr.join(invite(w, sid)); fr.open(b); r = fr.add(b, wait_s=900); b.shot("1361", full=True)
        t.eq("set up", r["ends"], [["Minecraft Launcher", "ready"]]); t.eq("in the folder that had the file", list(fr.slugs().values()), ["test-1361"])
        t.ok("the lines about it", lambda v: len(v) == 1 and "was there already" in v[0], lines(r)); t.eq("the file", own(), "This is a file of my own.\n")
        fr.back(b); fr.joined(b); fr.update(b, NAME); r = fr.add(b, wait_s=900)
        t.eq("Update again", r["ends"], [["Minecraft Launcher", "ready"]]); t.eq("the lines about it now", lines(r), []); t.eq("the file", own(), "This is a file of my own.\n")
        w.post("/api/modpack/update", {"version": v[TWO]["id"]}, sid=sid); s = m.idle(w, sid, 900); t.note("the server's update", s["last_job"]["message"])
        t.eq("the server's modpack now", [s["last_job"]["ok"], w.get("/api/modpack", sid=sid)["pack"]["version"]], [True, v[TWO]["id"]])
        fr.back(b); t.ok("the list says", lambda v: v[0][1].startswith("changed"), fr.joined(b)); fr.update(b, NAME); r = fr.add(b, wait_s=900)
        t.eq("Update after that", r["ends"], [["Minecraft Launcher", "ready"]]); t.eq("the file", own(), "This is a file of my own.\n")
        t.done("t1361.py, 1361.png")
    finally:
        b.close(); fr.quit()
        if sid and "--keep" not in sys.argv: say(drop(w, sid))
