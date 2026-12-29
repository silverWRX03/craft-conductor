"""1291's second part: NeoForge mods (26.2). CC Window and CC Lamp do what a players' mod does on a server: their start class asks for Minecraft's own game window (net.minecraft.client.Minecraft). CC Broken and CC Cracked have a fault of another kind (an IllegalStateException). NeoForge names both ("... has failed to load correctly"); Fabric names only the first. Classes: tools/neomods (made with javac). As mods on the stand-in for Modrinth."""
import hashlib, io, json, os, pathlib, zipfile
from mkpacks2 import P
HERE = pathlib.Path(__file__).parent
def jar(mid, name, cls):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("META-INF/neoforge.mods.toml", f'modLoader = "javafml"\nloaderVersion = "[1,)"\nlicense = "MIT"\n[[mods]]\nmodId = "{mid}"\nversion = "1.0.0"\ndisplayName = "{name}"\ndescription = "Made by tester A"\n')
        z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n"); z.write(HERE / f"neomods/out/cctest_{mid}/{cls}.class", f"cctest_{mid}/{cls}.class")
    return b.getvalue()
def main():
    new = []
    for pid, vid, slug, mid, name, cls in (("TstMdOne", "TstOne10", "cc-test-window", "ccwindow", "CC Window", "Window"), ("TstMdTwo", "TstTwo99", "cc-test-lamp", "cclamp", "CC Lamp", "Lamp"),
                                           ("TstMdBrk", "TstBrk10", "cc-test-broken", "ccbroken", "CC Broken", "Broken"), ("TstMdCrk", "TstCrk10", "cc-test-cracked", "cccracked", "CC Cracked", "Cracked")):
        d = jar(mid, name, cls); f = f"{mid}-1.0.0.jar"; (P / f).write_bytes(d)
        new.append({"id": pid, "slug": slug, "type": "mod", "title": name, "about": "Made by tester A.", "versions": [{"id": vid, "date": "2026-12-10T12:00:00Z", "file": f, "number": "1.0.0", "sha1": hashlib.sha1(d).hexdigest(), "sha512": hashlib.sha512(d).hexdigest(), "size": len(d), "minecraft": "26.2", "loader": "neoforge"}]})
    ids = {p["id"] for p in new}; f = P / "packs.json"; have = [p for p in json.loads(f.read_text(encoding="utf-8")) if p["id"] not in ids]; t = f.with_suffix(".tmp"); t.write_text(json.dumps(have + new, indent=1), encoding="utf-8"); os.replace(t, f); print([p["title"] for p in new])
if __name__ == "__main__": main()
