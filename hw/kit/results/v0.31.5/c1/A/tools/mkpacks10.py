"""Two packs. 1244's own: mods only players run, two of them from GitHub, 1.0 and 1.1 (the real pack for that test, EnhancedMC Vanilla, can't be updated any more: Modrinth now sends another
file for RailOptimization-1.2.jar than it lists, in every version but one). 1336's again: a mod of my own that the stand-in for Modrinth lists for 26.1.2 only but that runs on any version (Lucky
Blocks really doesn't run on 26.2), beside the real Fast IP Ping. Everything else in packs.json stays."""
import hashlib, json, os, urllib.request
from mkpacks import P, jar
from mkpacks2 import make, mod

A, B, M = "26.1.2", "26.2", "1.21.1"


def elsewhere(url):
    """A pack's line for a players' mod from GitHub."""
    d = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "mod-test-script/1.0"}), timeout=120).read()
    return {"path": "mods/" + url.split("/")[-1], "hashes": {"sha1": hashlib.sha1(d).hexdigest(), "sha512": hashlib.sha512(d).hexdigest()}, "env": {"client": "required", "server": "unsupported"}, "downloads": [url], "fileSize": len(d)}


def main():
    data = jar("ccolder", "CC-Test Older"); (P / "cc-older-1.0.0.jar").write_bytes(data); s1, s5 = hashlib.sha1(data).hexdigest(), hashlib.sha512(data).hexdigest()
    older = {"id": "TstMdOld", "slug": "cc-test-older", "type": "mod", "title": "CC-Test Older", "about": "Listed for one Minecraft version only.", "versions": [{"id": "TstOld10", "date": "2026-12-10T12:00:00Z", "file": "cc-older-1.0.0.jar", "number": "1.0.0",
             "sha1": s1, "sha512": s5, "size": len(data), "minecraft": A, "loader": "fabric"}]}
    line = {"path": "mods/cc-older-1.0.0.jar", "hashes": {"sha1": s1, "sha512": s5}, "env": {"client": "optional", "server": "required"}, "downloads": ["https://cdn.modrinth.com/data/TstMdOld/versions/TstOld10/cc-older-1.0.0.jar"], "fileSize": len(data)}
    base = lambda mc: [mod("fabric-api", mc), mod("ferrite-core", mc)]; same = [line, mod("fast-ip-ping", A, "players")]
    git = [elsewhere("https://github.com/dima-dencep/super-better-grass/releases/download/1.5.3%2B1.21/SuperBetterGrass-1.5.3+1.21.jar"), elsewhere("https://github.com/Noxcrew/noxesium/releases/download/v2.2.1-SNAPSHOT/noxesium-2.2.1-SNAPSHOT+b9dad7e.jar")]
    both = [mod(s, M) for s in ("fabric-api", "ferrite-core", "cloth-config", "lithium")]; stay = [mod(s, M, "players") for s in ("modmenu", "entityculling", "immediatelyfast")]
    old = [mod(s, M, "players") for s in ("dynamic-fps", "lambdynamiclights")]; new = [mod("not-enough-animations", M, "players"), mod("appleskin", M)]
    f = P / "packs.json"; packs = json.loads(f.read_text(encoding="utf-8")); p = next(x for x in packs if x["id"] == "TstPkSam")
    p["versions"] = [{**v, **make(p["slug"], p["title"], n, mc, base(mc) + same, {})} for v, n, mc in zip(p["versions"], ("1.0", "1.1"), (A, B))]
    slug, title = "cc-test-sites", "CC-Test Other Sites Pack"; sites = {"id": "TstPkSit", "slug": slug, "title": title, "about": "Made by tester A.", "versions": [
        {"id": "TstSit10", "date": "2026-12-10T12:00:00Z", **make(slug, title, "1.0", M, both + stay + old + git, {})}, {"id": "TstSit11", "date": "2026-12-11T12:00:00Z", **make(slug, title, "1.1", M, both + stay + new + git, {})}]}
    packs = [x for x in packs if x["id"] not in ("TstMdOld", "TstPkSit")] + [older, sites]; t = f.with_suffix(".tmp"); t.write_text(json.dumps(packs, indent=1), encoding="utf-8"); os.replace(t, f)
    for x in (p, sites): print(x["slug"], [(v["number"], v["minecraft"], v["size"]) for v in x["versions"]])
    print([m["path"][5:] for m in both + stay + old + new + git])


if __name__ == "__main__": main()
