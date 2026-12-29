"""Does the real loader start these mods? A plain Fabric server, without Craft Conductor, on 127.0.0.1 and one of tester A's ports: python plainfabric.py pack <words> <version> | mods <minecraft> <slug> ...
Downloads from Modrinth and Fabric's own site into practice/plain/<name>; takes a Minecraft slot; the PC's own Java 21."""
import hashlib, io, json, re, shutil, subprocess, sys, time, urllib.parse, urllib.request, zipfile
from pathlib import Path
A = Path(__file__).resolve().parent.parent; H = Path("E:/craft-conductor/helpers"); NW = 0x08000000 | 0x4000; JAVA = next((str(x) for x in Path("C:/Program Files/Java").glob("jdk-21*/bin/java.exe")), "java")  # (Minecraft 1.20.5 to 1.21.x: Java 21)
def R(u): return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "mod-test-script/1.0"}), timeout=120).read()
def J(u): return json.loads(R(u))
API = "https://api.modrinth.com/v2"
def fits(v, mc): return "fabric" in v["loaders"] and mc in v["game_versions"]
if sys.argv[1] == "pack":
    hits = J(f"{API}/search?" + urllib.parse.urlencode({"query": sys.argv[2], "facets": '[["project_type:modpack"]]', "limit": 20}))["hits"]; p = next(h for h in hits if h["slug"] == sys.argv[2] or h["title"].strip().lower() == sys.argv[2].lower())
    v = next(v for v in J(f"{API}/project/{p['project_id']}/version") if sys.argv[3] in v["version_number"] + v["name"]); z = zipfile.ZipFile(io.BytesIO(R(next(f for f in v["files"] if f["primary"])["url"]))); i = json.loads(z.read("modrinth.index.json"))
    mc, ld = i["dependencies"]["minecraft"], i["dependencies"]["fabric-loader"]; files = [(f["path"].split("/")[-1], f["downloads"][0], f["hashes"]["sha1"]) for f in i["files"] if f["path"].startswith("mods/") and f.get("env", {}).get("server") != "unsupported"]; name = f"{p['slug']}-{v['version_number']}"
else:
    mc = sys.argv[2]; ld = next(x["loader"]["version"] for x in J(f"https://meta.fabricmc.net/v2/versions/loader/{mc}") if x["loader"]["stable"]); files = []; name = "-".join(sys.argv[2:])
    for s in sys.argv[3:]:
        v = next(v for v in J(f"{API}/project/{s}/version") if fits(v, mc)); f = next(f for f in v["files"] if f["primary"]); files.append((f["filename"], f["url"], f["hashes"]["sha1"]))
if mc.startswith("26"): JAVA = str(next(Path("E:/craft-conductor/servers/v0.31.3-win11/home/.craft-conductor/java/25").glob("*/*/bin/java.exe"), None) or next(Path("E:/craft-conductor/servers/v0.31.3-win11/home/.craft-conductor/java/25").rglob("bin/java.exe")))  # (Minecraft 26.x: Java 25, the one of my own home)
name = re.sub(r"[^\w.-]", "_", name); D = A / "practice/plain" / name; shutil.rmtree(D, ignore_errors=True); (D / "mods").mkdir(parents=True)
print(name, "Minecraft", mc, "Fabric", ld, len(files), "files")
for n, u, h in files:
    d = R(u); assert hashlib.sha1(d).hexdigest() == h, n; (D / "mods" / n).write_bytes(d)
if sys.argv[1] == "pack":  # its own files too (config/...), but never its server.properties
    for top in ("overrides/", "server-overrides/"):
        for x in z.infolist():
            r = x.filename[len(top):] if x.filename.startswith(top) and not x.is_dir() else ""
            if r and ".." not in r.split("/") and ":" not in r and r.split("/")[0] in ("config", "mods", "defaultconfigs"): (D / r).parent.mkdir(parents=True, exist_ok=True); (D / r).write_bytes(z.read(x))
inst = next(x["version"] for x in J("https://meta.fabricmc.net/v2/versions/installer") if x["stable"]); (D / "server.jar").write_bytes(R(f"https://meta.fabricmc.net/v2/versions/loader/{mc}/{ld}/{inst}/server/jar"))
(D / "eula.txt").write_text("eula=true\n"); (D / "server.properties").write_text("server-ip=127.0.0.1\nserver-port=25715\nonline-mode=true\nwhite-list=true\nlevel-type=minecraft\\:flat\n")
print(subprocess.run([sys.executable, H / "mcslot.py", "take", "A-plain", "1500"], capture_output=True, text=True, creationflags=NW).stdout.strip())
try:
    out = open(D / "out.txt", "w", encoding="utf-8"); p = subprocess.Popen([JAVA, "-Xmx3G", "-Dfile.encoding=UTF-8", "-jar", "server.jar", "nogui"], cwd=D, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT, creationflags=NW, text=True); t = time.time(); done = False
    while p.poll() is None and time.time() - t < 420 and not done: time.sleep(1); done = "Done (" in (D / "out.txt").read_text(encoding="utf-8", errors="replace")
    if p.poll() is None:
        try: p.stdin.write("stop\n"); p.stdin.flush(); p.wait(90)
        except Exception: p.kill(); p.wait(20)
finally: print(subprocess.run([sys.executable, H / "mcslot.py", "free", "A-plain"], capture_output=True, text=True, creationflags=NW).stdout.strip())
o = (D / "out.txt").read_text(encoding="utf-8", errors="replace"); print("exit", p.returncode, "started:", done, "after", round(time.time() - t), "s")
for l in o.splitlines():
    if re.search(r"Done \(|Starting Minecraft server on|Incompatible|Loading \d+ mods|viafabric|via-?\d|c2me|requires|wrong|FormattedException", l, re.I): print("  ", l[:200])
