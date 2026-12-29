"""1273, 1283, 1290, 1300 for real on a clean Windows computer (GitHub's): python uninst.py <exe> <case ...>. Real program, real Minecraft servers, real junctions, real uninstall."""
import shutil, tempfile
from hwlib import *
EXE = os.path.abspath(sys.argv[1]); BASE = os.environ.get("RUNNER_TEMP", "C:\\t") + "\\cc-un"; FAR = os.environ.get("CC_FAR", ("C:" if BASE[:2].upper() == "D:" else "D:") + "\\cc-far"); os.makedirs(BASE, exist_ok=True); os.makedirs(FAR, exist_ok=True); N = [0]
J = lambda link, to: subprocess.run(["cmd", "/c", "mklink", "/J", link, to], check=True, capture_output=True)
def files(d): return sorted(os.path.relpath(os.path.join(r, f), d) for r, _, fs in os.walk(d) for f in fs if f != "session.lock") if os.path.isdir(d) else None
class Home:
    def __init__(h, name):
        N[0] += 1; h.port = 8800 + N[0]; h.d = f"{BASE}\\{name}"; shutil.rmtree(h.d, ignore_errors=True); h.home = h.d + "\\home"; os.makedirs(h.home); h.exe = shutil.copy(EXE, h.d + "\\craft-conductor-windows-x64.exe"); h.s = h.home + "\\servers"; h.open()
    def open(h): h.p, h.w = panel(h.exe, h.home, h.port)
    def from_folder(h, d):
        h.p = subprocess.Popen([h.exe, "start", "--no-browser", "--web-port", str(h.port)], cwd=d, env={**os.environ, "CRAFT_CONDUCTOR_HOME": h.home}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        h.w = wait("the panel", lambda: Web(h.port, open(h.home + "\\pw.txt").read()), 120)
    def quit(h): h.w.post("/api/hub/quit"); h.p.wait(90)
    def server(h, name, port):
        sid = create(h.w, name=name, motd=name, loader="vanilla", minecraft="latest", port=port); h.backup(sid); return sid
    def server_of(h, name, loader, port): return create(h.w, name=name, motd=name, loader=loader, minecraft="26.1.2" if loader != "purpur" else "latest", port=port)
    def backup(h, sid): h.w.post("/api/backups/create", {}, sid=sid); x = job(h.w, sid); say("  backup:", (x.get("last_job") or {}).get("message"))
    def plan(h, **t):
        r = h.w.get("/api/hub/uninstall?" + "&".join(f"{k}=1" for k in t)); r["todo"] = "\n".join(p["manual"] or "" for p in r["parts"]); r["keeps"] = "\n".join(p["action"] for p in r["parts"] if p["kept"]); return r
    def uninstall(h, red_ok=False, **t):
        i = h.w.post("/api/hub/uninstall", {**t, "password": open(h.home + "\\pw.txt").read()})["id"]
        a = wait("the report", lambda: (x := h.w.get("/api/hub/uninstall/progress?id=" + i))["state"] != "running" and x, 400, 1)
        a["text"] = json.dumps(a, ensure_ascii=False).replace("\\\\", "\\"); red = [s for s in a.get("steps", []) if s.get("status") in ("failed", "error", "bad")]; (say if red_ok else check)(*((f"NOTE red marks: {red}",) if red_ok else (not red, f"no step has a red mark {red}")))
        say("  report:", a["text"][:1800]); h.p.wait(90); return a
def toml_dir(h, sid, to):
    f = f"{h.s}\\{sid}\\craft-conductor.toml"; s = open(f, encoding="utf-8").read(); n = re.sub(r'(?m)^dir\s*=.*$', "dir = " + json.dumps(to.replace("\\", "/")), s.split("[backups]")[1], count=1) if re.search(r'(?m)^dir\s*=', s.split("[backups]")[1].split("\n[")[0]) else "\ndir = " + json.dumps(to.replace("\\", "/")) + s.split("[backups]")[1]
    open(f, "w", encoding="utf-8").write(s.split("[backups]")[0] + "[backups]" + n)
def c1273():
    h = Home("1273a"); a, b = h.server("Alpha", 25601), h.server("Beta", 25602); h.quit(); fa, fw = f"{FAR}\\alpha-moved", f"{FAR}\\beta-world"
    shutil.move(f"{h.s}\\{a}", fa); J(f"{h.s}\\{a}", fa); shutil.move(f"{h.s}\\{b}\\server\\world", fw); J(f"{h.s}\\{b}\\server\\world", fw); A, W = files(fa), files(fw); h.open(); p = h.plan(servers=1, backups=1); say("for you to do:", p["todo"]); r = h.uninstall(servers=True, backups=True)
    check(files(fa) == A and any("backups" in x for x in A), f"the moved server is complete, with its backups ({len(A)} files)"); check(files(fw) == W, f"the moved world is complete ({len(W)} files)"); check(f"{h.s}\\{a} is a link or junction" in r["text"] and f"{h.s}\\{a}\\backups" in r["text"] and fw.lower() in r["text"].lower(), "Left for you to do names the server and its backups (by the link, which stays) and the world's folder on the other drive"); check(os.path.isdir(f"{h.s}\\{a}"), "the link still opens the moved server"); check(not os.path.exists(f"{h.s}\\{b}"), "the second server is gone")
    h = Home("1273b"); a, b = h.server("Alpha", 25601), h.server("Beta", 25602); h.quit(); fs = f"{FAR}\\servers-moved"; shutil.move(h.s, fs); J(h.s, fs); S = files(fs); h.open(); r = h.uninstall(backups=True); bk = [x for x in S if "\\backups\\" in x and x.endswith(".gz")]
    check(all(os.path.exists(f"{fs}\\{x}") for x in bk) and len(bk) == 2, f"the backups stay: {bk}"); check(all(x in r["text"] for x in (f"{fs}\\{a}", f"{fs}\\{b}")) or r["text"].count("backups") > 1, "the report names each server's")
    h = Home("1273c"); a = h.server("Alpha", 25601); el = h.d + "\\elsewhere"; os.makedirs(el); r = h.w.get("/api/hub"); h.quit(); shutil.move(f"{h.s}\\{a}", el + "\\old"); h.open()
    h.quit(); h.from_folder(el + "\\old")  # (added the way the program does it: started from that folder)
    n = len(h.w.get("/api/hub")["servers"]); h.quit(); shutil.move(el, FAR + "\\elsewhere"); J(el, FAR + "\\elsewhere"); E = files(FAR + "\\elsewhere"); h.open(); p = h.plan(servers=1, backups=1); say("servers on the list:", n, "| counted:", p["servers"], p["worlds"], "|", p["todo"])
    check(n == 1 and p["servers"] == 0 and p["worlds"] == 0, "the question doesn't count it or its world"); check("old" in p["todo"] and "backups" in p["todo"], "For you to do names its folder and its backups"); h.uninstall(servers=True, backups=True); check(files(FAR + "\\elsewhere") == E, "all of it is still there")
    h = Home("1273d"); a, b = h.server("Alpha", 25601), h.server("Beta", 25602); h.quit(); fs = f"{FAR}\\servers-d"; shutil.move(h.s, fs); J(h.s, fs)
    h.from_folder(f"{fs}\\{a}"); say("listed:", [(x["id"], x.get("root") or x.get("path")) for x in h.w.get("/api/hub")["servers"]]); h.quit()
    S = files(fs); h.open(); p = h.plan(servers=1, backups=1); check(p["servers"] == 0, f"no server is counted ({p['servers']})"); h.uninstall(red_ok=True, servers=True, backups=True); check([x for x in files(fs) if ".log" not in x] == [x for x in S if ".log" not in x], "everything on the other drive is still there")
def c1283():
    h = Home("1283a"); a = h.server("Alpha", 25611); h.quit(); o = f"{FAR}\\other backups"; os.makedirs(o, exist_ok=True); toml_dir(h, a, o); h.open(); h.backup(a); one, two = files(f"{h.s}\\{a}\\backups"), files(o); check(sum(x.endswith(".gz") for x in one) == 1 == sum(x.endswith(".gz") for x in two), f"the first in its own folder {one}, the second in the new one {two}")
    p = h.plan(servers=1); say("kept:", p["keeps"]); check(o.lower() in p["keeps"].lower().replace("/", "\\") and f"{a}\\backups" in p["keeps"], "Kept names both folders"); r = h.uninstall(servers=True)
    check(files(f"{h.s}\\{a}\\backups") == one and files(o) == two and not os.path.exists(f"{h.s}\\{a}\\server"), "server and world gone, both backups there"); check(o.lower() in r["text"].lower() and f"{a}\\backups" in r["text"], "the report names both folders")
    h = Home("1283b"); a = h.server("Alpha", 25611); h.quit(); o = f"{FAR}\\other backups b"; os.makedirs(o, exist_ok=True); toml_dir(h, a, o); h.open(); h.backup(a); h.uninstall(servers=True, backups=True); check(not [x for x in (files(o) or []) if x.endswith(".gz")] and not os.path.exists(f"{h.s}\\{a}"), "with backups ticked both are gone")
def c1290():
    h = Home("1290a"); a, b = h.server("Alpha", 25621), h.server("Beta", 25622); h.quit(); A = f"{h.s}\\{a}"; os.rename(A + "\\backups", A + "\\saves"); os.makedirs(f"{FAR}\\o1290", exist_ok=True); toml_dir(h, a, f"{FAR}\\o1290"); J(f"{h.s}\\{b}\\backups\\linked", A + "\\server\\world"); W, S, B = files(A + "\\server\\world"), files(A + "\\saves"), [x for x in files(f"{h.s}\\{b}\\backups") if not x.startswith("linked")]
    h.open(); p = h.plan(servers=1); say("kept:", p["keeps"]); say("for you to do:", p["todo"]); check(A + "\\saves" in p["keeps"], "Kept names Alpha's saves folder"); check("world" in p["todo"] and "linked" in p["todo"], "For you to do says that Alpha's world stays because of the junction"); r = h.uninstall(servers=True)
    check(files(A + "\\saves") == S and files(A + "\\server\\world") == W and [x for x in files(f"{h.s}\\{b}\\backups") if not x.startswith("linked")] == B, "the backup in saves, Beta's backup and Alpha's world are still there"); check(not os.path.exists(A + "\\server\\server.properties") and not os.path.exists(f"{h.s}\\{b}\\server"), "both servers are gone"); check("saves" in r["text"] and "linked" in r["text"], "the report says the same")
    h = Home("1290b"); a = create(h.w, name="Mods", motd="Mods", loader="fabric", minecraft="26.1.2", port=25621); h.backup(a); h.quit(); A = f"{h.s}\\{a}"; os.makedirs(A + "\\server\\mods", exist_ok=True); open(A + "\\server\\mods\\keep.txt", "w").write("x"); shutil.move(A + "\\server\\mods", A + "\\backups\\mods"); J(A + "\\server\\mods", A + "\\backups\\mods"); M = files(A + "\\backups\\mods"); h.open(); r = h.uninstall(backups=True)
    check(not [x for x in files(A + "\\backups") if x.endswith(".gz")] and files(A + "\\server\\mods") == M, f"the backup is gone, the server has its mods {M}"); check("backups\\mods" in r["text"], "the report names that folder")
    h = Home("1290c"); a, b = h.server("Alpha", 25621), h.server("Beta", 25622); p = h.plan(servers=1); r = h.uninstall(servers=True); check(not re.search(r"\blink|junction|leads", p["todo"] + p["keeps"] + r["text"]), "two ordinary servers: nothing about links")
def c1300():
    h = Home("1300"); a, b = h.server("Alpha", 25631), h.server("Beta", 25632); start(h.w, a); stop(h.w, a)
    h.w.post("/api/settings", {"backup_include": ["world", "mods", "configs", "players", "maps", "logs", "secrets"]}, sid=a); h.backup(a); h.quit()  # (Backup settings: with the logs in it, the first backup makes the lock key)
    check(os.path.exists(h.home + "\\.craft-conductor\\backup.key"), "the backup made its lock key")
    st = h.home + "\\.craft-conductor"; f = f"{FAR}\\java-moved"; shutil.move(st + "\\java", f); J(st + "\\java", f); F = files(f); h.open(); say("backup key there:", os.path.exists(st + "\\backup.key")); p = h.plan(keep_lockbox_key=1); say("for you to do:", p["todo"]); check(f.lower() in p["todo"].lower(), "For you to do names the folder on the other drive")
    r = h.uninstall(keep_lockbox_key=True); left = os.listdir(st) if os.path.isdir(st) else None; check(left == ["backup.key"], f"only backup.key is left: {left}"); check(files(f) == F, f"the java folder on the other drive is complete ({len(F)} files)"); check(f.lower() in r["text"].lower(), "the report says the same")
MC = os.path.join(os.environ["APPDATA"], ".minecraft"); PF = MC + "\\launcher_profiles.json"
def launcher():
    """The Minecraft Launcher's folder as it is after its first start (the launcher itself needs somebody's Microsoft account)."""
    shutil.rmtree(MC, ignore_errors=True); os.makedirs(MC); json.dump({"profiles": {"mine": {"name": "Latest Release", "type": "latest-release", "lastVersionId": "latest-release", "created": "2026-01-01T00:00:00.000Z", "lastUsed": "2026-01-01T00:00:00.000Z", "icon": "Grass"}}, "settings": {}, "version": 3}, open(PF, "w"), indent=2)
profiles = lambda: json.load(open(PF, encoding="utf-8"))["profiles"]
def edit(fn): d = json.load(open(PF, encoding="utf-8")); fn(d["profiles"]); json.dump(d, open(PF, "w", encoding="utf-8"), indent=2)
def play(h, sid):
    """Play on this computer, with the Minecraft Launcher: the same setup, asked for on the command line."""
    r = subprocess.run([h.exe, "join", "--from-server", f"{h.s}\\{sid}", "--launcher", "minecraft", "--yes", "--no-launcher"], env={**os.environ, "CRAFT_CONDUCTOR_HOME": h.home}, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=600)
    k = [x for x, p in profiles().items() if (p.get("gameDir") or "").lower().endswith("\\craft-conductor\\" + sid.lower())]; check(r.returncode == 0 and len(k) == 1, f"{sid} is in the launcher: {k} {r.stdout[-300:] if not k else ''}"); return k[0]
def world(h, sid, d): shutil.copytree(f"{h.s}\\{sid}\\server\\world", d, ignore=shutil.ignore_patterns("session.lock")); return files(d)
def c1299():
    launcher(); h = Home("1299"); a, b = h.server("Alpha", 25641), h.server("Beta", 25642); start(h.w, a); stop(h.w, a); ka, kb = play(h, a), play(h, b); G = MC + "\\craft-conductor"; W = world(h, a, f"{G}\\{b}\\saves\\Mine")
    p = h.plan(games=1); say("list:", p["todo"], "|", p["keeps"]); new = f"{FAR}\\game-1299"; os.makedirs(new); edit(lambda x: x[kb].update(gameDir=new)); r = h.uninstall(games=True); P = profiles()
    check(ka not in P and not os.path.exists(f"{G}\\{a}"), "the other installation and its folder are gone"); check(P.get(kb, {}).get("gameDir") == new, "the changed one is still in the launcher"); check(files(f"{G}\\{b}\\saves\\Mine") == W, f"its old game folder is there with its world ({len(W)} files)"); check("mine" in P, "the launcher's own installation is untouched"); check("Beta" in r["text"], "the report names the changed installation")
def c1305():
    launcher(); h = Home("1305"); a, b = h.server("Alpha", 25643), h.server("Sky", 25644); start(h.w, a); stop(h.w, a); ka, kb = play(h, a), play(h, b); G = MC + "\\craft-conductor"; W = world(h, a, f"{G}\\{a}\\saves\\Mine")
    p = h.plan(games=1); edit(lambda x: x[kb].update(gameDir=f"{G}\\{a}")); r = h.uninstall(games=True); P = profiles()
    check(ka not in P, "Alpha's installation is gone"); check(files(f"{G}\\{a}\\saves\\Mine") == W, f"its folder is there with the world ({len(W)} files)"); check(P.get(kb, {}).get("gameDir") == f"{G}\\{a}", "Sky's opens that folder"); check("is also the game folder of the installation" in r["text"] and "Sky" in r["text"], "the report says why it stays")
def c1311():
    launcher(); h = Home("1311"); a, b = h.server("Alpha", 25645), h.server("Sky", 25646); start(h.w, a); stop(h.w, a); ka, kb = play(h, a), play(h, b); G = MC + "\\craft-conductor"; W = world(h, a, f"{G}\\{a}\\saves\\Mine"); own = f"{FAR}\\own-1311"; os.makedirs(own)
    edit(lambda x: x.update(own={"name": "My own", "type": "custom", "lastVersionId": "latest-release", "gameDir": own, "created": "2026-01-01T00:00:00.000Z", "lastUsed": "2026-01-01T00:00:00.000Z"})); J(own + "\\saves", f"{G}\\{a}\\saves")
    p = h.plan(games=1); say("for you to do:", p["todo"], "| worlds:", p["worlds"]); check("saves wasn't deleted" in p["todo"] and own.lower() in p["todo"].lower(), "For you to do says that Alpha's saves stays, and why"); g = [x for x in p["parts"] if x["key"] == "games"]; say("  the games' line:", json.dumps(g)[:900]); check(g and not re.search(r"\b[1-9]\d* (single-player )?world", json.dumps(g).replace("wasn't", "")), "that world isn't counted")
    r = h.uninstall(games=True); P = profiles(); check(ka not in P and kb not in P and "own" in P, "both are gone from the launcher, your own is there"); check(not os.path.exists(f"{G}\\{b}"), "Sky's folder is gone"); check(os.listdir(f"{G}\\{a}") == ["saves"], f"of Alpha's only saves is left: {os.listdir(f'{G}/{a}')}"); check(files(own + "\\saves\\Mine") == W, "your own installation still has the world"); check("saves wasn't deleted" in r["text"], "the report says the same")
def c1312():
    prism = os.environ["APPDATA"] + "\\PrismLauncher"
    for kind in ("launcher", "Prism"):
        launcher(); h = Home("1312" + kind[0]); a, b = h.server_of("Alpha", "vanilla", 25647), h.server_of("Sky", "vanilla", 25648)  # (without a backup: those would be kept)
        for x in (a, b): start(h.w, x); stop(h.w, x)
        W = files(f"{h.s}\\{a}\\server\\world")
        if kind == "Prism": own = f"{prism}\\instances\\Mine\\minecraft"; os.makedirs(own); open(prism + "\\prismlauncher.cfg", "w").write("[General]\nInstanceDir=instances\n"); open(own + "\\..\\instance.cfg", "w").write("[General]\nname=Mine\nInstanceType=OneSix\n"); open(own + "\\..\\mmc-pack.json", "w").write('{"components":[{"uid":"net.minecraft","version":"26.3"}],"formatVersion":1}')
        else: own = f"{FAR}\\own-1312"; os.makedirs(own); edit(lambda x: x.update(own={"name": "My own", "type": "custom", "lastVersionId": "latest-release", "gameDir": own}))
        os.makedirs(own + "\\saves"); J(own + "\\saves\\Alpha", f"{h.s}\\{a}\\server\\world"); p = h.plan(servers=1); say("for you to do:", p["todo"]); check((p["servers"], p["worlds"]) == (2, 1), f"{kind}: the question says 2 servers and 1 world: {p['servers']}, {p['worlds']}"); check("world wasn't deleted" in p["todo"] and "saves\\Alpha" in p["todo"], "For you to do says that Alpha's world stays, and why")
        r = h.uninstall(servers=True); say("  about Sky:", re.findall(r"[^\",]*sky[^\",]*", r["text"], re.I)[:40]); check(not os.path.exists(f"{h.s}\\{b}"), f"Sky's folder is gone {[x[0] + ' ' + str(x[2]) for x in os.walk(h.s + chr(92) + b)][:12]}"); L = files(f"{h.s}\\{a}"); check(L == ["server\\world\\" + x for x in W], f"of Alpha's only the world is left ({len(W)} files): {[x for x in L if not x.startswith('server')][:5]}"); check(files(own + "\\saves\\Alpha") == W, "your own installation still has the world"); check("world wasn't deleted" in r["text"], "the report says the same")
def c1241():
    """The page in German, in the real browser: the list, the steps, the report, the file in Downloads; the command in English."""
    h = Home("1241"); a = h.server("Alpha", 25649); own = f"{FAR}\\link-1241"; h.quit(); shutil.move(f"{h.s}\\{a}\\backups", own); J(f"{h.s}\\{a}\\backups", own)
    r = subprocess.run([h.exe, "uninstall"], env={**os.environ, "CRAFT_CONDUCTOR_HOME": h.home}, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL); say("command:", r.stdout[-700:]); check("--yes" in r.stdout and "Nothing was changed" in r.stdout, "the command stays in English"); h.open()
    f = os.path.join(os.environ["USERPROFILE"], "Downloads", "Craft Conductor uninstall report.txt"); os.path.exists(f) and os.remove(f)
    r = subprocess.run(["node", os.path.join(os.path.dirname(os.path.abspath(__file__)), "german.cjs"), str(h.port), open(h.home + "\\pw.txt").read()], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=400); print(r.stdout[-6000:], r.stderr[-1500:]); check(r.returncode == 0, "the page: all in German")
    h.p.wait(120); t = open(f, encoding="utf-8").read() if os.path.exists(f) else ""; say("file:", t); check(bool(t) and not re.search(r"\b(the|deleted|folder|and|was|your)\b", t.replace(h.home, "").replace(own, "")), "the file in Downloads is in German")
def c1432():
    """The folder buttons, pressed on the page's own address: which Explorer windows are open then."""
    h = Home("1432"); W = lambda: subprocess.run(["powershell", "-NoProfile", "-Command", "(New-Object -ComObject Shell.Application).Windows() | ForEach-Object { try { $_.Document.Folder.Self.Path } catch {} }"], capture_output=True, text=True).stdout.split("\n")
    for loader, name, what, want in (("paper", "Papery", "plugins", "plugins"), ("purpur", "Purply", "plugins", "plugins"), ("fabric", "Fabby", "mods", "mods")):
        sid = h.server_of(name, loader, 25651 + "ppf".index(name[0].lower()) + len(loader)); d = f"{h.s}\\{sid}\\server"; say(name, "folders:", sorted(x for x in os.listdir(d) if os.path.isdir(d + "\\" + x)))
        r = subprocess.run(["node", os.path.join(os.path.dirname(os.path.abspath(__file__)), "folder.cjs"), str(h.port), open(h.home + "\\pw.txt").read(), sid, "Plugins folder" if what == "plugins" else "Mods folder"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=200); say("page:", r.stdout[-700:], r.stderr[-500:])
        try: got = wait("the window", lambda: [x.strip() for x in W() if x.strip().lower() == f"{d}\\{want}".lower()], 40)
        except TimeoutError: got = []
        check(bool(got), f"{name}: the folder {want} opens in Explorer: {got or W()}"); check(what == "mods" or not os.path.exists(d + "\\mods"), "no mods folder was made")
    h.quit()
for c in sys.argv[2:]:
    say("======", c)
    try: globals()["c" + c]()
    except Exception as e: import traceback; traceback.print_exc(); check(False, f"{c} stopped: {e}")
end()
