"""What only the real, visible Prism and Minecraft show. ONLY with the owner's yes: each step opens windows on their screen.
python visible_go.py 0       Prism's own window: the sign-in, the names and settings (1350, 1415). Ends when Prism is closed
python visible_go.py 1       1350: Launch joins the server
python visible_go.py 2       1422: the game's Multiplayer screen
python visible_go.py 3       1413, 1414, 1438: the server's update while the game is open, then with the game closed
python visible_go.py 4       1284: Zoomify on Minecraft 26.3, joins the server
python visible_go.py 5       1412, 1285: starts after Continue, the shader off, the resource pack on
python visible_go.py all     0 to 5 one after the other, then clean, and the test panel closed: what the owner's block needs
python visible_go.py check   opens nothing: is everything there for it?
python visible_go.py clean   deletes the sign-in (accounts.json) of this test folder, and nothing else
visible_make.py made the folder. A step ends when the owner closes the game, or after LOOK seconds (600), and
closes its game and Prism. The owner's own Prism and its folder are never used: every window here has --dir with the test folder."""
from elib import *
from prep import FUN
PRISM = json.loads(os.environ.get("VISIBLE_PRISM", "null")) or [str(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "PrismLauncher" / "prismlauncher.exe")]
DIR = Path(os.environ.get("VISIBLE_DIR") or BASE / "friends" / "visible" / "_appdata" / "PrismLauncher")
LOOK, JOIN = int(os.environ.get("LOOK", "600")), int(os.environ.get("JOIN", "240"))
# (the Java of my test home: Windows Firewall knows it already, so the Multiplayer screen brings up no question of Windows')
JAVA = Path(os.environ["VISIBLE_JAVA"]) if "VISIBLE_JAVA" in os.environ else next((HOME / ".craft-conductor" / "java" / "25").rglob("java.exe"))


def look(line): print("\nLOOK: " + line + "\n", flush=True)


def ours():
    """(Prism, games) of this test folder only, as process ids: --dir with this folder; Java started by it or with this folder in its command."""
    r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-CimInstance Win32_Process | ForEach-Object { '{0}|{1}|{2}|{3}' -f $_.ProcessId,$_.ParentProcessId,$_.Name,$_.CommandLine }"], capture_output=True, creationflags=NW)
    rows = [x.split("|", 3) for x in r.stdout.decode("utf-8", "replace").splitlines() if x.count("|") >= 3]; here = str(DIR).lower()
    rows = [(int(a), int(b), n.lower(), c.replace("/", "\\").lower()) for a, b, n, c in rows if a.isdigit() and b.isdigit()]
    prism = [a for a, b, n, c in rows if "--dir" in c and here in c and not n.startswith("java")]
    return prism, [a for a, b, n, c in rows if n.startswith("java") and (here in c or b in prism)]


def close_all():
    """Closes this folder's games, then its Prism: asked first (as the X does), ended after 30 seconds."""
    for which in (1, 0):
        for force in ([], ["/F"]):
            for pid in ours()[which]: subprocess.run(["taskkill", *force, "/PID", str(pid)], capture_output=True, creationflags=NW)
            end = time.time() + 30
            while ours()[which] and time.time() < end: time.sleep(1)
    left = ours(); say("closed: Prism and the game of the test folder" if left == ([], []) else f"STILL OPEN: {left}")


class Real:
    """One instance started in the real Prism, until close()."""
    def __init__(self, part, wait_s=900):
        self.dir = next(p for p in sorted((DIR / "instances").iterdir()) if part in p.name and (p / "instance.cfg").exists())
        self.game = next((self.dir / x for x in ("minecraft", ".minecraft") if (self.dir / x).is_dir()), self.dir / ".minecraft"); self.log = self.game / "logs" / "latest.log"; self.log.unlink(missing_ok=True); t0 = time.time()
        subprocess.Popen([*PRISM, "--dir", str(DIR), "--launch", self.dir.name], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        say(f"starting {self.dir.name}: Prism may load Minecraft first")
        look("if the game says  Welcome to Minecraft!  (its very first start), press Continue.")
        while not re.search("Sound engine started|OpenAL initialized|Error starting SoundSystem", self.text()):
            if time.time() - t0 > wait_s: raise RuntimeError(f"the game wasn't up after {wait_s} s")
            if time.time() - t0 > 20 and ours() == ([], []): raise RuntimeError("Prism closed before the game was up")
            time.sleep(2)
        say(f"the game is up after {time.time() - t0:.0f} s")

    def text(self): return self.log.read_text(encoding="utf-8", errors="replace") if self.log.exists() else ""
    def lines(self, what, n=6): return [x[-200:] for x in self.text().splitlines() if re.search(what, x, re.I)][:n]

    def wait_closed(self):
        end = time.time() + LOOK
        while ours()[1] and time.time() < end: time.sleep(2)


def join_it(w, sid, part, words, what=""):
    """The server runs, the game joins it by itself."""
    with slot(f"visible-{part}"):
        g = None; m.start(w, sid)
        try:
            log = HOME / "servers" / sid / "server" / "logs" / "latest.log"; g = Real(part); end = time.time() + JOIN; n = 0
            while not n and time.time() < end: time.sleep(2); n = log.read_text(encoding="utf-8", errors="replace").count(" joined the game")
            say("the server's log: a player joined the game:", n > 0)
            if what: say("the game's log:", g.lines(what))
            look(words if n else f"the game has NOT joined the server by itself within {JOIN} seconds. What does its window say? Close the game when you've read it."); g.wait_closed()
        finally: close_all(); m.stop(w, sid)


def step0(w):
    cfg = DIR / "prismlauncher.cfg"; s = cfg.read_text(encoding="utf-8")
    for k, v in {"Language": "en_US", "ApplicationTheme": "system", "IconTheme": "pe_colored", "JavaPath": JAVA.as_posix(), "IgnoreJavaWizard": "true", "AutomaticJavaDownload": "false", "AutomaticJavaSwitch": "false", "UserAskedAboutAutomaticJavaDownload": "true"}.items():
        if not re.search(rf"(?m)^{k}=", s): s = s.rstrip("\n") + f"\n{k}={v}\n"
    cfg.write_text(s, encoding="utf-8")
    p = subprocess.Popen([*PRISM, "--dir", str(DIR)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    look(f"""sign in with your Microsoft account in this Prism window; then see that the list shows  {FUN}  as one whole name; right-click it, Edit, Settings: its server's address (127.0.0.1:...) and 4096 MB; the same for  Test 1413 : 6144 MB. Close Prism when done.""")
    p.wait(); f = DIR / "accounts.json"; n = len(json.loads(f.read_text(encoding="utf-8")).get("accounts", [])) if f.exists() else 0
    say("Prism is closed; accounts signed in:", n, "" if n else "- the other steps need one")


def step1(w): join_it(w, next(x["id"] for x in w.get("/api/hub")["servers"] if x["name"] == FUN), "creative", "the game has joined the server by itself: you stand in its world. Close the game when you've seen it.")


def step2(w):
    try:
        g = Real("castle"); say("the list the game has:", sorted(x[0] for x in servers_dat(g.game / "servers.dat")))
        look("the game says that it can't connect (right, that server is off). Go back to the Multiplayer list: it shows  Castle 🏰  and  Pirates 🏴‍☠️ Bay 🌊 , both names whole. Close the game when you've seen it."); g.wait_closed()
    finally: close_all()


def step3(w):
    from visible import invite as here
    fr = Friend("visible", official=True, fresh=False); b = Browser()
    try:
        g = Real("test-1413"); look("nothing to do: leave this game open until it closes by itself (about a minute; it can't connect, that server is off).")
        before = jars(g.game); new = hold(w, "test-1413", "balm", next(n for n in (0, 1) if builds("balm", "26.1.2")[n][2] not in before))
        fr.join(here(w, "test-1413")); fr.open(b); say("ticked:", fr.ticked(b)); r = fr.add(b); b.shot("visible-3-open")
        say("with the real game open:", r["results"]); say("the instance's mods are the same as before:", jars(g.game) == before, "| the game is still open:", bool(ours()[1]))
        close_all()
        fr.back(b); say("the list says:", [x for x in fr.joined(b) if x[0] == "Test 1413"]); fr.update(b, "Test 1413"); say("ticked:", fr.ticked(b)); r = fr.add(b); b.shot("visible-3-closed")
        say("the game closed:", r["results"]); say("the new mod is there, the old one gone:", new in jars(g.game), not set(x for x in before if x.startswith("balm")) & set(jars(g.game)))
    finally: close_all(); b.close(); fr.quit()


def step4(w): join_it(w, "test-1284", "test-1284", "the game has joined the server by itself; hold C: it zooms (Zoomify). Close the game when you've seen it.", "zoomify")


def step5(w):
    try:
        g = Real("test-1412"); say("the game's log:", g.lines("Reloading ResourceManager|shader")); say("options.txt:", [x for x in (g.game / "options.txt").read_text(encoding="utf-8").splitlines() if x.startswith(("resourcePacks:", "incompatibleResourcePacks:"))])
        look("the game can't connect (right, that server is off). Press Back to Server List, then Esc, Options, Resource Packs. On the right, under Selected: DetailedAnimations, and enchant-icons on red. Then Done, Video Settings, Shader Packs: shaders are off. Close the game when you've seen it."); g.wait_closed()
    finally: close_all()


def clean(w):
    f = DIR / "accounts.json"; had = f.exists(); f.unlink(missing_ok=True); say("accounts.json was there:", had, "| it's there now:", f.exists())


def check(w):
    """What the block needs, without opening anything."""
    names = {x["name"]: x["id"] for x in w.get("/api/hub")["servers"]}; inst = sorted(p.name.removeprefix("craft-conductor-") for p in (DIR / "instances").iterdir() if (p / "instance.cfg").exists())
    say("the program:", SHA); say("Prism:", Path(PRISM[0]).exists(), "| Java:", JAVA.exists()); say("instances:", inst)
    say("servers, all on this PC only and stopped:", {n: [re.search(r"(?m)^server-ip=(.*)$", (HOME / "servers" / i / "server" / "server.properties").read_text(encoding="utf-8"))[1], w.get("/api/status", sid=i)["state"]] for n, i in names.items()})
    rp = next(p for p in (DIR / "instances").iterdir() if "test-1412" in p.name) / ".minecraft"; say("Test 1412's packs:", [x for x in (rp / "options.txt").read_text(encoding="utf-8").splitlines() if "ourcePacks:" in x], (rp / "config" / "iris.properties").read_text(encoding="utf-8").count("enableShaders=false"))
    say("the list of the game for step 2:", [x[0] for x in servers_dat(next(p for p in (DIR / "instances").iterdir() if "castle" in p.name) / ".minecraft" / "servers.dat")]); say("signed in there already:", (DIR / "accounts.json").exists())
    kit.down(T)


def everything(w):
    for n, f in enumerate((step0, step1, step2, step3, step4, step5)):
        say(f"--- step {n} of 5")
        try: f(w)
        except Exception as e: say(f"STEP {n} didn't end:", repr(e)[:400])
        f = DIR / "accounts.json"
        if n == 0 and not (f.exists() and json.loads(f.read_text(encoding="utf-8")).get("accounts")): say("nobody is signed in: the other steps need that"); break
    clean(w); kit.down(T)


if __name__ == "__main__":
    what = (sys.argv + [""])[1]; todo = {"0": step0, "1": step1, "2": step2, "3": step3, "4": step4, "5": step5, "clean": clean, "all": everything, "check": check}.get(what)
    if not todo: print(__doc__); sys.exit(2)
    if ours() != ([], []): raise SystemExit("a Prism or a game of the test folder is still open: close it first")
    todo(kit.up(T) if what != "clean" else None); say(f"step {what} is done")
