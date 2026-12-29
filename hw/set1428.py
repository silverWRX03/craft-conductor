"""1428's `web-password --set` with the control panel open: python set1428.py <exe>. The owner signed in twice, an invited person and their
paired phone; the new password is typed in the command's own window; then each of the four asks for something."""
import os, sys
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "con0809.py"), encoding="utf-8").read().split("\nexe = ")[0])
from hwlib import *
exe = os.path.abspath(sys.argv[1]); name = os.path.basename(exe); home = tempfile.mkdtemp(); os.environ["CRAFT_CONDUCTOR_HOME"] = home; log = open(os.path.join(os.path.dirname(exe), "set1428.txt"), "w", encoding="utf-8")
def note(*a): log.write(" ".join(map(str, a)) + "\n"); log.flush()
def ok(good, what): note("ok   " if good else "FAIL ", what); BAD.extend([] if good else [what])
def state(x):
    try: return "in: " + str(x.get("/api/hub").get("role"))
    except Exception as e: return str(e)[:60]
try:
    p, own = panel(exe, home, 8870); sid = create(own, name="S", motd="S", loader="vanilla", minecraft="26.1.2", port=25666); own.post("/api/hub/network", {"enabled": True}); own.post("/api/hub/network/apply"); time.sleep(6)
    pw = open(home + "/pw.txt").read(); own, second = Web(8870, pw), Web(8870, pw); r = own.get("/api/hub/remote"); host = r["addresses"][0]["host"]
    caps = next(x["caps"] for x in own.get("/api/hub/users")["catalog"]["presets"] if x["name"] == "Viewer"); i = own.post("/api/hub/users/invite", {"name": "Pat", "grants": {sid: caps}, "host": host})
    person = Web(8870); person.post("/api/invite/accept", {"token": i["url"].split("#invite=")[1], "username": "pat", "password": "Person-" + secrets.token_urlsafe(12)})
    q = own.post("/api/hub/devices/pair", {"host": host, "user": i["person"]}); phone = Web(8870); phone.post("/api/pair", {"code": q["url"].split("#pair=")[1], "name": "Pat's phone"})
    who = {"owner": own, "owner's second browser": second, "person": person, "phone": phone}; before = {k: state(x) for k, x in who.items()}; note("before:", before); ok(all(v.startswith("in") for v in before.values()), "all four are signed in")
    was = {x[1] for x in programs()}; c = cmd(); os.chdir(os.path.dirname(exe))
    with Window(c.pid) as win: win.type(f"cd /d {os.path.dirname(exe)}\rcls\r{name} web-password --set\r")
    time.sleep(14); mine = [x for x in programs() if x[0] == name.lower() and x[1] not in was]; app = next((x[1] for x in mine if x[2] in {y[1] for y in mine}), None); ok(app is not None, "--set is waiting for an answer")
    new = "Test-Word-1428-" + secrets.token_urlsafe(8)
    with Window(app) as win: win.type(new + "\r"); time.sleep(1); win.type(new + "\r"); time.sleep(4); t = win.text(); win.type("\r")
    note(t); ok("password changed" in t and new not in t, "changed, and not shown"); time.sleep(3)
    after = {k: state(x) for k, x in who.items()}; note("after:", after)
    ok(not after["owner"].startswith("in") and not after["owner's second browser"].startswith("in"), "both of the owner's browsers have to sign in again")
    ok(after["person"].startswith("in") and after["phone"].startswith("in"), "the person and their phone stay signed in"); ok(state(Web(8870, new)).startswith("in"), "the new password works")
    try: Web(8870, pw); ok(False, "the old one doesn't")
    except RuntimeError as e: ok("HTTP 4" in str(e), "the old one doesn't")
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(c.pid)], capture_output=True); Web(8870, new).post("/api/hub/quit"); p.wait(90)
except Exception as e: import traceback; note(traceback.format_exc()); BAD.append(str(e))
note("RESULT", "pass" if not BAD else "fail: " + "; ".join(BAD)); log.close()
