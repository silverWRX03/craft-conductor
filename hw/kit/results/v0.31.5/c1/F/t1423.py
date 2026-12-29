"""1423: a modpack's own options.txt, with the friend's resource pack and shader: what's in the files made for the Modrinth App and CurseForge (importing and starting them stays with the owner)."""
from packlib import *
t = Test(1423); fr = Friend("t1423"); b = None; sid = ""; OPT = "version:4325\nlang:nl_nl\nguiScale:3\nresourcePacks:[\"vanilla\"]\n"
try:
    with Pack("options1423", "Options 1423") as p:
        p.publish(1, {"overrides/options.txt": OPT, "overrides/config/pack.toml": "a = 1\n"}, [entry("fabric-api"), entry("sodium"), entry("iris")]); w = kit.session(T); b = Browser(); fr.more_env = p.via
        try:
            sid = server(w, "Test 1423", loader="fabric", minecraft="26.1.2", mods=[], friends=True, modpack_version=p.vid(1)); no_trial_start(sid)
            fr.join(invite(w, sid)); fr.open(b); rp = fr.extra(b, "Resource packs", "Faithful 32x"); sh = fr.extra(b, "Shaders", "Complementary Shaders - Reimagined"); t.note("added on the page", fr.extras(b))
            fr.tick(b, "prism", "modrinth", "curseforge"); r = fr.add(b); b.shot("1423", full=True); t.eq("set up", sorted(x[1] for x in r["ends"]), ["ready"] * 3)
            game = fr.game(list(fr.slugs().values())[0]); lines = lambda s: [x for x in s.replace("\r\n", "\n").splitlines() if x.split(":")[0] in ("lang", "guiScale", "resourcePacks")]
            prism = lines((game / "options.txt").read_text(encoding="utf-8")); packs = sorted(x.name for x in (game / "resourcepacks").glob("*.zip")); shaders = sorted(x.name for x in (game / "shaderpacks").glob("*.zip")); t.note("in Prism's folder", [prism, packs, shaders])
            good = lambda v: "lang:nl_nl" in v[0] and "guiScale:3" in v[0] and v[1] and v[2] and any(x.startswith("resourcePacks:") and all(f"file/{y}" in x for y in v[1]) for x in v[0]) and v[3] and f"shaderPack={v[2][0]}" in v[3] and "enableShaders=false" not in v[3]
            for k, f in sorted(made(fr).items()):
                z = inside(f); idx = [x["path"] for x in json.loads(z["modrinth.index.json"])["files"]] if k == ".mrpack" else []; names = [n.removeprefix("overrides/").removeprefix("client-overrides/") for n in z] + idx
                look = [lines(z["overrides/options.txt"].decode()), sorted(n[14:] for n in names if n.startswith("resourcepacks/") and n.endswith(".zip")), sorted(n[12:] for n in names if n.startswith("shaderpacks/") and n.endswith(".zip")), z.get("overrides/config/iris.properties", b"").decode().split()]
                t.ok(f"the {k}: the pack's language and GUI scale, the resource pack and the shader in it and switched on", good, look); t.ok(f"Iris and Sodium are in the {k}", lambda v: any("iris" in x.lower() for x in v) and any("sodium" in x.lower() for x in v), sorted(n for n in names if re.search(r"mods/(iris|sodium)", n))); t.eq(f"options.txt in the {k} says the same as Prism's", lines(z["overrides/options.txt"].decode()), prism)
            t.unseen("importing both files in the Modrinth App and CurseForge and starting the game from each (the owner's apps)"); t.done()
        finally:
            if b: b.close()
            fr.quit()
            if sid: say(drop(w, sid))
finally: pass
