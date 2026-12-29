"""1267 on a real Windows 11 ARM computer (GitHub's windows-11-arm): python arm1267.py <old exe: this code, calling itself 0.31.4> <released 0.31.5 exe or ''> <new version>
Old exe updates itself (control panel) and as a friend's program (its file name) to what GitHub really has; then a Vanilla server with the newest Minecraft (Java 25) runs."""
import platform, shutil, struct
from hwlib import *
old, new = os.path.abspath(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else ""
base = os.path.join(os.environ.get("RUNNER_TEMP", "."), "cc1267"); os.makedirs(base + "/panel", exist_ok=True); os.makedirs(base + "/friend", exist_ok=True)
say("computer:", platform.platform(), os.environ.get("PROCESSOR_ARCHITECTURE"), os.environ.get("PROCESSOR_ARCHITEW6432"), subprocess.run(["powershell", "-NoProfile", "-c", "(Get-CimInstance Win32_Processor).Name; (Get-CimInstance Win32_Processor).Architecture"], capture_output=True, text=True).stdout.split("\n"))
def kind(p):
    with open(p, "rb") as f: f.seek(0x3C); f.seek(struct.unpack("<I", f.read(4))[0] + 4); return {0x8664: "x64", 0xAA64: "ARM64"}.get(m := struct.unpack("<H", f.read(2))[0], hex(m))
ver = lambda e: subprocess.run([e, "--version"], capture_output=True, text=True).stdout.strip()
exe = shutil.copy(old, base + "/panel/craft-conductor-windows-x64.exe"); fr = shutil.copy(old, base + "/friend/craft-conductor-join-windows-x64.exe")
say("program:", kind(exe), ver(exe))
p, w = panel(exe, base + "/home", 8793)
if new:
    w.post("/api/self-update/channel", {"channel": "beta"})
    r = w.post("/api/self-update/check"); u = r.get("self_update") or {}; say("offered:", json.dumps({k: u.get(k) for k in ("version", "can_install", "reason", "current")}), r.get("message"))
    check(u.get("version") == new and u.get("can_install") is True and not u.get("reason"), "the update has its button, and no 'no download for your system'")
    w.post("/api/self-update/apply", {"version": new})
    pw = open(base + "/home/pw.txt").read()
    v = wait("the new version", lambda: (x := Web(8793, pw).get("/api/self-update"))["version"] == new and x, 420, 3); w = Web(8793, pw)
    say("runs now:", v["version"], json.dumps(v.get("update_result"))); check(ver(exe).split()[-1] == new, f"the file says {ver(exe)}")
    time.sleep(20); check(Web(8793, pw).get("/api/self-update")["version"] == new, "it stays on the new version")
    e = {**os.environ, "CRAFT_CONDUCTOR_HOME": base + "/friendhome"}
    c = subprocess.run([fr, "--accept-notice", "self-update", "--channel", "beta", "--yes"], env=e, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=400, encoding="utf-8", errors="replace")
    say("friend's:", c.returncode, (c.stdout + c.stderr).strip()[-500:]); check(ver(fr).split()[-1] == new, f"the friend's file says {ver(fr)}")
sid = create(w, name="Test 1267", loader="vanilla", minecraft="latest", port=25590)
x = start(w, sid); say("start:", x["state"], x.get("minecraft"), x.get("said")); check(x["state"] == "running", "the server with the newest Minecraft runs")
j = w.get("/api/java", sid=sid); say("java:", json.dumps(j)[:900])
b = [q for q in subprocess.run(["powershell", "-NoProfile", "-c", "(Get-Process java).Path"], capture_output=True, text=True).stdout.split("\n") if q.strip()]
for q in b: say("java running:", q.strip(), kind(q.strip()), subprocess.run([q.strip(), "-version"], capture_output=True, text=True).stderr.split("\n")[0])
w.post("/api/command", {"command": "list"}, sid=sid); check(bool(wait("list", lambda: any("players online" in l for l in console(w, sid)), 60)), "it answers in its console")
stop(w, sid); w.post("/api/hub/quit"); end()
