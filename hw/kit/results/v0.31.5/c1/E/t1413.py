"""1413: Update while the game is open changes nothing and says so; after closing it goes through. In Prism, then the Minecraft
Launcher. The open game: real Java (tools/Game.java) holding every mod open; the real game itself is the main agent's to start."""
from elib import *
SID, NAME = "test-1413", "Test 1413"
SAYS = {"prism": "Prism Launcher", "minecraft": "Minecraft Launcher"}


def minecraft_in(fr, slug, launcher):
    if launcher == "prism": return next(c["version"] for c in json.loads((fr.instance(slug) / "mmc-pack.json").read_text())["components"] if c["uid"] == "net.minecraft")
    p = json.loads((fr.mc / "launcher_profiles.json").read_text(encoding="utf-8"))["profiles"][f"craft-conductor-{slug}"]
    return json.loads((fr.mc / "versions" / p["lastVersionId"] / f"{p['lastVersionId']}.json").read_text())["inheritsFrom"]


def one(t, w, b, launcher):
    label = {"prism": "Prism", "minecraft": "Minecraft Launcher"}[launcher]
    old = hold(w, SID, "balm", 1)
    fr = Friend(f"t1413-{launcher}", prism=launcher == "prism", official=launcher == "minecraft")
    try:
        fr.join(invite(w, SID)); fr.open(b); fr.tick(b, launcher)
        r = fr.add(b); t.eq(f"{label}: set up", r["ends"], [[SAYS[launcher], "ready"]])
        slug = list(fr.slugs().values())[0]; game = fr.game(slug, launcher)
        t.ok(f"{label}: the older build ({old}) is among its mods", lambda v: old in v, jars(game))
        fr.quit()
        new = hold(w, SID, "balm", 0)
        root = fr.instance(slug) if launcher == "prism" else game
        java = Game(game)
        try:
            before, mc = files(root), minecraft_in(fr, slug, launcher)
            own = files(fr.mc / "versions") if launcher == "minecraft" else {}
            fr.join(); fr.open(b); st = fr.joined(b); t.ok(f"{label}: the list says changed", lambda v: v[0][0] == NAME and v[0][1].startswith("changed"), st)
            fr.update(b, NAME); fr.tick(b, launcher); r = fr.add(b); b.shot(f"1413-{launcher}-open")
            t.ok(f"{label}: failed, in use, close Minecraft (and your launcher), update again", lambda v: len(v) == 1 and v[0][1] == "failed" and re.search(r"in use.*close Minecraft \(and your launcher, if that doesn't help\).*update again", v[0][2]), r["results"])
            after = files(root)
            t.ok(f"{label}: nothing in the instance has changed (files: before, after, not the same)", lambda v: v[0] == v[1] > 5 and v[2] == [], [len(before), len(after), sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))])
            t.eq(f"{label}: its Minecraft version", minecraft_in(fr, slug, launcher), mc)
            if own: t.eq(f"{label}: the launcher's versions are as before", files(fr.mc / "versions"), own)
        finally: java.close()
        r = fr.add(b); b.shot(f"1413-{launcher}-closed")
        t.eq(f"{label}: closed, updated again", r["ends"], [[SAYS[launcher], "ready"]])
        t.ok(f"{label}: {new} is there and {old} is gone", lambda v: new in v and old not in v, jars(game))
        say("  opened by the program:", [x[1:] for x in fr.opened()])
    finally: fr.quit()


if __name__ == "__main__":
    t = Test(1413); w = kit.session(T)
    with Browser() as b:
        for x in sys.argv[1:] or ("prism", "minecraft"): one(t, w, b, x)
    t.unseen("the real game open in the real launcher (stand-in: real Java that holds the mods open)")
    t.done("t1413.py, 1413-*.png")
