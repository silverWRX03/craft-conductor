"""The owner's block made ready again on the program that's in the kit now: panel E up, Test 1412 new on 26.1.2 (visible.py moves it to 26.3), then visible.py.
Opens no window, Prism or game."""
from elib import *
from prep import SERVERS
if (BASE / "friends" / "visible" / "_appdata" / "PrismLauncher" / "accounts.json").exists(): raise SystemExit("somebody is signed in there: visible_go.py clean first")
w = kit.up(T); say("program", SHA)
for s in w.get("/api/hub")["servers"]:
    if s["name"] == "Test 1412": say("Test 1412 made new:", drop(w, s["id"]))
sid = server(w, "Test 1412", **SERVERS["Test 1412"])
f = HOME / "servers" / sid / "server" / "server.properties"; s = f.read_text(encoding="utf-8")
f.write_text(re.sub(r"(?m)^server-ip=.*$", "server-ip=127.0.0.1", s) if re.search(r"(?m)^server-ip=", s) else s + "\nserver-ip=127.0.0.1\n", encoding="utf-8")
say("servers and where they listen:", {p.parts[-3]: re.search(r"(?m)^server-ip=(.*)$", p.read_text(encoding="utf-8"))[1] for p in (HOME / "servers").glob("*/server/server.properties")})
r = subprocess.run([sys.executable, str(BASE / "visible.py")], creationflags=NW, stdin=subprocess.DEVNULL); say("visible.py ended with", r.returncode)
