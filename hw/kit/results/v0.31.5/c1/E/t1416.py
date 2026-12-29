"""1416: a modpack's files that only got other capitals in its next version. The modpack is made here and handed out by a stand-in for
Modrinth (tools/standin.py: a proxy that only this panel and this friend use); everything else comes from the real sites."""
from elib import *
import zipfile
NAME, PORTP = "Test 1416", 30152
DATA = BASE / "friends" / "standin1416"
PID, VID = "E1416pck", {1: "E1416v01", 2: "E1416v02", 3: "E1416v03"}
VIA = {"HTTPS_PROXY": f"http://127.0.0.1:{PORTP}", "SSL_CERT_FILE": str(TOOLS / "ca" / "ca.pem")}


def publish(nr, jar, mod, toml, text):
    """Version nr of the modpack on the stand-in."""
    f = DATA / f"capitals-{nr}.mrpack"
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("modrinth.index.json", json.dumps({"formatVersion": 1, "game": "minecraft", "name": "Capitals", "versionId": f"1.{nr}", "files": [],
                                                      "dependencies": {"minecraft": "26.1.2", "fabric-loader": LOADER}}))
        z.writestr(f"overrides/mods/{jar}", mod); z.writestr(f"overrides/config/{toml}", text)
    d = f.read_bytes(); vs = json.loads((DATA / "versions.json").read_text()) if (DATA / "versions.json").exists() else []
    vs.append({"id": VID[nr], "project_id": PID, "author_id": PID, "name": f"Capitals 1.{nr}", "version_number": f"1.{nr}", "version_type": "release", "status": "listed", "featured": False,
               "date_published": f"2026-0{nr}-01T00:00:00Z", "game_versions": ["26.1.2"], "loaders": ["fabric"], "dependencies": [], "changelog": "", "downloads": 1,
               "files": [{"filename": f.name, "url": f"https://cdn.modrinth.com/data/{PID}/versions/{VID[nr]}/{f.name}", "primary": True, "size": len(d),
                          "hashes": {"sha1": hashlib.sha1(d).hexdigest(), "sha512": hashlib.sha512(d).hexdigest()}}]})
    (DATA / "versions.json").write_text(json.dumps(vs))


if __name__ == "__main__":
    t = Test(1416); shutil.rmtree(DATA, ignore_errors=True); DATA.mkdir(parents=True); (TOOLS / "ca").mkdir(exist_ok=True)
    LOADER = next(x["loader"]["version"] for x in json.loads(__import__("urllib.request").request.urlopen("https://meta.fabricmc.net/v2/versions/loader/26.1.2", timeout=30).read()) if x["loader"]["stable"])
    (DATA / "project.json").write_text(json.dumps({"id": PID, "slug": "capitals-e1416", "project_type": "modpack", "team": PID, "title": "Capitals", "description": "A test", "body": "", "client_side": "required",
                                                   "server_side": "required", "categories": [], "loaders": ["fabric"], "game_versions": ["26.1.2"], "versions": list(VID.values()), "downloads": 1, "followers": 0, "icon_url": None, "status": "approved",
                                                   "published": "2026-01-01T00:00:00Z", "updated": "2026-03-01T00:00:00Z", "license": {"id": "MIT", "name": "MIT", "url": None}, "gallery": []}))
    x = next(f for f in modrinth("/project/ferrite-core/version", loaders=["fabric"], game_versions=["26.1.2"])[0]["files"] if f["primary"])
    mod = __import__("urllib.request").request.urlopen(x["url"], timeout=60).read()
    publish(1, "Foo.jar", mod, "Foo.toml", "text = \"one\"\n")
    standin = subprocess.Popen([sys.executable, str(TOOLS / "standin.py"), str(PORTP), str(DATA)], creationflags=NW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + 30
    while not (DATA / "standin.pid").exists() and time.time() < end: time.sleep(0.3)
    fr, b, sid, w = Friend("t1416"), None, "", None; fr.more_env = VIA
    try:
        kit.down(T); os.environ.update(VIA); kit.up(T)
        for k in VIA: os.environ.pop(k)
        w = kit.session(T); b = Browser()
        sid = server(w, NAME, loader="fabric", minecraft="26.1.2", mods=[], friends=True, modpack_version=VID[1]); no_trial_start(sid)
        root = HOME / "servers" / sid / "server"

        def have(d): return [sorted(x for x in os.listdir(d / "mods") if x.lower().startswith("foo")), sorted([x, (d / "config" / x).read_text(encoding="utf-8").strip()] for x in os.listdir(d / "config") if x.lower().startswith("foo"))]
        def to(nr):
            w.post("/api/modpack/check", {}, sid=sid); w.post("/api/modpack/update", {"version": VID[nr]}, sid=sid); s = m.idle(w, sid, 900); return s["last_job"]
        t.eq("the server from the first version: mods, config", have(root), [["Foo.jar"], [["Foo.toml", 'text = "one"']]])
        fr.join(invite(w, sid)); fr.open(b); r = fr.add(b); t.eq("the friend's game set up", r["ends"], [["Prism Launcher", "ready"]])
        game = fr.game(list(fr.slugs().values())[0]); t.eq("the friend's files", have(game), [["Foo.jar"], [["Foo.toml", 'text = "one"']]])
        publish(2, "foo.jar", mod, "foo.toml", "text = \"two\"\n"); j = to(2)
        t.ok("the server updated to the second version: the message", lambda v: v[0] and "1.2" in v[1] and not re.search(r"yours|your changes|your own|backup|kept", v[1], re.I), [j["ok"], j["message"]])
        t.eq("its files", have(root), [["foo.jar"], [["foo.toml", 'text = "two"']]])
        fr.back(b); t.ok("the friend's list says", lambda v: v[0][1].startswith("changed"), fr.joined(b)); fr.update(b, NAME); r = fr.add(b); b.shot("1416", full=True)
        t.eq("Update at the friend's", r["ends"], [["Prism Launcher", "ready"]]); t.eq("the friend's files, by their new names", have(game), [["foo.jar"], [["foo.toml", 'text = "two"']]])
        publish(3, "foo.jar", mod, "foo.toml", "text = \"three\"\n"); j = to(3)
        t.ok("the third version: the message", lambda v: v[0] and "1.3" in v[1] and "left out as before" not in v[1], [j["ok"], j["message"]]); t.eq("its files", have(root), [["foo.jar"], [["foo.toml", 'text = "three"']]])
        t.ok("handed out by the stand-in (requests)", lambda v: v >= 6 and v < 100000, (DATA / "standin.log").read_text(encoding="utf-8").count("OURS"))
        t.done("t1416.py, 1416.png")
    finally:
        if b: b.close()
        fr.quit()
        if sid and "--keep" not in sys.argv: say(drop(w, sid))
        kit.down(T); standin.terminate(); standin.wait(10); kit.up(T)
