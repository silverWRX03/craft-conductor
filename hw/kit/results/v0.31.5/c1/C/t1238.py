"""1238: your own mod files keep their side (Players / Server) through a roll back, and one that the backup hasn't got stays, switched off."""
from c import *
sid = "test-1238"; c = Check(1238)
if not root(sid).exists():
    with slot("1238-make"): new("Test 1238", "fabric", "1.21.11", 1, mods=["ferrite-core"])
local(sid)
a, b, d = own_jar("testerc-one.jar", "testerc_one"), own_jar("testerc-two.jar", "testerc_two"), own_jar("testerc-three.jar", "testerc_three")
r = ui("await u.go(a.sid,'mods'); const t = await u.addJars([a.f]); return [t, await u.side('testerc-one.jar', 'Players')]", sid=sid, f=a); say(r)
c.ok("a file of your own put under Players", side_of(r[1]["rows"], "testerc-one.jar") == "Players" and "testerc-one.jar" in players_files(sid) and "testerc-one.jar" not in mods_files(sid), (r, mods_files(sid), players_files(sid)))
one = backup_now(sid, "players")["backup"]["name"]
r = ui("await u.go(a.sid,'mods'); return await u.side('testerc-one.jar', 'Server')", sid=sid); say(r["toasts"])
c.ok("set to Server", "testerc-one.jar" in mods_files(sid) and not players_files(sid), (mods_files(sid), players_files(sid)))
with slot("1238"): start(sid); say("mods seen by Fabric:", [l["text"][:200] for l in w().get("/api/console?since=0", sid=sid)["lines"] if "testerc" in l["text"]][:3]); listed_ = cmd(sid, "whitelist add testerc", 3); say(listed_); stop(sid)
def white(): return [x["name"].lower() for x in json.loads((sdir(sid) / "whitelist.json").read_text(encoding="utf-8"))]
c.ok("a player on the whitelist since the backup", white() == ["testerc"], white())
r = rollback(sid, one); say(r); rs = rows(sid); q = r["question"]
c.ok("the question before the roll back names the own file and the player list (issue 805): " + q.replace("\n", " "), re.search(r"Your own mod files changed: testerc-one\.jar", q) and re.search(r"Player lists changed: whitelist\.json", q) and "nothing but the world" not in q.lower(), q)
c.ok("and the whitelist is the backup's again", white() == [], f"whitelist: {white()}")
c.ok("rolled back: the file is under Players again, not under Server", r["ok"] and side_of(rs, "testerc-one.jar") == "Players" and players_files(sid) == ["testerc-one.jar"] and not [f for f in mods_files(sid) if "testerc" in f], (r, rs, mods_files(sid), players_files(sid)))
ui("await u.go(a.sid,'mods'); return await u.side('testerc-one.jar', 'Server')", sid=sid)
two = backup_now(sid, "server")["backup"]["name"]
ui("await u.go(a.sid,'mods'); return await u.side('testerc-one.jar', 'Players')", sid=sid)
c.ok("set to Players after the second backup", players_files(sid) == ["testerc-one.jar"] and "testerc-one.jar" not in mods_files(sid), (mods_files(sid), players_files(sid)))
r = rollback(sid, two); say(r); rs = rows(sid)
c.ok("rolled back: it's only on the server", r["ok"] and side_of(rs, "testerc-one.jar") == "Server" and "testerc-one.jar" in mods_files(sid) and not players_files(sid), (r, rs, mods_files(sid), players_files(sid)))
say(ui("await u.go(a.sid,'mods'); return await u.addJars([a.f])", sid=sid, f=b))
r = rollback(sid, two); say(r); q = r["question"]; c.ok("the question names the file added since", re.search(r"Your own mod files changed: testerc-two\.jar", q), q)
rs = rows(sid); row = next((x["text"] for x in rs if "testerc-two" in x["text"]), "")
c.ok("another file added since is still on the Mods page, switched off", r["ok"] and "Switch on" in row and "testerc-two.jar.disabled" in mods_files(sid), (row, mods_files(sid)))
c.ok("the message names it: " + r["message"], "testerc-two.jar" in r["message"], r)
say(ui("await u.go(a.sid,'mods'); return await u.addJars([a.f])", sid=sid, f=d))
down()
code, text = cli(sid, "notice", "--accept"); say("notice --accept: exit", code)  # (issue 803: the command line doesn't know that it was accepted in the panel)
code, text = cli(sid, "restore", two, "-y")
c.ok("craft-conductor restore with the panel closed keeps and names such a file: " + text.replace("\n", " / "), code == 0 and "testerc-three.jar" in text and any("testerc-three.jar" in f for f in mods_files(sid)), (text, mods_files(sid)))
up(); rs = rows(sid); row = next((x["text"] for x in rs if "testerc-three" in x["text"]), "")
c.ok("and it's on the Mods page after, switched off", "Switch on" in row, (row, mods_files(sid)))
with slot("1238"): start(sid); c.ok("the server starts after it all", status(sid)["state"] == "running"); stop(sid)
c.done("`craft-conductor notice --accept` was run in the test home before the command line's restore: without it the command only shows the notice, though it was accepted in the panel (issue 803, fixed in round 4: the script still runs it, so that it says nothing about 803).")
