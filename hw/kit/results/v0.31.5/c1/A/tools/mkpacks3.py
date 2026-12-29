"""1429's pack: 1.0 has Clumps' real file among its own files (overrides/mods), 1.1 lists the same file as a mod from Modrinth, 1.2 has it among its own again."""
import hashlib, json, os, urllib.request
from mkpacks2 import P, make, mod
A = "26.1.2"
def main():
    base = [mod("fabric-api", A), mod("ferrite-core", A)]; x = mod("clumps", A); name = x["path"].split("/")[1]
    data = urllib.request.urlopen(urllib.request.Request(x["downloads"][0], headers={"User-Agent": "mod-test-script/1.0"}), timeout=60).read()
    assert hashlib.sha1(data).hexdigest() == x["hashes"]["sha1"]
    own = {"overrides/mods/" + name: data}; vs = [("TstOwn10", "1.0", A, base, own), ("TstOwn11", "1.1", A, base + [x], {}), ("TstOwn12", "1.2", A, base, own)]
    new = {"id": "TstPkOwn", "slug": "cc-test-own", "title": "CC-Test Own Jar Pack", "about": "Made by tester A.", "versions": [{"id": i, "date": f"2026-12-{10 + n:02d}T12:00:00Z", **make("cc-test-own", "CC-Test Own Jar Pack", *v)} for n, (i, *v) in enumerate(vs)]}
    f = P / "packs.json"; have = [p for p in json.loads(f.read_text(encoding="utf-8")) if p["id"] != new["id"]]; t = f.with_suffix(".tmp"); t.write_text(json.dumps(have + [new], indent=1), encoding="utf-8"); os.replace(t, f)
    print(name, [(v["number"], v["size"]) for v in new["versions"]])
if __name__ == "__main__": main()
