"""Modpacks of my own, handed out by the stand-in for Modrinth (tools/standin.py) to my panel and my friend only; everything else comes from the real sites."""
import importlib.util, zipfile
from flib import *
if os.environ.get("GITHUB_ACTIONS") and not importlib.util.find_spec("cryptography"):  # (the stand-in makes its own certificate; only on GitHub's computers something is installed)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "cryptography"], check=True, creationflags=NW)
PORTP = 30173


class Browser(friendlib.Browser):
    """The friend's browser: one plain page, "main"."""
    def __init__(self, **more): super().__init__(); self.js("return S.plain('main', arg)", more, None)


CA = TOOLS / "ca" / "ca.pem"
def fetch(u): return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "mod-test-script/1.0"}), timeout=60).read()
def fabric_loader(mc="26.1.2"): return next(x["loader"]["version"] for x in json.loads(fetch(f"https://meta.fabricmc.net/v2/versions/loader/{mc}")) if x["loader"]["stable"])


class Pack:
    """with Pack("name1430") as p: p.publish(1, {"overrides/config/a.toml": "..."}); the panel runs with the stand-in inside the with."""
    def __init__(self, slug, title, net=None):
        """net: a Net (netproxy.py) between the panel and the stand-in, so that the panel's internet can be cut."""
        self.net = net; self.data, self.slug = BASE / "friends" / f"standin-{slug}", slug; self.id = ("F" + re.sub(r"\W", "", slug) + "pck")[:8].ljust(8, "0"); self.title = title; self.p = None
        shutil.rmtree(self.data, ignore_errors=True); self.data.mkdir(parents=True); (TOOLS / "ca").mkdir(exist_ok=True); self.loader = fabric_loader()
        (self.data / "project.json").write_text(json.dumps({"id": self.id, "slug": f"{slug}-f", "project_type": "modpack", "team": self.id, "title": title, "description": "A test", "body": "", "client_side": "required",
            "server_side": "required", "categories": [], "loaders": ["fabric"], "game_versions": ["26.1.2"], "versions": [self.vid(n) for n in range(1, 6)], "downloads": 1, "followers": 0, "icon_url": None, "status": "approved",
            "published": "2026-01-01T00:00:00Z", "updated": "2026-03-01T00:00:00Z", "license": {"id": "MIT", "name": "MIT", "url": None}, "gallery": []}))
    def vid(self, n): return self.id[:7] + str(n)
    @property
    def via(self): return {"HTTPS_PROXY": f"http://127.0.0.1:{PORTP}", "SSL_CERT_FILE": str(CA)}
    def publish(self, nr, files, index=()):
        """Version nr: files {path in the .mrpack: text or bytes}, and the mods it lists from Modrinth (index entries)."""
        f = self.data / f"{self.slug}-{nr}.mrpack"
        with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("modrinth.index.json", json.dumps({"formatVersion": 1, "game": "minecraft", "name": self.title, "versionId": f"1.{nr}", "files": list(index), "dependencies": {"minecraft": "26.1.2", "fabric-loader": self.loader}}))
            for k, v in files.items(): z.writestr(k, v)
        d = f.read_bytes(); vj = self.data / "versions.json"; vs = [v for v in (json.loads(vj.read_text()) if vj.exists() else []) if v["id"] != self.vid(nr)]
        vs.append({"id": self.vid(nr), "project_id": self.id, "author_id": self.id, "name": f"{self.title} 1.{nr}", "version_number": f"1.{nr}", "version_type": "release", "status": "listed", "featured": False,
                   "date_published": f"2026-0{nr}-01T00:00:00Z", "game_versions": ["26.1.2"], "loaders": ["fabric"], "dependencies": [], "changelog": "", "downloads": 1,
                   "files": [{"filename": f.name, "url": f"https://cdn.modrinth.com/data/{self.id}/versions/{self.vid(nr)}/{f.name}", "primary": True, "size": len(d), "hashes": {"sha1": hashlib.sha1(d).hexdigest(), "sha512": hashlib.sha512(d).hexdigest()}}]})
        vj.write_text(json.dumps(vs))
    def hand_mod(self, version):
        """A mod of my own (a Fabric mod that does nothing) that's only on "GitHub": the server gets it with the pack, friends download it by hand. Its index entry."""
        f = self.data / f"handmod-{version}.jar"
        with zipfile.ZipFile(f, "w") as z: z.writestr("fabric.mod.json", json.dumps({"schemaVersion": 1, "id": "handmod", "version": version, "name": "Hand Mod", "environment": "*"})); z.writestr("readme.txt", version)
        d = f.read_bytes(); return {"path": f"mods/{f.name}", "hashes": {"sha1": hashlib.sha1(d).hexdigest(), "sha512": hashlib.sha512(d).hexdigest()}, "env": {"client": "required", "server": "required"},
                                    "downloads": [f"https://github.com/f-test/handmod/releases/download/{version}/{f.name}"], "fileSize": len(d)}
    def __enter__(self):
        (self.data / "standin.pid").unlink(missing_ok=True)
        self.p = subprocess.Popen([sys.executable, str(TOOLS / "standin.py"), str(PORTP), str(self.data)], creationflags=NW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); end = time.time() + 30
        while not (self.data / "standin.pid").exists() and time.time() < end: time.sleep(0.3)
        if self.net: self.net.upstream = PORTP
        self.panel_down(); self.panel_up(); return self
    def panel_down(self): kit.down(T)
    def panel_up(self):
        e = {**self.via, **(self.net.env if self.net else {})}; os.environ.update(e); kit.up(T)
        for k in e: os.environ.pop(k)
    def __exit__(self, *a): kit.down(T); self.p.terminate(); self.p.wait(10); kit.up(T); say("  the stand-in is off, the panel runs without it again")
    def handed_out(self): return (self.data / "standin.log").read_text(encoding="utf-8").count("OURS")


def boxes(b, page="main"):
    """What the friend's page asks them to do themselves: {"Download these yourself": [the files its links lead to], "Delete these files yourself": [names]}."""
    return b.js("""return page.$$eval('.notice.warn', (x) => Object.fromEntries(x.filter((e) => e.querySelector('ul') && e.querySelector('strong')).map((e) => [e.querySelector('strong').innerText.trim().replace(/:$/, ''),
        [...e.querySelectorAll('li')].map((l) => l.querySelector('a') ? decodeURIComponent(l.querySelector('a').href.split('/').pop()) : l.innerText.trim())])))""", None, page)


def mod_of(slug, mc="26.1.2", loader="fabric"):
    """The newest build of a real mod: (its file's name, address, hashes, size)."""
    return next(f for f in modrinth(f"/project/{slug}/version", loaders=[loader], game_versions=[mc])[0]["files"] if f["primary"])
def entry(slug, folder="mods", **more):
    x = mod_of(slug, **more); return {"path": f"{folder}/{x['filename']}", "hashes": x["hashes"], "env": {"client": "required", "server": "required"}, "downloads": [x["url"]], "fileSize": x["size"]}


def made(fr, since=0.0):
    """The files made for the Modrinth App and CurseForge in the friend's Downloads: {".mrpack": path, ".zip": path} (the newest of each)."""
    r = {}
    for p in sorted((fr.user / "Downloads").rglob("*"), key=lambda p: p.stat().st_mtime):
        if p.suffix in (".mrpack", ".zip") and p.stat().st_mtime >= since: r[p.suffix] = p
    return r


def inside(path):
    """{name: bytes} of a made file; a name that's in it twice is said."""
    with zipfile.ZipFile(path) as z:
        n = z.namelist(); twice = sorted({x for x in n if n.count(x) > 1})
        if twice: raise RuntimeError(f"twice in {path.name}: {twice}")
        return {x: z.read(x) for x in n}


def list_in(path, tmp):
    """The multiplayer list inside a made file, read as Minecraft reads it: [[name, address]]."""
    f = tmp / f"servers-{path.suffix[1:]}.dat"; f.write_bytes(inside(path)["overrides/servers.dat"]); return servers_dat(f)
