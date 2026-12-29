"""1414: one of two launchers fails (its game is open): the server says changed, and Update offers only that one until it's done."""
from elib import *
SID, NAME, BOTH = "test-1413", "Test 1413", ["minecraft", "prism"]
if __name__ == "__main__":
    t = Test(1414); w = kit.session(T); fr = Friend("t1414", official=True); b = Browser()
    hold(w, SID, "balm", 2)
    try:
        fr.join(invite(w, SID)); fr.open(b); t.eq("both launchers are found and ticked", fr.ticked(b), BOTH)
        r = fr.add(b); t.eq("set up in both", r["ends"], [["Minecraft Launcher", "ready"], ["Prism Launcher", "ready"]])
        slug = list(fr.slugs().values())[0]; java = Game(fr.game(slug))
        try:
            hold(w, SID, "balm", 1)
            fr.back(b); fr.joined(b); fr.update(b, NAME); t.eq("Update has these ticked", fr.ticked(b), BOTH)
            r = fr.add(b); b.shot("1414-one-failed"); 
            t.ok("with Prism's game open", lambda v: [y[:2] for y in v] == [["Minecraft Launcher", "ready"], ["Prism Launcher", "failed"]] and "in use" in v[1][2], r["results"])
            fr.quit(); fr.join(); fr.open(b); st = fr.joined(b); b.shot("1414-list")
            t.ok("opened again, the list says", lambda v: v[0][0] == NAME and v[0][1].startswith("changed"), st)
            fr.update(b, NAME); t.eq("Update has only this ticked", fr.ticked(b), ["prism"]); b.shot("1414-only-prism", full=True)
        finally: java.close()
        r = fr.add(b); t.eq("the game closed, added again", r["ends"], [["Prism Launcher", "ready"]])
        fr.back(b); st = fr.joined(b); t.eq("then the list says", st, [[NAME, "up to date"]])
        t.eq("Prism's mods are the Minecraft Launcher's", jars(fr.game(slug)), jars(fr.game(slug, "minecraft")))
        new = hold(w, SID, "balm", 0)
        fr.quit(); fr.join(); fr.open(b); st = fr.joined(b); t.ok("the server updated once more, the list says", lambda v: v[0][1].startswith("changed"), st)
        fr.update(b, NAME); t.eq("ticked again", fr.ticked(b), BOTH)
        r = fr.add(b); t.eq("both are updated", r["ends"], [["Minecraft Launcher", "ready"], ["Prism Launcher", "ready"]])
        for l in ("prism", "minecraft"): t.ok(f"{new} is in {l}'s mods", lambda v: new in v, jars(fr.game(slug, l)))
        t.unseen("the real game open in the real Prism (stand-in: real Java that holds the mods open)")
        t.done("t1414.py, 1414-*.png")
    finally: b.close(); fr.quit()
