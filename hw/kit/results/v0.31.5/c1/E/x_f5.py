"""The friend's page loaded again (F5) after the server changed: which name and mods it has, and what a setup from it installs. With 0.31.4's program at the friend's, then this one's."""
import elib
from elib import *
S, N, NEW = "test-1413", "Test 1413", "Otter Bay 1413"
w = kit.up(T); b = Browser(); balm = lambda v: [x for x in v if "balm" in x.lower()]
try:
    for tag, exe in (("0.31.4", kit.KIT_EXE.with_name("craft-conductor-windows-x64-0.31.4.exe")), ("this one", kit.KIT_EXE)):
        elib.EXE = exe; say("---", tag, hashlib.sha256(exe.read_bytes()).hexdigest()[:8]); old = hold(w, S, "balm", 1); fr = Friend("f5"); link = invite(w, S)
        try:
            fr.join(link); fr.open(b); say("the page:", b.text(".join-head h1"))
            new = hold(w, S, "balm", 0); rename(w, S, NEW)
            fr.open(b); say("loaded again (F5):", b.text(".join-head h1")); r = fr.add(b); g = fr.game(list(fr.slugs().values())[0]); say("set up from it:", r["ends"], "| list:", servers_dat(g / "servers.dat"), "| server has", new, "| friend got", balm(jars(g)))
            mine = fr.pid; fr.join(link); fr.pid = mine; fr.open(b); say("the link opened again:", b.text(".join-head h1")); r = fr.add(b); say("set up from it:", r["ends"], "| friend has", balm(jars(g)))
        finally: fr.quit(); rename(w, S, N)
finally: b.close(); hold(w, S, "balm", 0); say("server's name:", [x["name"] for x in w.get("/api/hub")["servers"]]); kit.down(T)
