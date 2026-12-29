"""1291: a mod whose name begins with another's ("Controlify Extras"), with an id of its own; there's no real one on Modrinth. It does nothing. NeoForge 26.2."""
import hashlib, io, json, os, zipfile
from mkpacks2 import P
def main():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("META-INF/neoforge.mods.toml", 'modLoader = "lowcodefml"\nloaderVersion = "[1,)"\nlicense = "MIT"\n[[mods]]\nmodId = "ccextras"\nversion = "1.0.0"\ndisplayName = "Controlify Extras"\ndescription = "Made by tester A"\n')
        z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
    d = b.getvalue(); (P / "controlify-extras-1.0.0.jar").write_bytes(d)
    new = {"id": "TstMdExt", "slug": "cc-test-extras", "type": "mod", "title": "Controlify Extras", "about": "Made by tester A.", "versions": [{"id": "TstExt10", "date": "2026-12-10T12:00:00Z", "file": "controlify-extras-1.0.0.jar", "number": "1.0.0", "sha1": hashlib.sha1(d).hexdigest(), "sha512": hashlib.sha512(d).hexdigest(), "size": len(d), "minecraft": "26.2", "loader": "neoforge"}]}
    f = P / "packs.json"; have = [p for p in json.loads(f.read_text(encoding="utf-8")) if p["id"] != new["id"]]; t = f.with_suffix(".tmp"); t.write_text(json.dumps(have + [new], indent=1), encoding="utf-8"); os.replace(t, f); print("ok", len(d))
if __name__ == "__main__": main()
