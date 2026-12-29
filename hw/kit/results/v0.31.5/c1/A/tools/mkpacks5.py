"""1307 and 1308: a pack that lists Controlify (and what it needs) for the server too, and a mod of my own on the stand-in that needs Controlify. NeoForge 26.2."""
import hashlib, io, json, os, urllib.request, zipfile
from mkpacks2 import P, get, make, mod
B = "26.2"
def main():
    nf = [v for v in get("https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge")["versions"] if v.startswith("26.2.")]; rel = [v for v in nf if "-" not in v] or nf
    files = [mod(s, B, fabric="neoforge") for s in ("controlify", "yacl", "ferrite-core")]
    pack = {"id": "TstPkCli", "slug": "cc-test-client", "title": "CC-Test Client Mod Pack", "about": "Made by tester A.", "versions": [{"id": "TstCli10", "date": "2026-12-10T12:00:00Z", **make("cc-test-client", "CC-Test Client Mod Pack", "1.0", B, files, {}, {"minecraft": B, "neoforge": rel[-1]})}]}
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("META-INF/neoforge.mods.toml", 'modLoader = "lowcodefml"\nloaderVersion = "[1,)"\nlicense = "MIT"\n[[mods]]\nmodId = "ccaddon"\nversion = "1.0.0"\ndisplayName = "CC-Test Addon"\ndescription = "Made by tester A"\n[[dependencies.ccaddon]]\nmodId = "controlify"\ntype = "required"\nversionRange = "[0,)"\nordering = "NONE"\nside = "BOTH"\n')
        z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
    data = b.getvalue(); (P / "cc-addon-1.0.0.jar").write_bytes(data)
    addon = {"id": "TstMdAdd", "slug": "cc-test-addon", "type": "mod", "title": "CC-Test Addon", "about": "Needs Controlify.", "versions": [{"id": "TstAdd10", "date": "2026-12-10T12:00:00Z", "file": "cc-addon-1.0.0.jar", "number": "1.0.0", "sha1": hashlib.sha1(data).hexdigest(), "sha512": hashlib.sha512(data).hexdigest(), "size": len(data), "minecraft": B, "loader": "neoforge", "needs": [get("https://api.modrinth.com/v2/project/controlify")["id"]]}]}
    new = [pack, addon]; ids = {p["id"] for p in new}; f = P / "packs.json"; have = [p for p in json.loads(f.read_text(encoding="utf-8")) if p["id"] not in ids]; t = f.with_suffix(".tmp"); t.write_text(json.dumps(have + new, indent=1), encoding="utf-8"); os.replace(t, f)
    print(rel[-1], [x["path"] for x in files])
if __name__ == "__main__": main()
