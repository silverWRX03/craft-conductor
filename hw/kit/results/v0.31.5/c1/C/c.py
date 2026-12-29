"""Tester C's helpers: the shared kit, the control panel's pages (headless Edge), the command line, and a look into the world files."""
import contextlib, gzip, io, json, math, os, re, shutil, struct, subprocess, sys, time, zlib
from pathlib import Path
sys.path.insert(0, r"E:\craft-conductor\helpers")
import kit0315 as kit
NW = 0x08000000 | 0x4000  # (no window, and below normal priority: the owner works here)
OUT = kit.out("C"); HOME = kit.home("C"); PORT = kit.port("C")
cc = kit.cc("C"); PRACTICE = os.environ.get("REAL") != "1"
PY = sys.executable; HOSTED = os.environ.get("GITHUB_ACTIONS") == "true"  # (one of GitHub's computers: slots are free there)
for _d in ("files", "shots", "practice"): (OUT / _d).mkdir(parents=True, exist_ok=True)
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

_known = set()
def _account():
    for h in (HOME, HOME.with_name(HOME.name + "-first"), HOME.with_name(HOME.name + "-second")):
        try: a = json.loads((h / ".craft-conductor" / "cloud" / "cloud.json").read_text(encoding="utf-8")).get("account")
        except (OSError, ValueError, AttributeError): continue
        if a: _known.add(str(a))
    return sorted(_known, key=len, reverse=True)
def private(t):
    """Never an account's name or address in a log, a result or a picture's text (the cloud's tests)."""
    for a in _account(): t = t.replace(a, "[account]")
    return _re.sub(r"[\w.+-]+@(?=[\w-]+\.\w)[\w.-]+", "[account]", t)
def say(*a): print(time.strftime("%H:%M:%S"), private(" ".join(map(str, a))))
def _hook(t, e, tb):
    import traceback
    sys.stderr.write(private("".join(traceback.format_exception(t, e, tb))))
sys.excepthook = _hook
def exe(): return os.environ.get("CC_EXE") or str(kit.KIT_EXE)
def exe8():
    import hashlib
    h = hashlib.sha256()
    with open(exe(), "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()[:8]

def result(id, status, evidence, not_seen="", files="", **more):
    p = OUT / ("practice/results.jsonl" if PRACTICE else "results.jsonl"); p.parent.mkdir(exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(private(json.dumps(dict(id=id, status=status, exe=exe8(), evidence=evidence, not_seen=not_seen, files=files or f"t{id}.py", at=time.strftime("%m-%d %H:%M"), **more), ensure_ascii=False)) + "\n")
    say("RESULT", id, status, "|", evidence)

class _AnyCase:
    """re, without regard to capitals (the page draws many first letters as capitals)."""
    def __getattr__(self, n): return getattr(_re, n)
    def search(self, p, s, flags=0): return _re.search(p, s, flags | _re.I)
    def match(self, p, s, flags=0): return _re.match(p, s, flags | _re.I)
    def findall(self, p, s, flags=0): return _re.findall(p, s, flags | _re.I)
_re, re = re, _AnyCase()
class Page(str):
    """A text from the page: "in" without regard to capitals."""
    def __contains__(self, x): return x.casefold() in self.casefold()
    def __add__(self, x): return Page(str(self) + x)
    def __radd__(self, x): return Page(x + str(self))
def paged(v): return Page(v) if isinstance(v, str) else [paged(x) for x in v] if isinstance(v, list) else {k: paged(x) for k, x in v.items()} if isinstance(v, dict) else v

READ, MEMO = [], {}  # (what the readers below gave since the last check; and each reader's last answer to the same question)
def reader(f):
    def g(*a, **k):
        r = f(*a, **k); MEMO[f.__name__, repr((a, k))] = r; READ.append((f.__name__, a, r)); del READ[:-12]; return r
    g.__name__, g.real, g.__doc__ = f.__name__, f, f.__doc__; return g
def short(v, n=320):
    """A value that was read, short, as it is."""
    if isinstance(v, dict) and "message" in v: v = v["message"] or v.get("toasts")
    elif isinstance(v, (tuple, list)) and v and any(isinstance(x, dict) and "message" in x for x in v): return " ; ".join(short(x, n) for x in v)[:2 * n]
    t = " ".join((v if isinstance(v, str) else "/".join(v.parts[-4:]) if isinstance(v, Path) else repr(v)).split()); return t if len(t) <= n else t[:n] + "…"
def wrong(v):
    if isinstance(v, bool): return not v
    if isinstance(v, (int, float)): return v + 9999
    if isinstance(v, str): return type(v)("wrong")
    if isinstance(v, bytes): return b"wrong"
    if isinstance(v, dict): return {k: wrong(x) for k, x in v.items()} or {"wrong": "wrong"}
    if isinstance(v, (list, tuple, set, frozenset)): return type(v)() if v else type(v)(["wrong"])
    if isinstance(v, Path): return Path("Z:/wrong")
    return "wrong" if v is None else None

class Check:
    """Every sentence of the test, seen or not: ok(what, yes, what was read). done() writes the line: its evidence is only what was read.
    In practice each check is asked again with one wrong value at a time, to see that it can fail."""
    def __init__(self, id, files=""): self.id, self.files, self.all, self.weak = id, files, [], []; READ.clear()
    bad = property(lambda self: [x for x in self.all if not x["ok"]])
    def ok(self, what, yes, detail=None):
        read = short(detail) if detail not in (None, "", [], (), {}) else "; ".join(f"{n}({', '.join(short(x, 60) for x in a)}) = {short(r, 160)}" for n, a, r in READ[-4:]) + ("" if detail is None else f" ; {detail!r}")
        self.all.append({"check": " ".join(what.split())[:300], "ok": bool(yes), "read": read}); READ.clear()
        say("  OK  " if yes else "  FAIL", what, "|", read if yes else str(detail)[:2500])
        if yes and PRACTICE:
            how = self.prove(sys._getframe(1)); READ.clear()
            if how: say("       (fails with a wrong " + ", ".join(how) + ")")
            else: self.weak.append(what[:120]); say("       CAN'T FAIL:", what[:120])
        return bool(yes)
    def prove(self, fr):
        import ast, linecache
        at = list(fr.f_code.co_positions())[fr.f_lasti // 2]; src = "".join(linecache.getlines(fr.f_code.co_filename))
        node = next((n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and (n.lineno, n.end_lineno, n.col_offset, n.end_col_offset) == at), None)
        if node is None: return []
        code = compile(ast.Expression(node.args[1]), "check", "eval"); ns = {**fr.f_globals, **fr.f_locals}; out = []
        names = {n.id for n in ast.walk(node.args[1]) if isinstance(n, ast.Name) and n.id in ns}
        def again(f, bad=None):
            def g(*a, **k):
                v = MEMO[f.__name__, repr((a, k))]; return bad(v) if bad else v  # (never read again here: with a wrong name that would wait a minute for nothing)
            return g
        def none(v): return type(v)() if isinstance(v, (str, bytes, list, tuple, dict, set)) else wrong(v)
        words = " ".join(n.value.replace("|", " ").replace("\\b", " ").replace("\\", "") for n in ast.walk(node.args[1]) if isinstance(n, ast.Constant) and isinstance(n.value, str))
        def inside(v): return type(v)(wrong(x) for x in v) if isinstance(v, (list, tuple)) else {k: inside(x) for k, x in v.items()} if isinstance(v, dict) and v else none(v)
        def spoken(v):  # (for a check that something is NOT said: a value that does say it)
            if isinstance(v, str): return type(v)(v + " " + words)
            if isinstance(v, (list, tuple)): return type(v)([*v, words])
            return none(v)
        def nothing(v): return 0 if isinstance(v, (int, float)) and not isinstance(v, bool) else none(v)  # (for a check of "this much or more")
        calm = {n: again(ns[n]) for n in names if callable(ns[n]) and hasattr(ns[n], "real")}
        for n in sorted(names):
            for bad in (wrong, none, spoken, inside, nothing):
                v = ns[n]
                if callable(v) and hasattr(v, "real"): v = again(v, bad)
                elif callable(v) and getattr(v, "__module__", None) in ("__main__", "c") and not isinstance(v, type): v = lambda *a, _f=v, _b=bad, **k: _b(_f(*a, **k))
                elif callable(v) or type(v).__name__ in ("module", "_AnyCase"): break
                else: v = bad(v)
                try:
                    if not eval(code, {**ns, **calm, n: v}): out.append(n); break
                except Exception: pass
        return out
    def done(self, how="", not_seen=""):
        if not self.all: raise SystemExit("no checks: no result")
        n, bad = len(self.all), self.bad
        ev = f"{n - len(bad)} of {n} checks right. " + ("NOT AS THE TEST SAYS: " + " || ".join(f"[{x['check']}] read: {x['read']}" for x in bad) if bad else "Read: " + " || ".join(x["read"] for x in self.all))
        if BROUGHT: how += f" (Not set up anew for this test, but brought in from an export of one like it that was set up today: {', '.join(BROUGHT)}.)"
        if how: ev += " | How it was done: " + how
        result(self.id, "fail" if bad else "pass" if not not_seen else "blocked", ev[:6000], not_seen, self.files, how=how, checks=self.all, **({"cant_fail": self.weak} if self.weak else {}))

# ---------------------------------------------------------------- panel
_w = None
def w():
    global _w
    if _w is None: _w = kit.session("C")
    return _w
def up():
    global _w; _w = None; _w = kit.up("C", 180); return _w
def down():
    global _w; _w = None
    if kit.alive(kit.pid("C")): kit.down("C")  # (closed already: nothing to quit)
def kill():
    global _w; kit.kill("C"); _w = None
def status(sid): return w().get("/api/status", sid=sid)
def job(sid): return status(sid).get("last_job") or {}
PLACE = {"servers": HOME / "servers"}  # (a test that moves the servers sets it)
def root(sid): return PLACE["servers"] / sid
def sdir(sid): return root(sid) / "server"
def backups(sid): return w().get("/api/backups", sid=sid)["backups"]
def bdir(sid): return root(sid) / "backups"

def quiet(): subprocess.run([PY, r"E:\craft-conductor\helpers\quiet.py", "75", "300", "5"], creationflags=NW)
HELD = []
class slot:
    """with slot('1219'): a Minecraft slot held (n of them)."""
    def __init__(self, name, n=1): self.names = [f"C-{name}" + ("" if i == 0 else f"-{i+1}") for i in range(n)]
    def _run(self, *a): return subprocess.run([PY, r"E:\craft-conductor\helpers\mcslot.py", *a], capture_output=True, text=True, creationflags=NW)
    def __enter__(self):
        if self.names[0].endswith("-make"): self.names = []; return self  # (new() takes one itself, only when it sets up a server)
        end = time.time() + 5400
        while True:  # (all of them or none, so two testers never wait for each other's second one)
            got = []
            for nm in self.names:
                if self._run("take", nm, "0" if got else "5400").returncode == 0: got.append(nm)
                else: break
            if len(got) == len(self.names): break
            for nm in got: self._run("free", nm)
            if time.time() > end: raise SystemExit("no Minecraft slot in 90 minutes")
            time.sleep(20)
        HELD.append(self); say("slot", self.names); quiet(); return self
    def second(self, wait_s=1200):
        """One more slot while this one is in use (a copy of the server that runs beside it)."""
        nm = self.names[0] + "-b"
        if self._run("take", nm, str(wait_s)).returncode: raise SystemExit("no second Minecraft slot")
        self.names.append(nm); say("second slot"); quiet()
    def drop(self):
        nm = self.names.pop(); self._run("free", nm); say("second slot freed")
    def __exit__(self, *e):
        try:
            if e[0]: stop_all()
        finally:
            for nm in self.names: self._run("free", nm)
            if self in HELD: HELD.remove(self)
        if self.names: say("slot freed", self.names)

def stop_all():
    """After a script that broke: none of my servers goes on without a slot."""
    if not kit.alive(kit.pid("C")): return say("the panel is closed: look for a Java left behind")
    for again in range(3):  # (a server that crashed is started again by the program a moment later)
        for x in w().get("/api/hub")["servers"]:
            if x.get("state") != "stopped": say("stopping", x["id"], x.get("state")); stop(x["id"])
        time.sleep(8)
def free_nth():
    """A port of my own (25740-25757; 25758 and 25759 are for the tests that set one by hand) that no server of mine has."""
    used = {int(x.get("port") or 0) for x in w().get("/api/hub")["servers"]}; return next(i for i in range(18) if kit.T["C"][3] + i not in used)
TEMPLATES = OUT / "files" / "templates"; BROUGHT = []
def new(name, loader="vanilla", minecraft="latest", nth=None, really=False, small=False, **more):
    """A server of that kind. Setting one up starts Minecraft, for which a slot is needed: the first of a kind is set up (and exported),
    the next ones are brought in from that export, under their own name and port. NEW=1 (always so on the real build): each one set up anew."""
    nth = free_nth(); say("new", name, loader, minecraft, more)
    key = "-".join([loader, minecraft, *sorted(more.get("mods") or []), more.get("modpack_version") or ""]).strip("-"); z = TEMPLATES / f"{key}.zip"
    if not (really or HOSTED or not PRACTICE or os.environ.get("NEW") == "1") and z.exists() and set(more) <= {"mods", "modpack_version", "modpack_name"}:
        return bring_in(z, name, nth, small)
    held = [s_ for s_ in HELD if s_.names]  # (a script that has a slot uses that one)
    with contextlib.nullcontext() if held else slot(name.lower().replace("test ", "").replace(" ", "-")[:12].encode("ascii", "ignore").decode() + "-make_"):
        sid = kit.new(w(), "C", name, loader, minecraft, nth, **more)
        j = job(sid)
    if not j.get("ok", True): say("SETUP:", j)
    elif PRACTICE and not HOSTED and not z.exists() and set(more) <= {"mods", "modpack_version", "modpack_name"}:
        ui("await u.go(a.sid,'settings'); return await u.exportServer()", sid=sid); TEMPLATES.mkdir(parents=True, exist_ok=True); shutil.move(str(exports()[-1]), str(z)); say("kept as", z.name)
    if small: tiny(sid)
    return sid
def bring_in(z, name, nth, small=False):
    import zipfile
    out = HOME / "exports" / f"bring-in-{os.getpid()}.craft-conductor.zip"; out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(z) as f, zipfile.ZipFile(out, "w", zipfile.ZIP_STORED, allowZip64=True) as g:
        for i in f.infolist():
            d = f.read(i)
            if i.filename.endswith("server/server.properties"):
                t = d.decode("latin-1"); t = re.sub(r"(?m)^motd=.*$", lambda m: "motd=" + name.encode("ascii", "backslashreplace").decode().replace("\\x", "\\u00"), t); d = re.sub(r"(?m)^server-port=.*$", f"server-port={kit.T['C'][3] + nth}", t).encode("latin-1")
            elif small and i.filename == "craft-conductor.toml": d = small_toml(d.decode("utf-8")).encode("utf-8")
            elif "/" not in i.filename.strip("/") and i.filename.endswith(".json"):
                try: m = json.loads(d)
                except ValueError: m = None
                if isinstance(m, dict) and "format" in m and "folder" in m: m["name"] = m["folder"] = name; m.pop("friends_id", None); d = json.dumps(m, ensure_ascii=False).encode("utf-8")
            g.writestr(i, d, zipfile.ZIP_STORED)
    try: r = w().post("/api/hub/import", {"export": out.name}); sid = r["id"]; idle(sid, 900)
    finally: out.unlink(missing_ok=True)
    BROUGHT.append(sid); say("brought in from", z.name, "as", sid, prop(sid, "motd"), prop(sid, "server-port")); return sid
def local(sid):
    """Minecraft on this PC only, offline names (for bots), a small view distance (quick)."""
    kit.for_bots("C", sid)
    p = sdir(sid) / "server.properties"; s = p.read_text(encoding="utf-8")
    for k, v in (("view-distance", "4"), ("simulation-distance", "4"), ("pause-when-empty-seconds", "0")):
        s = re.sub(rf"(?m)^{k}=.*$", f"{k}={v}", s) if re.search(rf"(?m)^{k}=", s) else s + f"{k}={v}\n"
    p.write_text(s, encoding="utf-8")

def start(sid, t=900, want="running"):
    w().post("/api/server/start", sid=sid); time.sleep(3)
    end = time.time() + t; seen = 0
    while time.time() < end:
        x = status(sid)
        if x["state"] == "running" and not x.get("job"): return x
        if x["state"] == "stopped" and not x.get("job"):
            seen += 1
            if seen > 4: raise RuntimeError(f"{sid} didn't start: {x.get('last_job')} {x.get('problem') or x.get('last_error') or ''}")
        else: seen = 0
        time.sleep(3)
    raise TimeoutError(f"{sid} not running in {t} s: {x['state']} {x.get('job')}")
def stop(sid):
    end = time.time() + 300
    while True:
        try: return cc.stop(w(), sid)
        except cc.ApiErr as e:  # (an update check of its own runs right after a start)
            if "busy" not in str(e) or time.time() > end: raise
            time.sleep(2)
def cmd(sid, c, wait_s=2): return cc.cmd(w(), sid, c, wait_s=wait_s)
def idle(sid, t=900): return cc.idle(w(), sid, t)
def ask(sid, c, want, t=20):
    """A console command sent until a line that matches ``want`` comes back; that line or ''."""
    end = time.time() + t
    while time.time() < end:
        for l in cmd(sid, c, 1.5):
            if re.search(want, l): return l
    return ""
def block_is(sid, x, y, z, block, dim="overworld"):
    """Asked of the running Minecraft itself."""
    cmd(sid, f"execute in minecraft:{dim} run forceload add {x} {z}", 1)
    l = ask(sid, f"execute in minecraft:{dim} if block {x} {y} {z} {block}", r"Test (passed|failed)")
    return "passed" in l
def place(sid, x, y, z, block, dim="overworld"):
    cmd(sid, f"execute in minecraft:{dim} run forceload add {x} {z}", 1.5)
    l = ask(sid, f"execute in minecraft:{dim} run setblock {x} {y} {z} {block}", r"Changed the block|Could not set|not loaded", 40)
    if not block_is(sid, x, y, z, block.split("{")[0], dim): raise RuntimeError(f"not placed: {block} {l}")
def save(sid): return ask(sid, "save-all flush", r"Saved the game", 60)

def cli(sid, *args, cwd=None, timeout=1800, env=None, inp=None):
    """The command line, as a person types it in the server's folder. (exit code, words)"""
    t0 = time.time()
    r = subprocess.run([exe(), *args], cwd=str(cwd or root(sid)), env={**kit.env("C"), **(env or {})}, capture_output=True, text=True, timeout=timeout,
                       input=inp, stdin=None if inp is not None else subprocess.DEVNULL, encoding="utf-8", errors="replace", creationflags=NW)
    text = (r.stdout + r.stderr).strip()
    say(f"$ craft-conductor {' '.join(args)}  (exit {r.returncode}, {time.time()-t0:.0f} s)\n    " + text.replace("\n", "\n    ")); return r.returncode, text

def ps(script, timeout=60):
    return subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script], capture_output=True, text=True, timeout=timeout, creationflags=NW).stdout.strip()
class held:
    """A file held open as PowerShell's [IO.File]::Open does (share: 'None' or 'Read')."""
    def __init__(self, path, share="None"): self.path, self.share = path, share
    def __enter__(self):
        self.p = subprocess.Popen(["powershell", "-NoProfile", "-Command", f"$f = [IO.File]::Open('{self.path}', 'Open', 'Read', '{self.share}'); 'held'; [Console]::In.ReadLine(); $f.Close()"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, creationflags=NW)
        assert self.p.stdout.readline().strip() == "held"; return self
    def __exit__(self, *e):
        self.p.stdin.write("\n"); self.p.stdin.close(); self.p.wait(20)
def javas(sid):
    """The process ids of this server's own Java (its folder is in its command line or its working folder)."""
    out = ps(f"Get-CimInstance Win32_Process -Filter \"Name like 'java%'\" | Where-Object {{ $_.ParentProcessId -in @({','.join(map(str, kit.procs('C') or [0]))}) }} | ForEach-Object {{ \"$($_.ProcessId)|$($_.CommandLine)\" }}")
    return [int(l.split("|")[0]) for l in out.splitlines() if l and (sid in l or True)]

# ---------------------------------------------------------------- the page
PAGE = {}
def end_page():
    """End the page that's waiting for an answer of a program that's gone (its own node process, with its browser)."""
    if (p := PAGE.get("p")) and p.poll() is None: subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=NW)
def ui(body, lang=None, timeout=600, **args):
    """Run ``body`` (JavaScript: page, u = helpers of ui.js, a = args) on the panel; what it returns."""
    script = OUT / f"_ui_{os.getpid()}.js"
    script.write_text("module.exports = async (page, u, a) => {\n" + body + "\n};\n", encoding="utf-8")
    env = {**os.environ, "C_ARGS": json.dumps(args), "C_BASE": f"http://127.0.0.1:{PORT}", "C_OUT": str(OUT), "C_PW": str(HOME / "test-panel-password.txt"), "C_LANG": lang or ""}
    p = PAGE["p"] = subprocess.Popen(["node", str(OUT / "ui.js"), str(script)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", creationflags=NW)
    try: out_, err_ = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired: end_page(); p.communicate(); raise
    r = subprocess.CompletedProcess(p.args, p.returncode, out_, err_)
    script.unlink(missing_ok=True)
    got = None
    for l in r.stdout.splitlines():
        if l.startswith("RESULT "): got = paged(json.loads(l[7:]))
        elif l.strip(): say("   page:", l[:1500])
    if r.returncode: raise RuntimeError("page: " + (r.stdout + r.stderr)[-2500:])
    return got
def backup_now(sid, label=""): return ui("await u.go(a.sid,'backups'); return await u.backup(a.label)", sid=sid, label=label)
def question(sid, name, do="cancel", lang=None, whole=True):
    """Restore… → Roll back the whole server on that backup: {question, answer, message (the job's, as the page showed it), bell}"""
    return ui("await u.go(a.sid,'backups'); return await u.restore(a.name, a.do)", lang=lang, timeout=1900, sid=sid, name=name, do=do)
def rollback(sid, name): return question(sid, name, "yes")

# ---------------------------------------------------------------- the world files (read on their own, not with the app's code)
class _R:
    def __init__(s, b): s.b, s.i = b, 0
    def u(s, f):
        n = struct.calcsize(f); v = struct.unpack_from(f, s.b, s.i)[0]; s.i += n; return v
    def s(s_): n = s_.u(">H"); v = s_.b[s_.i:s_.i+n].decode("utf-8", "replace"); s_.i += n; return v
    def p(s, k):
        if k in (1, 2, 3, 4, 5, 6): return s.u({1: ">b", 2: ">h", 3: ">i", 4: ">q", 5: ">f", 6: ">d"}[k])
        if k in (7, 11, 12):
            n = s.u(">i"); f = {7: "b", 11: "i", 12: "q"}[k]; v = struct.unpack_from(f">{n}{f}", s.b, s.i); s.i += n * struct.calcsize(f); return v
        if k == 8: return s.s()
        if k == 9:
            t, n = s.u(">b"), s.u(">i"); return [s.p(t) for _ in range(n)]
        d = {}
        while (t := s.u(">b")): nm = s.s(); d[nm] = s.p(t)
        return d
def nbt(b):
    if b[:2] == b"\x1f\x8b": b = gzip.decompress(b)
    r = _R(b); r.u(">b"); r.s(); return r.p(10)
def level(sid_or_dir, name="world"):
    d = Path(sid_or_dir) if os.path.isabs(str(sid_or_dir)) else sdir(sid_or_dir)
    return nbt((d / name / "level.dat").read_bytes())["Data"]
def region_dir(world, dim="overworld"):
    world = Path(world); old = {"overworld": world / "region", "the_nether": world / "DIM-1" / "region", "the_end": world / "DIM1" / "region"}[dim]
    new = world / "dimensions" / "minecraft" / dim / "region"
    return new if new.is_dir() else old
def chunk(world, x, z, dim="overworld"):
    cx, cz = x >> 4, z >> 4; f = region_dir(world, dim) / f"r.{cx >> 5}.{cz >> 5}.mca"
    if not f.exists(): return None
    b = f.read_bytes(); i = ((cx & 31) + (cz & 31) * 32) * 4; loc = int.from_bytes(b[i:i+3], "big")
    if not loc: return None
    o = loc * 4096; n = int.from_bytes(b[o:o+4], "big"); c = b[o+4]; d = b[o+5:o+4+n]
    return nbt(zlib.decompress(d) if c == 2 else gzip.decompress(d) if c == 1 else d)
def state(e):
    """A palette entry's name: {"Name": …} until Minecraft 26.3, a plain text since 26.4 ({"": text} or {"id": …} in a mixed list)."""
    return (e if isinstance(e, str) else str(e.get("Name") or e.get("id") or e.get("") or e)).split("[")[0]
def block(world, x, y, z, dim="overworld"):
    """The block saved at x y z in the world's own region file ('' when that chunk isn't there)."""
    c = chunk(world, x, z, dim)
    if c is None: return ""
    for s in c.get("sections", []):
        if s["Y"] == y >> 4:
            bs = s.get("block_states") or {}; pal = bs.get("palette") or []
            if len(pal) <= 1: return state(pal[0]) if pal else ""
            bits = max(4, (len(pal) - 1).bit_length()); per = 64 // bits; i = (y & 15) * 256 + (z & 15) * 16 + (x & 15)
            v = bs["data"][i // per] & 0xFFFFFFFFFFFFFFFF
            return state(pal[(v >> (i % per * bits)) & ((1 << bits) - 1)])
    return ""
def block_entity(world, x, y, z, dim="overworld"):
    c = chunk(world, x, z, dim) or {}
    return next((e for e in c.get("block_entities", []) if (e["x"], e["y"], e["z"]) == (x, y, z)), None)
def fingerprint(folder, skip=("logs", "session.lock")):
    """name -> (size, crc) of every file, to say "as it was"."""
    folder = Path(folder); out = {}
    for p in sorted(folder.rglob("*")):
        rel = p.relative_to(folder).as_posix()
        if p.is_file() and not any(rel == s or rel.startswith(s + "/") or rel.endswith("/" + s) for s in skip):
            out[rel] = (p.stat().st_size, zlib.crc32(p.read_bytes()))
    return out
def differ(a, b): return sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))

def own_jar(name, id):
    """A mod file of one's own that Fabric really loads: only its fabric.mod.json. Its path."""
    import zipfile
    p = OUT / "files" / name; p.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"schemaVersion": 1, "id": id, "version": "1.0.0", "name": id, "environment": "*"}))
        z.writestr("README.txt", f"{name} made for the tests")
    return str(p)
def mods_files(sid): return sorted(p.name for p in (sdir(sid) / "mods").glob("*.jar*"))
def said_at_opening(sid): return " ".join(sum(ui("await u.go(a.sid,'dashboard'); await page.waitForTimeout(3000); return [await u.toasts(), await u.bell(8)]", sid=sid), [])).replace("\n", " ")
def cut_when_swapped(sid, name, tries=8):
    """Roll back to that backup, and the program ended by force when the folders are swapped but the roll back isn't written down as done yet:
    its own note of it (.craft-conductor/roll-back/note.json) grows at that moment (only its size is looked at, so that it's never held open). Then the program is closed; False when it never hit."""
    import ctypes, threading
    k32 = ctypes.windll.kernel32; k32.OpenProcess.restype = ctypes.c_void_p; k32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]; k32.CloseHandle.argtypes = [ctypes.c_void_p]
    folder = root(sid) / ".craft-conductor" / "roll-back"; note = str(folder / "note.json")
    for n in range(1, tries + 1):
        hs = [k32.OpenProcess(1, False, p) for p in kit.procs("C")]; got = {}
        def press():
            try: got["r"] = rollback(sid, name)["message"]
            except Exception as e: got["e"] = "the page lost the program"
        th = threading.Thread(target=press); th.start(); first = None; end = time.time() + 600; hit = False
        while time.time() < end and th.is_alive():
            try: size = os.stat(note).st_size
            except OSError: size = None
            if size and first is None: first = size
            elif size and size > first: hit = True; break
        if hit: [k32.TerminateProcess(h, 1) for h in hs]
        [k32.CloseHandle(h) for h in hs]
        if hit: th.join(15); end_page()
        th.join()
        if hit:
            time.sleep(1); left = sorted(x.name for x in folder.iterdir()) if folder.exists() else []; beside = sorted(x.name for x in root(sid).iterdir() if x.name.startswith("server")); say(f"try {n}: ended; in the note's folder: {left}; beside the server: {beside}")
            if "note.json" in left and "server" in beside and "server.replaced" in beside: return True
        else: say(f"try {n}: it was over before:", got)
        up()
    return False
def players_files(sid): return sorted(p.name for p in root(sid).rglob("client-mods/*.jar*"))
def rows(sid): return ui("await u.go(a.sid,'mods'); return await u.manage()", sid=sid)
def side_of(rs, name): return next((r["side"].split("\n")[0].strip() for r in rs if name in r["text"]), "")
def delete(sid):
    """The server and all its things away, through the app (what the page's Delete server… sends)."""
    return w().post("/api/hub/delete", {"id": sid, "delete_files": True})
def exports(): return sorted((HOME / "exports").rglob("*.craft-conductor.zip"), key=os.path.getmtime)
def settings(sid): return w().get("/api/settings", sid=sid)
def api_set(sid, **k): return w().post("/api/settings", k, sid=sid)
def no_auto(sid):
    """Updates only when I press for them (else one may go in by itself in the middle of a test)."""
    return api_set(sid, auto_upgrade=False, strategy="latest-compatible")  # (made with a Minecraft picked, a server stays on it: "Stay on this version")
def check(sid): return ui("await u.go(a.sid,'updates'); return await u.check()", sid=sid, timeout=900)
def apply(sid): return ui("await u.go(a.sid,'updates'); return await u.apply()", sid=sid, timeout=1900)
def added(sid, name): return ui("await u.go(a.sid,'mods'); return await u.addMod(a.name)", sid=sid, name=name)
def removed(sid, name): return ui("await u.go(a.sid,'mods'); return await u.remove(a.name)", sid=sid, name=name)
def set_page(sid, **what): return ui("await u.go(a.sid,'settings'); return await u.settings(a.what)", sid=sid, what=what.get("what", what))
def prop(sid, key): return (re.search(rf"(?m)^{re.escape(key)}=(.*)$", (sdir(sid) / "server.properties").read_text(encoding="utf-8")) or [0, None])[1]
def listed(sid): return cc.installed(w(), sid)
def mc(sid): return status(sid).get("minecraft")
def activity(sid): return w().get("/api/events", sid=sid)["events"]
def replaced(sid): return sorted(p.name for p in root(sid).iterdir() if p.name.startswith("server.")) 
class internet:
    """The panel started again behind a proxy of our own (HTTPS_PROXY, which it honours): .off() / .on() / .slow(bytes a second). This PC's internet isn't touched."""
    PORT = 30139
    def __enter__(self):
        self.mode = OUT / "proxy.mode"; self.on(); down()
        self.p = subprocess.Popen([PY, str(OUT / "proxy.py"), str(self.PORT), str(self.mode)], stdout=open(OUT / "proxy.out", "ab"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NW)
        os.environ.update(HTTPS_PROXY=f"http://127.0.0.1:{self.PORT}", HTTP_PROXY=f"http://127.0.0.1:{self.PORT}", NO_PROXY="127.0.0.1,localhost"); up(); return self
    def on(self): self.mode.write_text("on")
    def off(self): self.mode.write_text("off")
    def cut(self, host, n): self.mode.write_text(f"cut:{host}:{n}")
    def slow(self, n): self.mode.write_text(f"slow:{n}")
    def __exit__(self, *e):
        for k in ("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY"): os.environ.pop(k, None)
        try: down(); up()
        finally: self.p.kill()

def _other_drive():
    """A folder on another drive than the servers': D: here (made by me, deleted by me at the end); on a computer without one, whatever drive is another."""
    for l in "DCF":
        try:
            if os.stat(f"{l}:\\").st_dev != os.stat(HOME.anchor).st_dev and (l != "C" or HOSTED): return Path(f"{l}:\\cc-test-0315")
        except OSError: pass
    return Path(HOME.anchor) / "cc-test-0315"
D = _other_drive()
def in_folder(folder):
    """A command window open in that folder, as far as Windows is concerned (hidden here); .kill() closes it."""
    p = subprocess.Popen([PY, "-c", "import time; time.sleep(1800)"], cwd=str(folder), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NW); time.sleep(1.5); return p
def ids(): return {x["id"]: x for x in w().get("/api/hub")["servers"]}

def invite(sid): return ui("await u.go(a.sid,'friends'); await page.waitForTimeout(2500); return await page.locator('.invite input').first().inputValue()", sid=sid)
def friend(sid, tag, env=None):
    """A friend's set-up with the link the Friends page shows now, on this PC with a home, a user folder and a Minecraft folder of its own.
    The real program when its craft-conductor:// entry in the registry is this same program's already (it writes that entry: then nothing changes), else its source."""
    import shutil, winreg
    inv = invite(sid); d = OUT / "friends" / tag; shutil.rmtree(d, ignore_errors=True)
    for x in ("mc", "appdata", "pf", "pf86"): (d / x).mkdir(parents=True)
    (d / "mc" / "launcher_profiles.json").write_text('{"profiles":{},"version":3}')
    try: same = str(exe()).lower() in winreg.QueryValue(winreg.HKEY_CURRENT_USER, r"Software\Classes\craft-conductor\shell\open\command").lower()
    except OSError: same = False
    e = {**kit.env("C"), "CRAFT_CONDUCTOR_HOME": str(d / "home"), "APPDATA": str(d / "appdata"), "LOCALAPPDATA": str(d / "appdata"), "USERPROFILE": str(d), "ProgramFiles": str(d / "pf"), "ProgramFiles(x86)": str(d / "pf86"), **(env or {})}
    if not same: e["PYTHONPATH"] = r"E:\craft-conductor\wt-rel0315\src"
    r = subprocess.run([*([exe()] if same else [PY, "-m", "craft_conductor"]), "join", inv, "--console", "-y", "--no-launcher", "--minecraft-dir", str(d / "mc")], env=e, capture_output=True, text=True, timeout=900,
                       stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", creationflags=NW, cwd=d)
    text = (r.stdout + r.stderr).replace(inv, "<link>"); jars = sorted(p.name for p in d.rglob("*.jar") if "mods" in p.parts)
    say("friend", tag, "with", "the program" if same else "its source", "exit", r.returncode, "|", text[-900:]); return r.returncode, jars, text
DRIVE = os.environ.get("DRIVE") == "1"  # (the home has the signed-in copy of the cloud: then the cloud's half of a test runs too)
def bset(sid, parts=None, copy_to=None, **more): return ui("await u.go(a.sid,'backups'); return await u.backupSettings(a.parts, a.to, a.more)", sid=sid, parts=parts or {}, to=None if copy_to is None else str(copy_to), more=more)
def brows(sid): return ui("await u.go(a.sid,'backups'); return await u.backupRows()", sid=sid)
def lines(sid, names, t=120):
    """The line of each of these backups on the Backups page, once it shows them all (on a busy PC just after opening that takes a while)."""
    end = time.time() + t
    while True:
        r = brows(sid); out = [next((x for x in r["here"] if n in x), "") for n in names]
        if all(out) or time.time() > end: return out
        time.sleep(3)
def cloud_settled(sid, names, t=600):
    """Until each of those backups' rows says that it's in the cloud, or not kept/copied there; then the rows, and the list below once it has been asked for again
    (the open page does that by itself at its next look after a copy is done: up to 30 s are given, on one open page)."""
    end = time.time() + t
    while time.time() < end:
        r = brows(sid)
        mine = [next((x for x in r["here"] if n in x), n + " (gone)") for n in names]
        if all(re.search(r"In (Google|your|\S+ ?Drive)|Not kept there|Not copied|\(gone\)", x) for x in mine): break
        time.sleep(5)
    there = [n for n, x in zip(names, mine) if re.search(r"In (Google|your|\S+ ?Drive)", x)]
    if all(any(n in x for x in r["cloud"] or []) for n in there): return r
    return ui("""await u.go(a.sid, 'backups'); let r; const at = Date.now(); do { r = await u.backupRows(); } while (Date.now() - at < 30000 && !a.names.every((n) => (r.cloud || []).some((x) => x.includes(n)))); return r;""", sid=sid, names=there)
def files(folder, end=".tar.gz"): return sorted(p.name for p in Path(folder).glob("*" + end)) if Path(folder).is_dir() else []
def small_toml(s):
    """Its backups without Minecraft's own files (125 MB each time; the server's own copies stay through a restore): small copies for the owner's cloud."""
    line = 'exclude = ["logs", "crash-reports", "libraries", "versions", "server.jar"]'
    s, n = re.subn(r"(?m)^exclude = \[.*\]", line, s, count=1)
    if not n: s = re.sub(r"(?m)^\[backups\]\s*$", "[backups]\n" + line, s, count=1) if re.search(r"(?m)^\[backups\]", s) else s + f"\n[backups]\n{line}\n"
    return s
def tiny(sid): down(); t = root(sid) / "craft-conductor.toml"; t.write_text(small_toml(t.read_text(encoding="utf-8")), encoding="utf-8"); up()
def add_elsewhere(there):
    """A server's folder somewhere else added to the list, as a person does it: Craft Conductor opened in that folder (then the panel as before); its id."""
    down(); had = None
    p = subprocess.Popen([exe(), "start", "--no-browser", "--web-port", str(PORT)], cwd=str(there), env=kit.env("C"), stdin=subprocess.DEVNULL, stdout=open(OUT / "elsewhere.out", "wb"), stderr=subprocess.STDOUT, creationflags=NW)
    global _w
    for i in range(60):
        time.sleep(2); _w = None
        try: w(); break
        except Exception: pass
    say("opened in that folder:", (OUT / "elsewhere.out").read_text(encoding="utf-8", errors="replace")[-300:]); time.sleep(3); w().post("/api/hub/quit")
    try: p.wait(90)
    except subprocess.TimeoutExpired: p.kill(); say("had to end it")
    _w = None; up(); return next((i for i, x in ids().items() if str(x.get("folder") or x.get("root") or "").lower().replace("/", "\\").startswith(str(there).lower())), None)
def cloud_on(name, nth, keep=10, **more):
    """A server of that name whose backups are copied to the cloud too (DRIVE=1: the home is signed in)."""
    if not DRIVE: raise SystemExit("needs the signed-in copy of the cloud (DRIVE=1)")
    sid = name.lower().replace(" ", "-")
    if sid not in ids():
        with slot(name.split()[-1] + "-make"): new(name, "vanilla", "latest", nth, small=True)
        local(sid); no_auto(sid)
    say(bset(sid, cloud=True, cloudKeep=keep, **more)); return sid
def verbs():
    """What each rclone of my home does: cat (reads whose a folder is), lsjson (lists one), ..."""
    return [v for v in ps(f"Get-CimInstance Win32_Process -Filter \"Name='rclone.exe'\" | Where-Object {{ $_.ExecutablePath -like '{HOME}*' }} | ForEach-Object {{ if ($_.CommandLine -match ' (cat|rcat|lsjson|copyto|deletefile) ') {{ $Matches[1] }} else {{ 'other' }} }}").split() if v]
def rclones(): return [x for x in ps(f"Get-Process rclone -ErrorAction SilentlyContinue | Where-Object {{ $_.Path -like '{HOME}*' }} | ForEach-Object {{ $_.Id }}").split() if x]

for _n in ("status job backups ask cmd block_is save block block_entity differ mods_files players_files rows side_of settings prop listed mc activity replaced exports ids files brows cloud_settled rclones cli held".split()):
    if _n in globals() and _n != "held": globals()[_n] = reader(globals()[_n])
