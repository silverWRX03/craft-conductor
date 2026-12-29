"""1355's pack: a real resource pack and a real shader among its listed files, beside two mods."""
import json, os, urllib.parse
from mkpacks2 import API, P, get, make, mod
A = "26.1.2"
def other(slug, folder):
    vs = get(f"{API}/project/{slug}/version"); v = next((x for x in vs if A in x["game_versions"]), vs[0]); f = next((x for x in v["files"] if x["primary"]), v["files"][0])
    return {"path": f"{folder}/{f['filename']}", "hashes": f["hashes"], "env": {"client": "required", "server": "unsupported"}, "downloads": [f["url"]], "fileSize": f["size"]}
def main():
    files = [mod("fabric-api", A), mod("ferrite-core", A), other("fast-better-grass", "resourcepacks"), other("complementary-reimagined", "shaderpacks")]
    new = {"id": "TstPkLks", "slug": "cc-test-looks", "title": "CC-Test Looks Pack", "about": "Made by tester A.", "versions": [{"id": "TstLks10", "date": "2026-12-10T12:00:00Z", **make("cc-test-looks", "CC-Test Looks Pack", "1.0", A, files, {})}]}
    f = P / "packs.json"; have = [p for p in json.loads(f.read_text(encoding="utf-8")) if p["id"] != new["id"]]; t = f.with_suffix(".tmp"); t.write_text(json.dumps(have + [new], indent=1), encoding="utf-8"); os.replace(t, f)
    for x in files: print(x["path"].encode("ascii", "replace").decode(), x["fileSize"])
if __name__ == "__main__": main()
