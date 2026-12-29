"""1412: a friend's resource pack and shader when the server moves to a Minecraft they have no version for.
1285: a friend's own mod that doesn't fit: at a first setup (server Test 1284, on the newer Minecraft), and after 1412's server moved."""
from elib import *
from prep import SERVERS
NAME, OLD, NEW = "Test 1412", "26.1.2", "26.3"
PACK, SHADER = "Detailed Animations", "Mini Shaders"
NEEDY, PLAIN = "TAM Cobblemon Bridge", "Cave Dust"  # (needs Cobblemon, which has no version for NEW; has none for NEW itself)


def first_setup(u, w, b):
    """1285's first half: never joined, and a mod that has a version while what it needs has none."""
    fr = Friend("t1285a")
    try:
        got = [len(modrinth(f"/project/{x}/version", loaders=["fabric"], game_versions=[NEW])) for x in ("tam-cobblemon-bridge", "cobblemon")]
        u.ok(f"on Modrinth, versions for Fabric {NEW} of the mod, and of the Cobblemon it needs", lambda v: v[0] > 0 and v[1] == 0, got)
        sid = server(w, "Test 1284", **SERVERS["Test 1284"]); fr.join(invite(w, sid)); fr.open(b); got = fr.extra(b, "More mods", NEEDY); u.note("picked under More mods: the picker says", [got["said"], got["toasts"]])
        u.ok("Your extras", lambda v: len(v) == 1 and NEEDY in v[0], fr.extras(b)); r = fr.add(b); b.shot("1285-first")
        u.ok("Add to my launchers, never joined before: the window", lambda v: v.startswith("Some of your extras don't fit yet") and NEEDY in v and "now runs" not in v, r["asked"])
        fr.answer(b, "Continue"); r = fr.add(b, press=False); u.eq("Continue", [r["asked"], r["ends"]], ["", [["Prism Launcher", "ready"]]])
        u.ok("the mods in its game: without that one", lambda v: any("fabric-api" in x for x in v) and not any("tam" in x.lower() or "cobblemon" in x.lower() for x in v), jars(fr.game(list(fr.slugs().values())[0])))
    finally: fr.quit()


FORMAT = 97  # (Minecraft 26.3's resource pack format: version.json in its client.jar)


def formats(f):
    """[first, last] format that this pack says it's made for."""
    import zipfile
    p = json.loads(zipfile.ZipFile(f).read("pack.mcmeta").decode("utf-8-sig"))["pack"]; one = lambda x: x[0] if isinstance(x, list) else x; return [one(p.get("min_format", p["pack_format"])), one(p.get("max_format", p["pack_format"]))]


def listed(game, key):
    """That list of options.txt."""
    return [y for x in (game / "options.txt").read_text(encoding="utf-8").splitlines() if x.startswith(key + ":") for y in json.loads(x.partition(":")[2])]


def on_at_start(v):
    """#834: does the game's next start switch this pack on? Its own rule (26.3's Options.loadSelectedResourcePacks, after Fabric API took the doubles out of the list):
    a name that's marked as incompatible counts only when the pack really doesn't fit, one that isn't marked only when it does. A name may lack its "file/"."""
    (lo, hi), named, marked, name = v; fits = lo <= FORMAT <= hi
    return any((x not in marked) == fits for x in named if x in (name, "file/" + name))


if __name__ == "__main__":
    t, u = Test(1412), Test(1285); w = kit.session(T); fr, fm = Friend("t1412"), Friend("t1285b"); b = Browser(); sid = ""
    try:
        first_setup(u, w, b)
        for slug in ("detailed-animations", "minishaders"):  # (what Modrinth has now: a version for the old Minecraft, none for the new)
            t.ok(f"{slug} on Modrinth: versions for {OLD}, for {NEW}", lambda v: v[0] > 0 and v[1] == 0, [len(modrinth(f"/project/{slug}/version", game_versions=[x])) for x in (OLD, NEW)])
        sid = server(w, NAME, **SERVERS[NAME]); no_trial_start(sid)
        fr.join(invite(w, sid)); fr.open(b); t.ok("the server's Minecraft", lambda v: OLD in v, b.text("#join .card p"))
        fr.extra(b, "Resource packs", PACK); fr.extra(b, "Shaders", SHADER)
        t.ok("Your extras", lambda v: len(v) == 2 and PACK in " ".join(v) and SHADER in " ".join(v), fr.extras(b))
        r = fr.add(b); t.eq("set up", r["ends"], [["Prism Launcher", "ready"]])
        slug = list(fr.slugs().values())[0]; game = fr.game(slug)

        def there(): return [sorted(p.name for p in (game / d).glob("*.zip")) for d in ("resourcepacks", "shaderpacks")]
        def on(): return next((x.partition(":")[2] for x in (game / "options.txt").read_text(encoding="utf-8").splitlines() if x.startswith("resourcePacks:")), "") if (game / "options.txt").exists() else ""
        def shaders():
            f = game / "config" / "iris.properties"; return f.read_text(encoding="utf-8").split("\n") if f.exists() else []
        have = there(); t.ok("their files", lambda v: len(v[0]) == 1 and len(v[1]) == 1 and v[0][0].endswith(".zip"), have)
        rp, sp = have[0][0], have[1][0]; t.note("options.txt and iris.properties, before", [on(), shaders()])
        fm.join(invite(w, sid)); fm.open(b); fm.extra(b, "More mods", PLAIN); r = fm.add(b); u.eq(f"another friend set up with {PLAIN}, server on {OLD}", r["ends"], [["Prism Launcher", "ready"]])
        u.ok("its mods", lambda v: any("cave" in x.lower() for x in v), jars(fm.game(slug))); fm.quit()
        update_server(w, sid, NEW); t.eq("the server's Minecraft now", w.get("/api/status", sid=sid)["minecraft"], NEW)
        fm.join(); fm.open(b); fm.joined(b); fm.update(b, NAME); r = fm.add(b); b.shot("1285-moved")
        u.ok(f"the server really moved to {NEW}: the window", lambda v: v.startswith(f"The server now runs Minecraft {NEW}") and PLAIN in v, r["asked"])
        fm.answer(b, "Continue"); r = fm.add(b, press=False); u.eq("Continue", [r["asked"], r["ends"]], ["", [["Prism Launcher", "ready"]]])
        u.ok("the mods in its game: without that one", lambda v: any("fabric-api" in x for x in v) and not any("cave" in x.lower() for x in v), jars(fm.game(slug))); fm.quit()
        u.unseen("the real game starting after Continue"); u.done("t1412.py, 1285-*.png")
        fr.open(b); fr.back(b); t.ok("the list says", lambda v: v[0][1].startswith("changed") and NEW in v[0][1], fr.joined(b)); fr.update(b, NAME)
        r = fr.add(b); b.shot("1412-asked"); t.ok("the question", lambda v: f"The server now runs Minecraft {NEW}" in v and PACK in v and SHADER in v and v.lower().count("switched off") >= 3, r["asked"])
        fr.answer(b, "Continue"); r = fr.add(b, press=False); t.eq("Continue", [r["asked"], r["ends"]], ["", [["Prism Launcher", "ready"]]])
        t.eq("both files are still there", there(), [[rp], [sp]])
        t.ok("and off in the game (options.txt, iris.properties)", lambda v: "vanilla" in v[0] and rp not in v[0] and "enableShaders=false" in v[1], [on(), shaders()])
        t.ok("Your extras: both unticked", lambda v: v == [False, False], b.js("return page.$$eval('#extras-list li:not(.dep) input[type=checkbox]', (x) => x.map((e) => e.checked))"))
        fr.back(b); fr.joined(b); fr.update(b, NAME); r = fr.add(b); t.eq("Update again: a question, and its end", [r["asked"], r["ends"]], ["", [["Prism Launcher", "ready"]]])
        fr.back(b); fr.joined(b); fr.update(b, NAME)
        said = b.js("""const n = S.dialogs.length; const row = page.locator('#extras-list li', {has: page.locator('strong', {hasText: arg})}).first();
            await row.locator('input[type=checkbox]').click(); await page.waitForTimeout(1500); return S.dialogs.slice(n);""", PACK)
        t.ok("the resource pack switched on: the page asks", lambda v: len(v) == 1 and v[0][0] == "confirm" and PACK in v[0][1] and NEW in v[0][1], said)
        r = fr.add(b); b.shot("1412-on"); t.eq("OK, then Update: a question, and its end", [r["asked"], r["ends"]], ["", [["Prism Launcher", "ready"]]])
        t.ok("and it's on in the game (options.txt)", lambda v: rp in v, on())
        t.ok("the game's next start switches it on (#834): the formats it's made for, resourcePacks, incompatibleResourcePacks, its file",
             on_at_start, [formats(game / "resourcepacks" / rp), listed(game, "resourcePacks"), listed(game, "incompatibleResourcePacks"), rp])
        # the pack's address broken by hand, with the program closed
        fr.quit(); f = fr.mc / "craft-conductor" / "extras" / f"{slug}.json"; d = json.loads(f.read_text(encoding="utf-8"))
        item = next(x for x in d["items"] if x["name"] == PACK); u = (item.get("file") or item)["url"]
        t.ok("the pack's url in extras/<name>.json", lambda v: v.startswith("https://") and v.endswith(".zip"), u)
        s = f.read_text(encoding="utf-8"); f.write_text(s.replace(json.dumps(u)[1:-1], json.dumps(u)[1:-5] + "xyzq"), encoding="utf-8")
        t.eq("changed there (times)", f.read_text(encoding="utf-8").count("xyzq"), 1)
        fr.join(); fr.open(b); fr.joined(b); fr.update(b, NAME); fr.tick(b, "modrinth"); t.eq("ticked", fr.ticked(b), ["modrinth"])
        r = fr.add(b); b.shot("1412-modrinth", full=True); t.eq("with only the Modrinth App ticked", r["ends"], [["Modrinth App", "ready"]])
        t.ok("the progress says", lambda v: any("couldn't get" in x and PACK in x and "just now" in x for x in v), [x for x in r["log"].split("\n") if "couldn't" in x or PACK in x])
        fr.back(b); fr.joined(b); fr.update(b, NAME); t.ok("the pack is still in the list", lambda v: any(PACK in x for x in v), fr.extras(b))
        t.note("opened by the program (stand-ins)", [x[1] for x in fr.opened()])
        t.unseen("the game itself: both off in it, then the resource pack on (options.txt and iris.properties were read instead)")
        t.done("t1412.py, 1412-*.png")
    finally:
        b.close(); fr.quit(); fm.quit()
        if sid and "--keep" not in sys.argv: say(drop(w, sid))
