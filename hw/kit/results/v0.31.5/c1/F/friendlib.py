"""Tester F (copied from E's elib.py): a friend on this same PC, headless Edge driven from Python, results. Real phase: CC_PHASE=real."""
import contextlib, hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, r"E:\craft-conductor\helpers")
import kit0315 as kit  # noqa: E402
sys.stdout.reconfigure(encoding="utf-8")
T, NW = "F", 0x08000000 | 0x4000  # no window, below normal priority (its children too)
REAL = os.environ.get("CC_PHASE") == "real"
BASE = kit.out(T)
OUT = BASE if REAL else BASE / "practice"
(OUT / "shots").mkdir(parents=True, exist_ok=True)
TOOLS, EXE = BASE / "tools", Path(os.environ.get("CC_EXE") or kit.KIT_EXE)
SHA = hashlib.sha256(EXE.read_bytes()).hexdigest()[:8]
HOME, PORT = kit.home(T), kit.port(T)
HELP = kit.ROOT / "helpers"
STUB = next(x for x in (TOOLS / "stub.exe", HELP / "stub/stub.exe") if x.exists())
JDK = Path(r"C:\Program Files\Java\jdk-21.0.10\bin")
m = kit.cc(T)
T0 = time.time()


def say(*a): print(f"[{time.time() - T0:5.0f}s]", *a, flush=True)


# ------------------------------------------------------------------ results
class Test:
    """The checks of one test: each sentence of it seen or not. done() writes its line in results.jsonl."""
    def __init__(self, id):
        self.id, self.bad, self.good, self.not_seen, self.words, self.plain = id, [], [], [], [], []
        say(f"=== {id} ({'real' if REAL else 'practice'}, {SHA})")

    def ok(self, what, cond, seen=""):
        """One check. ``cond`` is a function of what was seen (and is then tried on a wrong value too: a check that
        can't fail counts as a bad one), or a plain yes/no."""
        def holds(v):
            try: return bool(cond(v))
            except Exception: return False
        if callable(cond):
            good = holds(seen)
            if good and holds(wrong(seen)): good = False; what += " (THIS CHECK CAN'T FAIL)"
        else: good = bool(cond); self.plain.append(what)
        (self.good if good else self.bad).append(f"{what}: {short(seen)}")
        say("  ok  " if good else "  BAD ", what, "|", short(seen, 600))
        return good

    def eq(self, what, seen, want): return self.ok(what, lambda v: v == want, seen)
    def unseen(self, what): self.not_seen.append(what); say("  not seen:", what)
    def note(self, what, seen): self.words.append(f"{what}: {short(seen)}"); say("  seen:", self.words[-1])

    def done(self, files=""):
        """The line for results.jsonl: its evidence is what the checks read, nothing else."""
        if not self.good and not self.bad: raise RuntimeError("no check was made: no result")
        status = "fail" if self.bad else "blocked" if self.not_seen else "pass"
        line = {"id": self.id, "status": status, "exe": SHA, "evidence": "; ".join([*("NOT AS IT SHOULD BE: " + x for x in self.bad), *self.good, *self.words]),
                "not_seen": "; ".join(self.not_seen), "files": files or f"t{self.id}.py", "at": time.strftime("%m-%d %H:%M")}
        with open(OUT / "results.jsonl", "a", encoding="utf-8") as f: f.write(json.dumps(line, ensure_ascii=False) + "\n")
        if self.plain: say("  checks not tried on a wrong value:", self.plain)
        say(f"=== {self.id}: {status}; {len(self.good)} ok, {len(self.bad)} bad, not seen: {line['not_seen'] or 'nothing'}")


def short(v, n=700):
    v = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return v if len(v) <= n else v[:n] + "..."


def wrong(v):
    """The same thing with every value in it wrong."""
    if isinstance(v, bool): return not v
    if isinstance(v, (int, float)): return v + 100003
    if isinstance(v, str): return "¿" + v[::-1] + "¿"
    if isinstance(v, dict): return {k: wrong(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)): return type(v)(wrong(x) for x in v) if v else ["¿"]
    return "¿"


# ------------------------------------------------------------------ the browser
class Browser:
    def __init__(self):
        self.p = subprocess.Popen(["node", str(BASE / "browser.js")], env={**os.environ, "PW_OUT": str(OUT)}, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", creationflags=NW)
        self.n = 0; self._read()

    def _read(self):
        line = self.p.stdout.readline()
        if not line: raise RuntimeError("the browser ended")
        r = json.loads(line)
        if not r["ok"]: raise RuntimeError(r["error"])
        return r.get("value")

    def js(self, code, arg=None, page="main"):
        """Playwright code; ``page``: which tab it sees as ``page``."""
        self.n += 1
        self.p.stdin.write(json.dumps({"id": self.n, "code": code, "arg": arg, "page": page}) + "\n"); self.p.stdin.flush()
        try: return self._read()
        except RuntimeError:
            if not self.broken:
                self.broken = True
                with contextlib.suppress(Exception): self.shot("stuck-" + Path(sys.argv[0]).stem, page); say("  the page then:", " | ".join(self.text("body", page).split("\n"))[:900], self.js("return S.errors"))
                self.broken = False
            raise
    broken = False

    def shot(self, name, page="main", full=False): return self.js("return S.shot(arg[0], page, arg[1])", [name, full], page)
    def text(self, sel="body", page="main"): return self.js("return page.locator(arg).first().innerText()", sel, page)

    def close(self):
        with contextlib.suppress(OSError, ValueError): self.p.stdin.write('{"quit":true}\n'); self.p.stdin.flush()
        try: self.p.wait(20)
        except subprocess.TimeoutExpired: self.p.kill()

    def __enter__(self): return self
    def __exit__(self, *a): self.close()

    # the control panel, signed in
    def panel(self, w, where="", page="main"):
        name, _, value = w.cookie.partition("=")
        self.js("await page.context().addCookies([{name: arg[0], value: arg[1], url: arg[2]}])", [name, value, f"http://127.0.0.1:{PORT}"], page)
        self.js("await page.goto(arg); await page.waitForLoadState('load')", f"http://127.0.0.1:{PORT}/{where}", page)
        # (a new home's first question, once)
        self.js("await page.waitForTimeout(1500); const f = page.getByRole('button', {name: 'Use these folders'}); if (await f.count()) { await f.click(); await f.waitFor({state: 'detached'}); }", None, page)


# ------------------------------------------------------------------ the friend
class Friend:
    """A friend's computer on this one: its own Minecraft folder, launchers' folders, Program Files and user folder."""
    def __init__(self, tag, prism=True, official=False, fresh=True):
        self.tag, self.dir = tag, BASE / "friends" / tag
        if fresh and self.dir.exists():
            self.quit(); end = time.time() + 40
            while True:  # (a program of an earlier run may need a moment to end)
                try: shutil.rmtree(self.dir); break
                except OSError:
                    if time.time() > end: raise
                    time.sleep(1)
        d = self.dir
        self.app, self.mc, self.prism = d / "_appdata", d / "_appdata" / ".minecraft", d / "_appdata" / "PrismLauncher"
        self.user, self.log = d / "_user", d / "opened.log"
        for p in (self.app, d / "_local", self.user / "Downloads", d / "home", d / "pf", d / "pf86" / "Minecraft Launcher", d / "cwd"): p.mkdir(parents=True, exist_ok=True)
        for to in (d / "cwd" / "explorer.exe", d / "pf86" / "Minecraft Launcher" / "MinecraftLauncher.exe", d / "browser.exe"):
            if not to.exists(): shutil.copy2(STUB, to)
        if prism and not self.prism.exists():
            (self.prism / "instances").mkdir(parents=True)
            (self.prism / "prismlauncher.cfg").write_text("[General]\nConfigVersion=1.2\nInstanceDir=instances\n", encoding="utf-8")
            exe = d / "_local" / "Programs" / "PrismLauncher"; exe.mkdir(parents=True); shutil.copy2(STUB, exe / "prismlauncher.exe")
        if official and not (self.mc / "launcher_profiles.json").exists():
            self.mc.mkdir(parents=True, exist_ok=True)
            (self.mc / "launcher_profiles.json").write_text('{"profiles": {}, "settings": {}, "version": 3}', encoding="utf-8")
        self.running = self.mc / "craft-conductor" / "join-running.json"

    @property
    def env(self):
        d = self.dir
        e = {k: v for k, v in os.environ.items() if k.upper() not in ("NODEFAULTCURRENTDIRECTORYINEXEPATH", "HTTPS_PROXY", "HTTP_PROXY", "SSL_CERT_FILE")}
        e.update({"CRAFT_CONDUCTOR_HOME": str(d / "home"), "APPDATA": str(self.app), "LOCALAPPDATA": str(d / "_local"), "USERPROFILE": str(self.user),
                  "ProgramFiles": str(d / "pf"), "ProgramFiles(x86)": str(d / "pf86"), "BROWSER": str(d / "browser.exe"), "STUB_LOG": str(self.log)})
        return {**e, **self.more_env}
    more_env: dict = {}

    def join(self, invite=None, wait_s=60):
        """Opens the program as the friend does (with an invite, or without); returns its page's address."""
        note, n = self.dir / "join.pid", len(self.opened("browser.exe"))
        note.unlink(missing_ok=True)
        subprocess.Popen([str(kit.ROOT / r"craft-conductor\.venv\Scripts\pythonw.exe"), str(TOOLS / "launch.py"), str(note), str(self.dir / "cwd"), str(EXE), "join", *([invite] if invite else [])],
                         env=self.env, cwd=self.dir / "cwd", creationflags=NW)
        end = time.time() + wait_s
        while time.time() < end:
            u = self.url()
            if u and len(self.opened("browser.exe")) > n: self.pid = int(note.read_text()); return u
            time.sleep(0.3)
        log = self.dir / "home" / ".craft-conductor" / "craft-conductor.log"
        raise RuntimeError("the friend's page didn't open: " + (log.read_text(errors="replace")[-800:] if log.exists() else "no log"))

    def url(self):
        try: d = json.loads(self.running.read_text())
        except (OSError, ValueError): return ""
        return f"http://127.0.0.1:{d['port']}/{d['token']}/"

    def opened(self, what=""):
        """What the program opened (the stubs' lines), as lists: [time, program, arguments...]."""
        try: lines = [x.split("\t") for x in self.log.read_text(encoding="utf-8").splitlines()]
        except OSError: return []
        return [x for x in lines if not what or x[1] == what]

    def quit(self, wait_s=30):
        """Close the friend's program as I'm done does."""
        import urllib.request
        u = self.url() if hasattr(self, "running") else ""
        f = self.dir / "_appdata" / ".minecraft" / "craft-conductor" / "join-running.json"
        if not u and f.exists(): d = json.loads(f.read_text()); u = f"http://127.0.0.1:{d['port']}/{d['token']}/"
        if u:
            with contextlib.suppress(OSError):
                urllib.request.urlopen(urllib.request.Request(u + "api/quit", data=b"{}", headers={"X-CRAFT-CONDUCTOR": "1", "Content-Type": "application/json"}), timeout=10).read()
        end = time.time() + wait_s
        while self.pid and kit.alive(self.pid):
            if time.time() > end: subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.pid)], capture_output=True, creationflags=NW); say("  the friend's program had to be ended"); break
            time.sleep(0.5)
        self.pid = 0
    pid = 0

    def instance(self, slug): return self.prism / "instances" / f"craft-conductor-{slug}"
    def game(self, slug, launcher="prism"): return self.instance(slug) / ".minecraft" if launcher == "prism" else self.mc / "craft-conductor" / slug
    def slugs(self): return json.loads((self.mc / "craft-conductor" / "servers.json").read_text(encoding="utf-8"))

    # the page
    def open(self, b, url=None, page="main"):
        there = "() => !/Loading the server/.test(document.querySelector('#join').innerText) && document.querySelector('#join .card')"
        b.js("await page.goto(arg)", url or self.url(), page)
        try: b.js(f"await page.waitForFunction({there}, null, {{timeout: 30000}}).catch(() => null); if (!(await page.evaluate({there}))) throw new Error('not there')", None, page)
        except RuntimeError:  # (a script of the page got lost, Windows had no socket room for a moment: joinlost.py. Said, and loaded again by hand as a person would)
            say("  THE FRIEND'S PAGE STAYED AT ITS FIRST LINE for 30 s:", b.text("body", page)[:80]); self.stuck += 1
            b.js(f"await page.reload(); await page.waitForFunction({there})", None, page)
    stuck = 0

    def tick(self, b, *keys, page="main"):
        b.js("for (const x of await page.locator('input[name=launcher]').all()) await x.setChecked(arg.includes(await x.getAttribute('value')))", list(keys), page)

    def ticked(self, b, page="main"): return b.js("return page.$$eval('input[name=launcher]:checked', (x) => x.map((e) => e.value))", None, page)

    def add(self, b, page="main", wait_s=600, press=True):
        """Press Add to my launchers and wait for the end: [[launcher, ready/failed, message]], and the Progress lines. "asked": the question's text."""
        if press: b.js("await page.getByRole('button', {name: 'Add to my launchers'}).click()", None, page)
        end = time.time() + wait_s
        time.sleep(1)
        while time.time() < end:
            r = b.js("""return {asked: await page.locator('.modal-backdrop').count() ? await page.locator('.modal-backdrop').innerText() : '',
                busy: await page.evaluate(() => setupRunning), toasts: await page.locator('#toasts .toast').allInnerTexts(),
                log: await page.locator('#log').count() ? await page.locator('#log').innerText() : '',
                results: await page.$$eval('#results > ul > li', (x) => x.map((e) => [e.querySelector('strong').innerText, e.querySelector('.tag').innerText, e.querySelector('.small.muted').innerText]))}""", None, page)
            if r["asked"] or not r["busy"]: r["ends"] = [[x[0], x[1].lower()] for x in r["results"]]; r["results"] = [[x[0], x[1].lower(), x[2]] for x in r["results"]]; return r
            time.sleep(1)
        raise RuntimeError("the setup didn't end")

    def answer(self, b, button, page="main"):
        b.js("await page.locator('.modal-backdrop').getByRole('button', {name: arg}).click()", button, page)

    def back(self, b, page="main"):
        t0 = time.time(); self._back(b, page)
        if time.time() - t0 > 5: say(f"  SLOW: back to Servers you've joined took {time.time() - t0:.0f} s")

    def _back(self, b, page):
        b.js("await page.getByRole('button', {name: /Servers you've joined/}).click(); await page.getByRole('heading', {name: \"Servers you've joined\"}).waitFor()", None, page)

    def joined(self, b, page="main", wait_s=70):
        """The list "Servers you've joined": [[name, what it says]] once none says checking."""
        end = time.time() + wait_s
        while True:
            r = b.js("return page.$$eval('ul.list li', (x) => x.map((e) => [e.querySelector('strong').innerText, (e.querySelector('[data-code]') || {}).innerText]))", None, page)
            if not any("checking" in (x[1] or "") for x in r) or time.time() > end: return r
            time.sleep(0.5)

    def update(self, b, name, page="main"):
        b.js("await page.locator('ul.list li', {has: page.locator('strong', {hasText: arg})}).first().getByRole('button', {name: 'Update'}).click(); await page.locator('.join-head h1').waitFor()", name, page)

    def extra(self, b, kind, name, page="main"):
        """Pick one under Shaders, Resource packs or More mods, as a person does."""
        b.js("await page.getByRole('button', {name: arg}).click(); await page.locator('.jpanel').waitFor()", kind, page)
        r = b.js("""const p = page.locator('.jpanel'); await p.locator('input[type=search]').fill(arg);
            const row = p.locator('.result', {has: page.locator('.name', {hasText: arg})}).first(); await row.waitFor();
            await page.waitForTimeout(1200); const all = await p.locator('.result .name').allInnerTexts();
            await p.locator('.result', {has: page.locator('.name', {hasText: arg})}).first().locator('input[type=checkbox]').check();
            await page.waitForTimeout(2500); const said = await p.locator('.browse-footer span').innerText();
            await p.getByRole('button', {name: /^Add selected/}).click(); await page.waitForFunction(() => !document.querySelector('.jpanel .browse-footer button').innerText || /Tick the/.test(document.querySelector('.jpanel .browse-footer span').innerText));
            const toasts = await page.locator('#toasts .toast').allInnerTexts(); await p.getByRole('button', {name: 'Done'}).click(); return {said, toasts, all};""", name, page)
        return r

    def extras(self, b, page="main"): return b.js("return page.$$eval('#extras-list li:not(.dep)', (x) => x.map((e) => e.innerText.replace(/\\s+/g, ' ')))", None, page)


def files(folder: Path) -> dict:
    """Every file with its size and SHA-1 (to see that nothing changed)."""
    return {p.relative_to(folder).as_posix(): hashlib.sha1(p.read_bytes()).hexdigest()[:12] for p in sorted(folder.rglob("*")) if p.is_file()} if folder.exists() else {}


def jars(game): return sorted(p.name for p in (Path(game) / "mods").glob("*.jar"))


class Game:
    """An "open game": a real Java that holds every mod of the game's folder open (tools/Game.java), without a window."""
    def __init__(self, game_dir):
        self.flag = BASE / "tools" / f"game-{os.getpid()}-{time.time_ns()}.open"
        self.p = subprocess.Popen([str(JDK / "javaw.exe"), "-cp", str(TOOLS), "Game", str(game_dir), str(self.flag)], cwd=TOOLS, creationflags=NW, stdin=subprocess.DEVNULL)
        for _ in range(100):
            if self.flag.exists() and self.flag.read_text(): break
            time.sleep(0.1)
        self.n = int(self.flag.read_text()); say(f"  the game is open (java pid {self.p.pid}, {self.n} mods held)")

    def close(self):
        self.flag.unlink(missing_ok=True); self.p.wait(20); say("  the game is closed")


# ------------------------------------------------------------------ the server's side
def invite(w, sid, code=False):
    """The server's local invite link (page link), as its Friends page shows it."""
    c = w.get("/api/client", sid=sid)
    if not c.get("enabled") or not c.get("links", {}).get("local"): c = w.post("/api/client", {"enabled": True}, sid=sid)
    link = c["links"]["local"]
    return link.split("#")[1].split("/")[0] if code else link


def quiet(cpu=80, wait=300): subprocess.run([sys.executable, str(HELP / "quiet.py"), str(cpu), str(wait), "4"], creationflags=NW)


HELD = []


@contextlib.contextmanager
def slot(name, wait=3000):
    """One of the two Minecraft slots of all testers, for as long as a server of mine may run."""
    p = subprocess.Popen([sys.executable, str(HELP / "mcslot.py"), "take", f"F-{name}", str(wait)], creationflags=NW, stdout=subprocess.PIPE, text=True)
    try: said = p.communicate()[0].strip()
    except BaseException: p.kill(); raise
    say("slot:", said)
    if p.returncode: raise SystemExit("no slot")
    HELD.append(name)
    try: yield
    finally:
        with contextlib.suppress(Exception):  # (never a server of mine left running without a slot, whatever went wrong)
            w = kit.session(T)
            for x in w.get("/api/hub")["servers"]:
                if x["job"]: m.idle(w, x["id"], 600)
                if w.get("/api/status", sid=x["id"])["state"] not in ("stopped", "crashed", "failed"): say("  stopping", x["id"]); m.stop(w, x["id"])
        HELD.remove(name)
        subprocess.run([sys.executable, str(HELP / "mcslot.py"), "free", f"F-{name}"], creationflags=NW, capture_output=True)


def server(w, name, **more):
    """The id of the server with this name (made now when it isn't there)."""
    for s in w.get("/api/hub")["servers"]:
        if (s.get("name") or s.get("motd")) == name: return s["id"]
    used = {int(re.search(r"(?m)^server-port=(\d+)", p.read_text(encoding="utf-8")).group(1)) for p in (HOME / "servers").glob("*/server/server.properties")}
    nth = next(n for n in range(20) if kit.T[T][3] + n not in used)
    with contextlib.nullcontext() if HELD else slot("new"):  # (its setup starts Minecraft once)
        return kit.new(w, T, name, nth=nth, **more)


def drop(w, sid):
    return w.post("/api/hub/delete", {"id": sid, "delete_files": True})


def modrinth(path, **q):
    """Modrinth itself, to know which versions there are."""
    import urllib.parse, urllib.request
    q = {k: v if isinstance(v, str) else json.dumps(v) for k, v in q.items()}
    u = "https://api.modrinth.com/v2" + path + ("?" + urllib.parse.urlencode(q) if q else "")
    for n in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "mod-test-script/1.0"}), timeout=30) as r: return json.load(r)
        except OSError:
            if n == 3: raise
            time.sleep(5)


def builds(slug, minecraft, loader="fabric"):
    """[(version id, number, file name)], newest first."""
    v = modrinth(f"/project/{slug}/version", loaders=[loader], game_versions=[minecraft])
    return [(x["id"], x["version_number"], next((f for f in x["files"] if f["primary"]), x["files"][0])["filename"]) for x in v if x["version_type"] == "release"]


def no_trial_start(sid):
    """The server's own setting [updates] verify_boot = false: its updates start no Minecraft to try the new mods. For the servers
    where only the friend's side is tested (the PC's owner is using it, and the slots are for all testers)."""
    f = HOME / "servers" / sid / "craft-conductor.toml"; s = f.read_text(encoding="utf-8")
    if re.search(r"(?m)^verify_boot *= *true", s): f.write_text(re.sub(r"(?m)^verify_boot *= *true", "verify_boot = false", s, count=1), encoding="utf-8"); time.sleep(3)
    if not re.search(r"(?m)^verify_boot *= *false", f.read_text(encoding="utf-8")): raise RuntimeError("no verify_boot in " + str(f))


def trial_start(sid): return not re.search(r"(?m)^verify_boot *= *false", (HOME / "servers" / sid / "craft-conductor.toml").read_text(encoding="utf-8"))


def update_server(w, sid, target=None):
    """What Update on the server's Updates page does; returns the job's message. It starts Minecraft for a moment to try the
    new mods, so it holds a slot (unless the caller has one: HELD)."""
    with contextlib.nullcontext() if HELD or not trial_start(sid) else slot(sid):
        w.post("/api/updates/apply", {"target": target} if target else {}, sid=sid)
        s = m.idle(w, sid, 900); j = s.get("last_job") or {}
    say(f"  server {sid} updated: {j.get('ok')} {j.get('message')}")
    if not j.get("ok"): raise RuntimeError(j.get("message"))
    return j.get("message")


def hold(w, sid, slug, nth, minecraft="26.1.2", loader="fabric", update=True):
    """The server's build of a mod: the nth newest (0: the newest). Returns its file name."""
    vid, number, name = builds(slug, minecraft, loader)[nth]
    key = next(x["key"] for x in w.get("/api/mods", sid=sid)["installed"] if re.sub(r"[^a-z0-9]+", "-", x["name"].lower()).strip("-") == slug)
    w.post("/api/mods/pin", {"key": key, "version": vid}, sid=sid); say(f"  {slug} at {number}")
    if update: update_server(w, sid)
    return name


def rename(w, sid, name):
    """A STOPPED server's name (motd in its server.properties, with \\u escapes as Java writes them)."""
    f = HOME / "servers" / sid / "server" / "server.properties"; s = f.read_text(encoding="utf-8")
    esc = "".join(c if ord(c) < 127 and c != "\\" else "".join(f"\\u{int.from_bytes(c.encode('utf-16-be')[i:i + 2], 'big'):04X}" for i in range(0, len(c.encode("utf-16-be")), 2)) for c in name)
    f.write_text(re.sub(r"(?m)^motd=.*$", lambda _: "motd=" + esc, s), encoding="utf-8")
    end = time.time() + 40
    while time.time() < end:
        if next(x["name"] for x in w.get("/api/hub")["servers"] if x["id"] == sid) == name: break
        time.sleep(1)
    else: raise RuntimeError("the panel doesn't take the new name")
    # (the friends' download is kept for 5 minutes and a new name alone doesn't renew it, clientpack.CACHE_SECONDS: a change of the
    # suggested memory does)
    f = HOME / "servers" / sid / "craft-conductor.toml"; s = f.read_text(encoding="utf-8"); a, _, c = s.partition("[client]")
    now = w.get("/api/client", sid=sid)["memory_gb"]; to = now + 1 if 3 < now < 12 else 4
    c = re.sub(r"(?m)^memory_gb *=.*$", f"memory_gb = {to}", c, count=1) if re.search(r"(?m)^memory_gb *=", c.split("\n[")[0]) else f"\nmemory_gb = {to}" + c
    f.write_text(a + "[client]" + c, encoding="utf-8")
    while w.get("/api/client", sid=sid)["memory_gb"] != to and time.time() < end + 30: time.sleep(1)

def renamed(fr, b, name, wait_s=90):
    """Load the friend's page until it has the server's new name (the download's details are kept for a moment)."""
    t0 = time.time()
    while time.time() - t0 < wait_s:
        fr.open(b); h = b.text(".join-head h1")
        if h == name: break
        time.sleep(3)
    return h, round(time.time() - t0)


def ini(file):
    """A Prism settings file, read with Qt's own reader as Prism does (PySide6 of another project here: only used, not changed)."""
    r = subprocess.run([r"E:\chart-conductor\app\.venv\Scripts\python.exe", str(TOOLS / "ini.py"), str(file)], capture_output=True, text=True, encoding="utf-8", creationflags=NW)
    return json.loads(r.stdout)


def servers_dat(file, *add):
    """The multiplayer list, read (and added to) with Java's own readUTF/writeUTF, as Minecraft does: [[name, address]]. Without that Java here: read by _nbt."""
    if not (JDK / "java.exe").exists() or not (TOOLS / "Dat.class").exists():
        if add: raise RuntimeError("adding needs Java")
        return [[x.get("name", ""), x.get("ip", "")] for x in _nbt(Path(file).read_bytes()).get("servers", [])]
    r = subprocess.run([str(JDK / "java.exe"), "-cp", str(TOOLS), "Dat", str(file), *(["add", *(json.dumps(x)[1:-1] for x in add)] if add else [])], capture_output=True, text=True, creationflags=NW)
    if r.returncode: raise RuntimeError(r.stderr[-600:])
    return json.loads(r.stdout)


def _nbt(data):
    """Minecraft's own file format (uncompressed NBT), as plain Python values; a file with anything left over or cut off is an error."""
    import struct
    at = 0
    def take(f):
        nonlocal at
        n = struct.calcsize(">" + f); v = struct.unpack(">" + f, data[at:at + n])[0]; at += n; return v
    def text():
        nonlocal at
        n = take("H"); raw = data[at:at + n]; at += n
        if len(raw) != n: raise ValueError("cut off")
        return raw.replace(b"\xc0\x80", b"\0").decode("utf-8", "surrogatepass").encode("utf-16", "surrogatepass").decode("utf-16")
    def value(kind):
        nonlocal at
        if kind in (1, 2, 3, 4, 5, 6): return take(" bhiqfd"[kind])
        if kind in (7, 11, 12): return [take({7: "b", 11: "i", 12: "q"}[kind]) for _ in range(take("i"))]
        if kind == 8: return text()
        if kind == 9: k = take("b"); return [value(k) for _ in range(take("i"))]
        if kind == 10:
            d = {}
            while k := take("b"): n = text(); d[n] = value(k)
            return d
        raise ValueError(f"unknown kind {kind}")
    if take("b") != 10: raise ValueError("not a list of servers")
    text(); d = value(10)
    if at != len(data): raise ValueError("something is left over")
    return d
