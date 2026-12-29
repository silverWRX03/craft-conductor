"""The packs for A2 (1335, 1336, 1339, 1340, 1341, 1342), added to packs.json beside the ones of mkpacks.py (those aren't touched). Mods named here are real ones, from Modrinth."""
import hashlib, json, os, sys, urllib.parse, urllib.request, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mkpacks import P, jar, props

API = "https://api.modrinth.com/v2"
FABRIC = {}


def get(u): return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "mod-test-script/1.0"}), timeout=60))


def loader(mc):
    if mc not in FABRIC: FABRIC[mc] = next(x["loader"]["version"] for x in get(f"https://meta.fabricmc.net/v2/versions/loader/{mc}") if x["loader"]["stable"])
    return FABRIC[mc]


def mod(slug, mc, side="both", fabric="fabric"):
    """A pack's line for a mod's newest file for that Minecraft."""
    v = get(f"{API}/project/{slug}/version?" + urllib.parse.urlencode({"loaders": json.dumps([fabric]), "game_versions": json.dumps([mc])}))
    v = next((x for x in v if x["version_type"] == "release"), v[0]); f = next((x for x in v["files"] if x["primary"]), v["files"][0])
    return {"path": "mods/" + f["filename"], "hashes": f["hashes"], "env": {"client": "required", "server": "unsupported" if side == "players" else "required"}, "downloads": [f["url"]], "fileSize": f["size"]}


def make(slug, title, number, mc, mods, files, deps=None):
    index = {"formatVersion": 1, "game": "minecraft", "versionId": number, "name": title, "summary": "Made by tester A", "files": mods, "dependencies": deps or {"minecraft": mc, "fabric-loader": loader(mc)}}
    name = f"{slug}-{number}.mrpack"
    with zipfile.ZipFile(P / name, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("modrinth.index.json", json.dumps(index, indent=1))
        for n, d in files.items(): z.writestr(n, d)
    data = (P / name).read_bytes(); ld = next(k for k in ("neoforge", "quilt", "fabric", "forge") if any(k in d for d in index["dependencies"]))
    return {"file": name, "number": number, "sha1": hashlib.sha1(data).hexdigest(), "sha512": hashlib.sha512(data).hexdigest(), "size": len(data), "minecraft": mc, "loader": ld}


def main():
    A, B = "26.1.2", "26.2"; new = []

    def add(pid, slug, title, *vs): new.append({"id": pid, "slug": slug, "title": title, "about": "Made by tester A.", "versions": [{"id": i, "date": f"2026-12-{10 + n:02d}T12:00:00Z", **make(slug, title, *v)} for n, (i, *v) in enumerate(vs)]})
    core = lambda v: {f"overrides/mods/core-{v}.jar": jar("cccore", "CC Core")}
    two = lambda v: {**core(v), f"overrides/mods/extra-{v}.jar": jar("ccextra", "CC Extra")}
    base = lambda mc: [mod("fabric-api", mc), mod("ferrite-core", mc)]
    add("TstPkCor", "cc-test-core", "CC-Test Core Pack", ("TstCor10", "1.0", A, base(A), core("1.0")), ("TstCor11", "1.1", B, base(B), core("1.1")))
    add("TstPkTwo", "cc-test-two", "CC-Test Two Jars Pack", ("TstTwo10", "1.0", A, base(A), two("1.0")), ("TstTwo11", "1.1", A, base(A), two("1.1")))
    same = [mod("tt20", A), mod("fast-ip-ping", A, "players")]
    add("TstPkSam", "cc-test-same", "CC-Test Same File Pack", ("TstSam10", "1.0", A, base(A) + same, {}), ("TstSam11", "1.1", B, base(B) + same, {}))
    drops = [mod("krypton", A), mod("sodium", A, "players"), mod("lithium", A)]
    add("TstPkDrp", "cc-test-drops", "CC-Test Drops Pack", ("TstDrp10", "1.0", A, base(A) + drops, {}), ("TstDrp11", "1.1", A, base(A) + drops[2:], {}))
    p = props(server_ip="10.9.8.7", enable_query="true", difficulty="normal") + "query.port=25590\na-mods.token=abc\n"
    add("TstPkAdr", "cc-test-address", "CC-Test Address Pack", ("TstAdr10", "1.0", A, base(A), {"overrides/server.properties": p}))
    add("TstPkNoF", "cc-test-nofabric", "CC-Test No Fabric Build Pack", ("TstNoF10", "1.0", "1.21.1", [], {}, {"minecraft": "1.21.1", "fabric-loader": "0.15.99"}))
    add("TstPkNoN", "cc-test-noneoforge", "CC-Test No NeoForge Build Pack", ("TstNoN10", "1.0", "1.21.1", [], {}, {"minecraft": "1.21.1", "neoforge": "21.1.999"}))
    add("TstPkNoQ", "cc-test-noquilt", "CC-Test No Quilt Build Pack", ("TstNoQ10", "1.0", "1.21.1", [], {}, {"minecraft": "1.21.1", "quilt-loader": "0.27.99"}))
    f = P / "packs.json"; ids = {p["id"] for p in new}; have = [p for p in json.loads(f.read_text(encoding="utf-8")) if p["id"] not in ids]
    t = f.with_suffix(".tmp"); t.write_text(json.dumps(have + new, indent=1), encoding="utf-8"); os.replace(t, f)
    for p in new: print(p["slug"], [(v["number"], v["minecraft"], v["loader"], v["size"]) for v in p["versions"]])


if __name__ == "__main__": main()
