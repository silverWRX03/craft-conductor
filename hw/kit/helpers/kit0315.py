"""Shared kit for the 0.31.5 hand tests on the real program (Windows). Each tester has a letter with its own home, ports and results.

    python kit0315.py up A            start tester A's control panel (hidden) and sign in; makes the home the first time
    python kit0315.py down A          Quit it the normal way (its servers stop first), and check that it's gone
    python kit0315.py kill A          end the panel's process by force (only for tests that ask for it); Java stays
    python kit0315.py who             which panels, servers and ports of ours run now
In a script:  import kit0315 as kit; w = kit.session('A'); sid = kit.new(w, 'A', 'Test 1333', loader='fabric', minecraft='1.21.1')
CC_EXE in the environment uses another program file than the test build (KIT_EXE below)."""
import json, os, secrets, shutil, subprocess, sys, time
from pathlib import Path

NW = 0x08000000  # no window
LOW = 0x4000     # below normal priority, which everything started from it takes over: the owner uses this PC
ROOT = Path(r"E:\craft-conductor")
KIT_EXE = ROOT / r"release-0.31.4-c10\craft-conductor-windows-x64.exe"   # this path has a Windows Firewall rule: never start the program from another one
RESULTS = ROOT / r"results\v0.31.5\c1"
STUB = ROOT / r"helpers\stub\stub.exe"   # stands for the browser: writes the address down, ends with 0 (pythonw.exe ends with an error, and then the real browser opens)
JAVA = ROOT / r"servers\v0.31.4-win11\gate-home\.craft-conductor\java"   # copied, never changed
# The homes' paths are old test homes whose Java already has a Windows Firewall rule: no window asks, nothing in the firewall changes.
T = {  # letter: home, panel port, friends' download port, first Minecraft port
    "A": (r"servers\v0.31.3-win11\home", 30110, 30111, 25700),
    "B": (r"servers\v0.31.3-win11\gate-home", 30120, 30121, 25720),
    "C": (r"servers\v0.31.3-win11\h811", 30130, 30131, 25740),
    "D": (r"servers\v0.31.3-win11-813\home", 30140, 30141, 25760),
    "E": (r"servers\v0.31.2-win11\h811", 30150, 30151, 25780),
    "F": (r"servers\v0.31.5-win11-f\home", 30170, 30171, 25820),  # (a new path, without a rule: new() keeps its servers on 127.0.0.1)
    "M": (r"servers\v0.31.4-win11-813\home", 30160, 30161, 25800),
}


def home(t): return ROOT / T[t][0]
def port(t): return T[t][1]
def out(t):
    p = RESULTS / t; (p / "shots").mkdir(parents=True, exist_ok=True); return p


def env(t):
    h = home(t)
    # (without CI, which GitHub sets: Fabric opens no error window when it finds it, so 1471 saw nothing, #865)
    return {**{k: v for k, v in os.environ.items() if k != "CI"}, "CRAFT_CONDUCTOR_HOME": str(h), "APPDATA": str(h / "_appdata"), "BROWSER": str(STUB), "STUB_LOG": str(out(t) / "opened.log")}


def cc(t):
    """helpers/cc.py set to this tester's panel."""
    sys.path.insert(0, str(ROOT / "helpers"))
    import cc as m
    m.PORT, m.HOME, m.EXE, m.ENV, m.LOG = port(t), str(home(t)), str(os.environ.get("CC_EXE") or KIT_EXE), env(t), str(out(t) / "panel.out")
    return m


def make_home(t):
    h = home(t); state = h / ".craft-conductor"
    if state.exists(): return
    state.mkdir(parents=True); (h / "_appdata").mkdir()
    shutil.copytree(JAVA, state / "java")
    (state / "hub.json").write_text(json.dumps({"share": {"port": T[t][2]}}), encoding="utf-8")


def pid(t):
    try: return int((out(t) / "panel.pid").read_text())
    except (OSError, ValueError): return 0


def alive(p):
    r = subprocess.run(["tasklist", "/FI", f"PID eq {p}", "/NH"], capture_output=True, text=True, creationflags=NW).stdout
    return "craft-conductor" in r


def up(t, wait_s=90):
    make_home(t)
    if pid(t) and alive(pid(t)): return session(t)
    exe = os.environ.get("CC_EXE") or str(KIT_EXE)
    with open(out(t) / "panel.out", "ab") as f:
        p = subprocess.Popen([exe, "start", "--no-browser", "--web-port", str(port(t))], env=env(t), stdout=f, stderr=f,
                             stdin=subprocess.DEVNULL, creationflags=NW | LOW | 0x200)
    (out(t) / "panel.pid").write_text(str(p.pid))
    end = time.time() + wait_s
    while True:
        try: return session(t)
        except OSError:
            if time.time() > end or p.poll() is not None: raise SystemExit(f"panel {t} didn't come up (exit {p.poll()}): see {out(t)}/panel.out")
            time.sleep(1.5)


def session(t):
    """Signed in as the owner. The first time: PASSWORD, changed to one of its own (kept in the home's test-panel-password.txt)."""
    m = cc(t); f = home(t) / "test-panel-password.txt"
    if not f.exists():
        w = m.Web("PASSWORD"); new = "Test-" + secrets.token_urlsafe(12)
        w.post("/api/auth/change", {"mode": "password", "secret": new}); f.write_text(new, encoding="utf-8")
        w = m.Web(new)
    else: w = m.session()
    m.save_session(w)
    n = w.get("/api/notice")
    if not n.get("accepted"): w.post("/api/notice/accept", {"version": n.get("version", 3)})
    return w


def procs(t):
    """The panel's own processes (the program starts a second one of itself); Java and other children aren't in it."""
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
        f"Get-CimInstance Win32_Process -Filter \"Name like '%craft-conductor%'\" | Where-Object {{ $_.ProcessId -eq {pid(t)} -or $_.ParentProcessId -eq {pid(t)} }} | ForEach-Object {{ $_.ProcessId }}"],
        capture_output=True, text=True, creationflags=NW).stdout
    return [int(x) for x in r.split()]


def kill(t):
    """End the panel by force, as End task in the Task Manager does. Its servers' Java stays."""
    ps = procs(t)
    for p in ps: subprocess.run(["taskkill", "/F", "/PID", str(p)], capture_output=True, creationflags=NW)
    print(f"panel {t}: ended", ps)


def down(t):
    w = session(t); p = pid(t); w.post("/api/hub/quit")
    end = time.time() + 240
    while alive(p) and time.time() < end: time.sleep(2)
    print(f"panel {t} (pid {p}):", "STILL RUNNING" if alive(p) else "closed")


def new(w, t, name, loader="vanilla", minecraft="latest", nth=0, **more):
    """A new server through the same call as the setup page's button; returns its id once setup is done (2 GB, its own port)."""
    m = cc(t)
    r = w.post("/api/hub/create", {"loader": loader, "minecraft": minecraft, "motd": name, "port": T[t][3] + nth, "accept_eula": True,
                                   "memory_gb": 2, "whitelist_off_ok": True, "reach": "home", **more})
    s = m.idle(w, r["id"], 1800)
    print(r["id"], s.get("state"), "|", (s.get("last_job") or {}).get("message"))
    if t == "F": for_bots(t, r["id"])
    return r["id"]


def for_bots(t, sid):
    """Set a STOPPED server so that bots can join: no Microsoft sign-in, and only from this PC (127.0.0.1)."""
    import re
    p = home(t) / "servers" / sid / "server" / "server.properties"; s = p.read_text(encoding="utf-8")
    for k, v in (("online-mode", "false"), ("enforce-secure-profile", "false"), ("server-ip", "127.0.0.1")):
        s = re.sub(rf"(?m)^{k}=.*$", f"{k}={v}", s) if re.search(rf"(?m)^{k}=", s) else s + f"{k}={v}\n"
    p.write_text(s, encoding="utf-8")


def bots(t, n, minecraft_port, prefix="Bot", version="26.1", minutes=10):
    """n players (mineflayer) join 127.0.0.1:<port> and stay; returns the process: .terminate() it when done. Their log: <results>/bots.out"""
    f = open(out(t) / "bots.out", "ab")
    return subprocess.Popen(["node", str(ROOT / "bots" / "bots.js"), str(n), prefix, "2000", str(minecraft_port)], env={**os.environ, "MCV": version},
                            cwd=str(ROOT / "bots"), stdout=f, stderr=f, stdin=subprocess.DEVNULL, creationflags=NW | LOW)


def who():
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
        "Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'craft-conductor|java|node|prism|msedge' -and $_.CommandLine -match 'v0\\.31\\.[2-5]|release-0\\.31|craft-conductor.bots|playwright' } | ForEach-Object { \"$($_.ProcessId) $($_.Name) $($_.CommandLine.Substring(0,[Math]::Min(170,$_.CommandLine.Length)))\" }"],
        capture_output=True, text=True, creationflags=NW).stdout
    print(r or "nothing of ours runs")


if __name__ == "__main__":
    a = sys.argv[1:] + ["", ""]
    if a[0] == "up": up(a[1]); print(f"panel {a[1]}: http://127.0.0.1:{port(a[1])} pid {pid(a[1])}")
    elif a[0] == "down": down(a[1])
    elif a[0] == "kill": kill(a[1])
    elif a[0] == "who": who()
    else: sys.exit(__doc__)
