"""Drives the isolated PR #184 test panel's API (like packaging/e2e_test.py's Web class)."""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

PORT = int(os.environ.get("CCPORT", "29970"))
HOME = os.environ.get("CCHOME", r"E:\craft-conductor\servers\v0.31.1-win11\home")
EXE = os.environ.get("CCEXE", r"E:\craft-conductor\release-0.31.1\craft-conductor-windows-x64.exe")
ENV = {**os.environ, "CRAFT_CONDUCTOR_HOME": HOME, "APPDATA": HOME + r"\_appdata"}
LOG = r"E:\craft-conductor\results\v0.31.1\panel-main.out"
sys.stdout.reconfigure(encoding="utf-8")


class ApiErr(Exception):
    def __init__(self, status, data):
        super().__init__(f"HTTP {status}: {data}")
        self.status, self.data = status, data


class Web:
    def __init__(self, password=None, cookie=""):
        self.cookie = cookie
        if password is not None:
            self.call("POST", "/api/login", {"password": password})

    def call(self, method, path, body=None, sid=None, headers=None, timeout=60):
        if sid:
            path = f"/api/servers/{sid}/{path[5:]}"
        h = {"X-CRAFT-CONDUCTOR": "1", "Content-Type": "application/json", **(headers or {})}
        if self.cookie:
            h["Cookie"] = self.cookie
        data = json.dumps(body).encode() if body is not None else (b"{}" if method == "POST" else None)
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                if "Set-Cookie" in r.headers:
                    self.cookie = r.headers["Set-Cookie"].split(";")[0]
                raw = r.read()
                try:
                    return json.loads(raw or b"{}")
                except ValueError:
                    return raw
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                d = json.loads(raw)
            except ValueError:
                d = raw[:300]
            raise ApiErr(e.code, d) from None

    get = lambda self, p, **k: self.call("GET", p, **k)
    post = lambda self, p, b=None, **k: self.call("POST", p, b, **k)


def wait(what, fn, timeout, every=3.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            r = fn()
            if r:
                return r
        except Exception as e:  # noqa
            last = e
        time.sleep(every)
    raise TimeoutError(f"timed out waiting for {what}" + (f" (last: {last})" if last else ""))


def cli(*args, timeout=1800):
    t = time.time()
    out = subprocess.run([EXE, *args], env=ENV, capture_output=True, text=True, timeout=timeout,
                         stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    print(f"$ craft-conductor {' '.join(args)}  ({time.time()-t:.0f}s, exit {out.returncode})")
    return out.returncode, (out.stdout + out.stderr).strip()


def session():
    try:
        with open(HOME + r"\_session.txt") as f:
            w = Web(cookie=f.read().strip())
        w.get("/api/hub")
        return w
    except (OSError, ApiErr):
        with open(HOME + r"\test-panel-password.txt") as f:
            w = Web(f.read().strip())
        save_session(w)
        return w


def save_session(w):
    with open(HOME + r"\_session.txt", "w") as f:
        f.write(w.cookie)


def pj(x):
    print(json.dumps(x, indent=1, ensure_ascii=False)[:6000])


def log_tail(n=40, grep=None):
    with open(LOG, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    if grep:
        lines = [l for l in lines if grep.lower() in l.lower()]
    print("\n".join(lines[-n:]))


def idle(w, sid, timeout=900):
    """Wait until no job is running on the server; returns its status."""
    time.sleep(3)
    return wait("job done", lambda: (x := w.get("/api/status", sid=sid)) and not x.get("job") and x, timeout, 4)


def stop(w, sid):
    w.post("/api/server/stop", sid=sid)
    return wait("stopped", lambda: (x := w.get("/api/status", sid=sid))["state"] == "stopped" and not x.get("job") and x, 300, 3)


def start(w, sid, timeout=900):
    w.post("/api/server/start", sid=sid)
    time.sleep(3)
    return wait("running", lambda: (x := w.get("/api/status", sid=sid))["state"] == "running" and not x.get("job") and x, timeout, 5)


def installed(w, sid):
    return {m["name"]: m["version"] for m in w.get("/api/mods", sid=sid)["installed"]}


def cmd(w, sid, command, want=None, wait_s=4):
    """Send a console command; return the console lines that came after it."""
    import re
    before = w.get("/api/console?since=0", sid=sid)["lines"]
    w.post("/api/command", {"command": command}, sid=sid)
    time.sleep(wait_s)
    lines = w.get("/api/console?since=0", sid=sid)["lines"]
    new = [re.sub(r"\x1b\[[0-9;]*m", "", l["text"]) for l in lines[len(before):]]
    return new
