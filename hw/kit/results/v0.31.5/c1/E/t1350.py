"""1350: a server's name with ; , and " in Prism Launcher: the whole name, address and memory; Update makes no second instance."""
from elib import *
NAME = 'Fun; creative, and the 12" club'
if __name__ == "__main__":
    t = Test(1350); w = kit.session(T); fr = Friend("t1350"); b = Browser()
    try:
        sid = server(w, NAME, loader="fabric", minecraft="26.1.2", mods=["fabric-api"], friends=True); no_trial_start(sid)
        port = re.search(r"(?m)^server-port=(\d+)", (HOME / "servers" / sid / "server" / "server.properties").read_text(encoding="utf-8")).group(1)
        t.eq("the server's name in the panel", next(x["name"] for x in w.get("/api/hub")["servers"] if x["id"] == sid), NAME)
        fr.join(invite(w, sid)); fr.open(b); head = b.text(".join-head h1"); t.eq("the friend's page shows", head, NAME)
        r = fr.add(b); b.shot("1350"); t.eq("set up", r["ends"], [["Prism Launcher", "ready"]])

        def look(when):
            dirs = [p for p in (fr.prism / "instances").iterdir() if (p / "instance.cfg").exists()]
            t.eq(f"{when}: instances", len(dirs), 1); c = ini(dirs[0] / "instance.cfg")
            t.eq(f"{when}: its name, read as Prism does", c.get("name", c.get("General/name")), NAME)
            t.ok(f"{when}: join on launch, and the port of the address", lambda v: v[0].lower() == "true" and v[1] == port, [str(c.get("JoinServerOnLaunch")), c.get("JoinServerOnLaunchAddress", "").rpartition(":")[2]])
            t.eq(f"{when}: the memory", [str(c.get("OverrideMemory")).lower(), int(c.get("MaxMemAlloc", 0))], ["true", 4096])
            return dirs[0], c
        d, c = look("set up")
        t.eq("the game's Multiplayer list has", [x[0] for x in servers_dat(d / ".minecraft" / "servers.dat")], [NAME])
        o = fr.opened("prismlauncher.exe"); t.eq("Prism is asked to start this instance at the server (its address left out here)", [x if x != c["JoinServerOnLaunchAddress"] else "<address>" for x in o[-1][2:]], ["--launch", d.name, "--server", "<address>"])
        fr.back(b); st = fr.joined(b); t.eq("the list says", st, [[NAME, "up to date"]])
        fr.update(b, NAME); r = fr.add(b); t.eq("Update", r["ends"], [["Prism Launcher", "ready"]]); look("after Update")
        t.unseen("the real Prism's window (its instance.cfg read with Qt's own reader instead), and Launch joining the server")
        t.done("t1350.py, 1350.png")
    finally: b.close(); fr.quit()
