"""1419: what the friend's page says under Next, for each launcher, and that the made files bring the server in the list (importing them stays with the owner)."""
from packlib import *
t = Test(1419); w = kit.session(T); fr = Friend("t1419", official=True); b = Browser(); sid = "test-1410"; NAME = "Test 1410"
LIST = f"Then choose Multiplayer: {NAME} is in the list."; SELF = "Minecraft joins the server by itself."; BOTH = f"With Prism Launcher, Minecraft joins the server by itself. With Modrinth App, choose Multiplayer: {NAME} is in the list."
def nxt(*keys):
    """Set up with just these ticked: the lines under Next (asked for by their heading)."""
    fr.open(b); fr.tick(b, *keys); t0 = time.time(); r = fr.add(b)
    if any(x[1] != "ready" for x in r["ends"]) or len(r["ends"]) != len(keys): raise RuntimeError(r)
    said = b.text("#results"); b.shot("1419-" + "-".join(keys), full=True); return said, made(fr, t0 - 1)
def says(x): return sorted(y for y in (LIST, SELF, BOTH) if y in x and not (y == SELF and BOTH in x))
try:
    fr.join(invite(w, sid)); a, f1 = nxt("modrinth"); t.ok("only the Modrinth App ticked: the page after it", lambda v: "Next" in v, a[:700]); t.eq("under Next it says", says(a), [LIST])
    c, f2 = nxt("curseforge"); t.eq("only CurseForge ticked: it says", says(c), [LIST])
    for k, f in ((".mrpack", f1.get(".mrpack")), (".zip", f2.get(".zip"))): t.eq(f"the {k} that was made: its multiplayer list", [x[0] for x in list_in(f, fr.dir)] if f else None, [NAME])
    t.eq("Prism and the Modrinth App ticked: it says", says(nxt("prism", "modrinth")[0]), [BOTH]); t.eq("only Prism: it says", says(nxt("prism")[0]), [SELF]); t.eq("only the Minecraft Launcher: it says", says(nxt("minecraft")[0]), [SELF])
    slug = list(fr.slugs().values())[0]; cfg = (fr.instance(slug) / "instance.cfg").read_text(encoding="utf-8"); t.ok("Prism's instance joins the server when it starts", lambda v: "JoinServerOnLaunch=true" in v, [x for x in cfg.splitlines() if "JoinServer" in x])
    v = json.loads((fr.mc / "versions" / f"craft-conductor-{slug}" / f"craft-conductor-{slug}.json").read_text(encoding="utf-8")); t.ok("the Minecraft Launcher's version starts with", lambda v: "--quickPlayMultiplayer" in v, v.get("arguments", {}).get("game"))
    t.unseen("importing the file in the Modrinth App and in CurseForge and starting the game from there (the owner's apps)"); t.done()
finally: b.close(); fr.quit()
