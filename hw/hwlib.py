"""Drives the real program on a borrowed GitHub computer (tests 1267 and 1279). Nothing here is part of Craft Conductor."""
import json, os, re, secrets, subprocess, sys, time, urllib.request, urllib.error
for s in (sys.stdout, sys.stderr): s.reconfigure(encoding="utf-8", errors="replace")
T0 = time.time(); BAD = []
def say(*a): print(f"[{time.time()-T0:5.0f}s]", *a, flush=True)
def check(ok, what):
    say("OK  " if ok else "BAD ", what)
    if not ok: BAD.append(what)
class Web:
    def __init__(s, port, pw=None):
        s.base, s.cookie = f"http://127.0.0.1:{port}", ""
        if pw is not None: s.post("/api/login", {"password": pw})
    def call(s, m, p, b=None, sid=None):
        if sid: p = f"/api/servers/{sid}/{p[5:]}"
        h = {"X-CRAFT-CONDUCTOR": "1", "Content-Type": "application/json", **({"Cookie": s.cookie} if s.cookie else {})}
        rq = urllib.request.Request(s.base + p, data=json.dumps(b or {}).encode() if m == "POST" else None, method=m, headers=h)
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=120) as r:
                if "Set-Cookie" in r.headers: s.cookie = r.headers["Set-Cookie"].split(";")[0]
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e: raise RuntimeError(f"HTTP {e.code} {e.read()[:400].decode('utf-8', 'replace')}") from None
    def get(s, p, **k): return s.call("GET", p, **k)
    def post(s, p, b=None, **k): return s.call("POST", p, b, **k)
def wait(what, fn, t, every=2):
    end = time.time() + t; last = None
    while time.time() < end:
        try:
            r = fn()
            if r: return r
        except Exception as e: last = e
        time.sleep(every)
    raise TimeoutError(f"{what} (last: {last})")
def panel(exe, home, port, env=None):
    os.makedirs(home, exist_ok=True)
    e = {**os.environ, "CRAFT_CONDUCTOR_HOME": home, **(env or {})}
    p = subprocess.Popen([exe, "start", "--no-browser", "--web-port", str(port)], env=e, stdin=subprocess.DEVNULL, stdout=open(home + "/panel.out", "ab"), stderr=subprocess.STDOUT)
    pf = home + "/pw.txt"
    if os.path.exists(pf): return p, wait("panel", lambda: Web(port, open(pf).read()), 120)
    w = wait("panel", lambda: Web(port, "PASSWORD"), 120); pw = "Test-" + secrets.token_urlsafe(12)
    w.post("/api/auth/change", {"mode": "password", "secret": pw}); open(pf, "w").write(pw); w = Web(port, pw)
    w.post("/api/notice/accept", {"version": w.get("/api/notice")["version"]}); return p, w
def job(w, sid, t=1200):
    time.sleep(3); return wait("job", lambda: (x := w.get("/api/status", sid=sid)) and not x.get("job") and x, t)
def create(w, **s):
    sid = w.post("/api/hub/create", {"memory_gb": 2, "port_chosen": True, "accept_eula": True, "max_players": 5, "reach": "home", "whitelist_off_ok": True, **s})["id"]
    x = job(w, sid); say("made", sid, x.get("state"), (x.get("last_job") or {}).get("message")); return sid
def start(w, sid, t=900):
    try: w.post("/api/server/start", sid=sid)
    except RuntimeError as e: return {"state": "refused", "said": str(e)}
    time.sleep(3); x = wait("start", lambda: (x := w.get("/api/status", sid=sid)) and not x.get("job") and x["state"] in ("running", "stopped", "crashed", "failed") and x, t, 4)
    x["said"] = (x.get("last_job") or {}).get("message"); return x
def stop(w, sid): w.post("/api/server/stop", sid=sid); return wait("stop", lambda: (x := w.get("/api/status", sid=sid))["state"] == "stopped" and x, 200)
def console(w, sid): return [re.sub(r"\x1b\[[0-9;]*m", "", l["text"]) for l in w.get("/api/console?since=0", sid=sid)["lines"]]
def end():
    say("BAD:", BAD) if BAD else say("ALL GOOD"); sys.exit(bool(BAD))
