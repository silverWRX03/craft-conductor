"""1279 on a real Mac with Apple silicon (GitHub's macos-latest): python3 mac1279.py <exe>. Without Rosetta first if the Mac lets us see that."""
import platform
from hwlib import *
exe = os.path.abspath(sys.argv[1]); base = os.path.join(os.environ.get("RUNNER_TEMP", "."), "cc1279"); os.makedirs(base, exist_ok=True)
sh = lambda c, t=600: (lambda r: (r.returncode, (r.stdout + r.stderr).strip()))(subprocess.run(c, shell=True, capture_output=True, text=True, timeout=t))
say("computer:", platform.platform(), sh("uname -m; sysctl -n machdep.cpu.brand_string")[1]); ros = sh("arch -x86_64 /usr/bin/true")[0] == 0; say("Rosetta on it:", ros, sh("ls /Library/Apple/usr/libexec/oah 2>&1 | head -5")[1])
say("java there:", sh("/usr/libexec/java_home -V")[1][-700:])
say("program:", sh(f"'{exe}' --version; file '{exe}'")[1])
p, w = panel(exe, base + "/home", 8793)
ids = {v: create(w, name=f"Test {v}", loader="vanilla", minecraft=v, port=25590 + i) for i, v in enumerate(("1.16.5", "1.17.1"))}
new = create(w, name="Test new", loader="vanilla", minecraft="latest", port=25595)
def setup(sid): return [c for c in w.get("/api/doctor", sid=sid)["checks"] if "java" in (c["id"] + c.get("title", c.get("name", ""))).lower()]
if not ros:
    x = start(w, ids["1.16.5"]); say("start without Rosetta:", x["state"], x["said"]); check("softwareupdate --install-rosetta" in (x["said"] or "") and "Rosetta" in x["said"], "the start says it needs Rosetta and how to get it")
    d = json.dumps(setup(ids["1.16.5"])); say("Check my setup:", d[:900]); check("softwareupdate --install-rosetta" in d, "Check my setup says the same sentence")
    say("softwareupdate:", sh("softwareupdate --install-rosetta --agree-to-license", 900)[1][-300:])
for v, sid in (*ids.items(), ("latest", new)):
    x = start(w, sid); say(v, x["state"], x.get("minecraft"), x["said"]); check(x["state"] == "running", f"{v} runs")
    for l in sh("ps -axo pid,command | grep '[j]ava' | awk '{print $2}'")[1].splitlines(): say("   java:", l[-90:], sh(f"file -b '{l}'")[1][:80])
    w.post("/api/command", {"command": "list"}, sid=sid); check(bool(wait("list", lambda: any("players online" in l for l in console(w, sid)), 90)), f"{v} answers in its console")
    if v == "1.16.5": d = setup(sid); say("Check my setup:", json.dumps(d)[:900]); check(any(c["status"] == "ok" and "8" in json.dumps(c) for c in d), "Check my setup says Java 8 is ready")
    stop(w, sid)
j = w.get("/api/java", sid=new); say("the Java page:", json.dumps(j)[:1500]); t = json.dumps(j); check(all(f'"major": {n}' in t for n in (8, 16)), "Shared Java 8 and Shared Java 16 are listed")
r = w.post("/api/java/update", sid=new); time.sleep(4); x = job(w, new); say("Update shared Java:", json.dumps(x.get("last_job"))); check((x.get("last_job") or {}).get("ok") is not False, "Update shared Java works")
w.post("/api/hub/quit"); end()
