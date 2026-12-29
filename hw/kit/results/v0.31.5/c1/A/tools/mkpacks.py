"""Tester A's own modpacks: made from base.mrpack (the app's own Make a modpack…, from a real server) with files added under overrides, as the
tests say ("one that you make for this with Make a modpack… and a world folder added under overrides will do"). standin.py serves them.
    python mkpacks.py            all of them, and packs.json"""
import hashlib, io, json, sys, zipfile
from pathlib import Path

P = Path(__file__).resolve().parent.parent / "packs"; W = P.parent / "worlds"
BASE = P / "base.mrpack"


def jar(mod_id, name, entry=None, depends=None):
    """A Fabric mod. ``entry``: a class that isn't there, so Fabric stops Minecraft at its start and names the mod."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("fabric.mod.json", json.dumps({"schemaVersion": 1, "id": mod_id, "version": "1.0.0", "name": name, "environment": "*",
            "description": "Made by tester A for hand tests", "depends": depends or {}, **({"entrypoints": {"main": [entry]}} if entry else {})}, indent=1))
    return b.getvalue()


def datapack(what, fmt=94):
    """A data pack that says who it's from: /function cctest:who prints it."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("pack.mcmeta", json.dumps({"pack": {"description": what, "min_format": 81, "max_format": 999, "pack_format": fmt, "supported_formats": [81, 999]}}))
        z.writestr("data/cctest/function/who.mcfunction", f"say data pack: {what}\n")
    return b.getvalue()


def world(name, prefix="overrides/world/"):
    """The files of worlds/<name>.zip, as a pack would bring them."""
    with zipfile.ZipFile(W / f"{name}.zip") as z:
        out = {}
        for n in z.namelist():
            if n.endswith("/") or n.endswith("session.lock"): continue
            out[prefix + n.split("/", 1)[1]] = z.read(n)
        return out


def pack(file, title, number, files, drop=()):
    with zipfile.ZipFile(BASE) as z: index = json.loads(z.read("modrinth.index.json"))
    index["name"], index["versionId"] = title, number
    index["files"] = [f for f in index["files"] if not any(d in f["path"].lower() for d in drop)]
    with zipfile.ZipFile(P / file, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("modrinth.index.json", json.dumps(index, indent=1))
        for n, d in files.items(): z.writestr(n, d)
    data = (P / file).read_bytes(); deps = index["dependencies"]
    return {"file": file, "number": number, "sha1": hashlib.sha1(data).hexdigest(), "sha512": hashlib.sha512(data).hexdigest(), "size": len(data),
            "minecraft": deps["minecraft"], "loader": next(k for k in ("fabric", "neoforge", "forge", "quilt") if any(k in d for d in deps))}


def props(**k): return "#Minecraft server properties\n" + "".join(f"{a.replace('_', '-')}={v}\n" for a, v in k.items())


def main():
    out = []

    def add(pid, slug, title, about, *versions):
        vs = []
        for i, (vid, number, files, *drop) in enumerate(versions):
            vs.append({"id": vid, "date": f"2026-12-{10 + i:02d}T12:00:00Z", **pack(f"{slug}-{number}.mrpack", title, number, files, *drop)})
        out.append({"id": pid, "slug": slug, "title": title, "about": about, "versions": vs})
    w = world("packworld")
    region = next(n.rsplit("/", 1)[0] for n in w if n.endswith(".mca") and "/region/" in n and "nether" not in n and "end" not in n.replace("legend", ""))
    far = w[next(n for n in w if n.startswith(region + "/r.0.0"))]
    own_files = {"overrides/config/cc-world.toml": 'from = "the pack 1.0.0"\n'}
    v2 = {**w, region + "/r.50.50.mca": far, "overrides/world/region/r.50.50.mca": far, "overrides/world/level.dat": w["overrides/world/level.dat"][:-1] + w["overrides/world/level.dat"][-1:],
          "overrides/world/datapacks/packs-new.zip": datapack("new in the pack"), "overrides/world/datapacks/mine.zip": datapack("the pack's mine"),
          "overrides/cc-left-out/note.txt": "the pack's note\n", "overrides/config/cc-world.toml": 'from = "the pack 1.1.0"\n'}
    add("TstPkWld", "cc-test-world", "CC-Test World Pack", "Brings a world of its own.", ("TstWld10", "1.0.0", {**w, **own_files}), ("TstWld11", "1.1.0", v2))
    stopper = jar("ccpackedstop", "CC Packed Stopper", "cctest.missing.PackedStopper")
    a, b = 'name = "a"\nvalue = "the pack\'s"\n', 'name = "b"\nvalue = "the pack\'s"\n'
    add("TstPkFil", "cc-test-files", "CC-Test Files Pack", "Two settings files, and a packed mod that stops Minecraft.",
        ("TstFil10", "1.0.0", {"overrides/config/cc-a.toml": a, "overrides/config/cc-b.toml": b, "overrides/mods/cc-packed-stopper-1.0.0.jar": stopper}))
    add("TstPkDat", "cc-test-data", "CC-Test Data Pack", "Only brings data packs for the world.",
        ("TstDat10", "1.0.0", {"overrides/world/datapacks/mine.zip": datapack("the pack's mine"), "overrides/world/datapacks/packs-other.zip": datapack("the pack's other")}))
    s1 = dict(difficulty="hard", gamemode="adventure", max_players=33, motd="The pack's own name", level_seed="packsown", server_port=25709, view_distance=7, online_mode="false", white_list="false", pvp="true")
    s2 = {**s1, "motd": "The pack's own name 2", "level_seed": "packsown2", "white_list": "true"}
    add("TstPkSet", "cc-test-settings", "CC-Test Settings Pack", "Brings its own server.properties.",
        ("TstSet10", "1.0.0", {"overrides/server.properties": props(**s1), "overrides/config/cc-set.toml": "v = 1\n"}),
        ("TstSet11", "1.1.0", {"overrides/server.properties": props(**s2), "overrides/config/cc-set.toml": "v = 2\n"}))
    who = lambda n, u, **k: json.dumps([{"uuid": u, "name": n, **k}])
    pl = {"overrides/ops.json": who("PacksOperator", "11111111-2222-4333-8444-555555555555", level=4, bypassesPlayerLimit=False),
          "overrides/whitelist.json": who("PacksFriend", "11111111-2222-4333-8444-666666666666"),
          "overrides/banned-players.json": who("PacksBanned", "11111111-2222-4333-8444-777777777777", created="2026-01-01 00:00:00 +0000", source="Server", expires="forever", reason="x"),
          "overrides/usercache.json": who("PacksFriend", "11111111-2222-4333-8444-666666666666", expiresOn="2027-06-01 00:00:00 +0000")}
    add("TstPkPla", "cc-test-players", "CC-Test Players Pack", "Brings lists of players.",
        ("TstPla10", "1.0.0", pl), ("TstPla11", "1.1.0", {**pl, "overrides/config/cc-players.toml": "v = 2\n"}))
    (P / "packs.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    (P / "cc-stopper-1.0.0.jar").write_bytes(jar("ccstopper", "CC Stopper", "cctest.missing.Stopper"))
    (P / "cc-fine-1.0.0.jar").write_bytes(jar("ccfine", "CC Fine"))
    (P / "cc-needs-1.0.0.jar").write_bytes(jar("ccneeds", "CC Needs", depends={"no-such-mod-cc": "*"}))
    for n in ("mine", ): (P / f"{n}.zip").write_bytes(datapack("your own"))
    for p in out: print(p["slug"], [(v["number"], v["minecraft"], v["loader"], round(v["size"] / 1e6, 2)) for v in p["versions"]], region if "world" in p["slug"] else "")


if __name__ == "__main__": main()
