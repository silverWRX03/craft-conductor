"""The pack for 1464 (#851): Minecraft 1.17 without mods, asking for Fabric 0.11.3 (its 1.0) and for 0.12.0 (its 1.1). Everything else in packs.json stays."""
import json, os
from mkpacks import P
from mkpacks2 import make


def main():
    slug, title, mc = "cc-test-oldfabric", "CC-Test Old Fabric Pack", "1.17"
    pack = {"id": "TstPkOlF", "slug": slug, "title": title, "about": "Made by tester A.", "versions": [
        {"id": i, "date": f"2026-12-1{n}T12:00:00Z", **make(slug, title, f"1.{n}", mc, [], {}, {"minecraft": mc, "fabric-loader": build})} for n, (i, build) in enumerate((("TstOlF10", "0.11.3"), ("TstOlF11", "0.12.0")))]}
    f = P / "packs.json"; packs = [x for x in json.loads(f.read_text(encoding="utf-8")) if x["id"] != pack["id"]] + [pack]
    t = f.with_suffix(".tmp"); t.write_text(json.dumps(packs, indent=1), encoding="utf-8"); os.replace(t, f)
    print(slug, [(v["number"], v["minecraft"], v["loader"], v["size"]) for v in pack["versions"]])


if __name__ == "__main__": main()
