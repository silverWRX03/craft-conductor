"""1319: a server whose own folder is somewhere else, exported with its backups and imported: rolling back the imported one leaves the first alone."""
from c import *
import shutil
sid = "test-1319"; c = Check(1319); AWAY = HOME / "elsewhere-1319" / "server"; COPIES = D / "1319-copies"; COPIES.mkdir(parents=True, exist_ok=True)
if not root(sid).exists():
    with slot("1319-make"): new("Test 1319", "vanilla", "latest", 4)
local(sid); no_auto(sid)
down(); AWAY.parent.mkdir(exist_ok=True); shutil.move(str(sdir(sid)), str(AWAY))
toml = root(sid) / "craft-conductor.toml"; s = toml.read_text(encoding="utf-8")
sec = re.search(r"(?ms)^\[server\]\n(.*?)(?=^\[|\Z)", s)
body = re.sub(r"(?m)^dir\s*=.*\n", "", sec[1]); toml.write_text(s[:sec.start(1)] + f"dir = '{AWAY}'\n" + body + s[sec.end(1):], encoding="utf-8")
up()
r = ui("await u.go(a.sid,'backups'); return await u.backupSettings({}, a.to)", sid=sid, to=str(COPIES)); say(r)
b = backup_now(sid, "first"); say(b["message"])
c.ok("a backup of the server in its other folder, copied to the second folder too", b["ok"] and any("first" in p.name for p in COPIES.rglob("*.tar.gz")), (b, list(COPIES.rglob("*"))[:5]))
r = ui("await u.go(a.sid,'backups'); return await u.backupSettings({}, '')", sid=sid); say(r)
c.ok("Also copy every backup to is empty again", not settings(sid).get("backup_copy_to"), settings(sid).get("backup_copy_to"))
SIGN = 'minecraft:oak_sign{front_text:{messages:["Tester C","was here","",""]}}'
with slot("1319"):
    start(sid); place(sid, 2, 170, 2, "minecraft:stone"); place(sid, 2, 171, 2, SIGN); save(sid); stop(sid)
sign = block_entity(AWAY / "world", 2, 171, 2); say("sign:", sign)
c.ok("a sign put down in the first server's world", sign and "Tester C" in json.dumps(sign), sign)
first = fingerprint(AWAY)
e = ui("await u.go(a.sid,'backups'); return await u.exportServer({ backups: true })", sid=sid); say(e["message"]); z = exports()[-1]
r = ui("return await u.importServer(a.f)", f=z.name); say(r)
c.ok("exported with its backups and imported as a new server", e["ok"] and r["id"], (e, r)); sid2 = r["id"]
c.ok("the imported one has the backup", any("first" in b["name"] for b in backups(sid2)), [b["name"] for b in backups(sid2)])
no_auto(sid2)
with slot("1319"):
    if sdir(sid2).exists(): local(sid2)
    for x in (sid, sid2): start(x); say(x, "runs"); stop(x)
first = fingerprint(AWAY); name = next(b["name"] for b in backups(sid2) if "first" in b["name"])
for n in (1, 2):
    r = rollback(sid2, name); say(r)
    c.ok(f"roll back {n} of the imported server: {r['message']}", r["ok"], r)
    folder = w().get("/api/hub")["servers"]; mine = next(x for x in folder if x["id"] == sid2); cfg = (root(sid2) / "craft-conductor.toml").read_text(encoding="utf-8")
    c.ok(f"after roll back {n} its folder is still its own", str(AWAY) not in cfg and sdir(sid2).is_dir() and (sdir(sid2) / "world").is_dir(), (mine.get("folder"), re.findall(r"(?m)^(?:dir|copy_to).*$", cfg)))
    c.ok(f"after roll back {n} Also copy every backup to is still empty", not settings(sid2).get("backup_copy_to"), settings(sid2).get("backup_copy_to"))
now = fingerprint(AWAY); sign = block_entity(AWAY / "world", 2, 171, 2)
c.ok("the first server's world is as it was left: the sign is there, no file differs", sign and "Tester C" in json.dumps(sign) and not differ(first, now), differ(first, now)[:10])
c.ok("and the imported one's world is the backup's (no sign)", not block_entity(sdir(sid2) / "world", 2, 171, 2), block_entity(sdir(sid2) / "world", 2, 171, 2))
with slot("1319"):
    start(sid); c.ok("the sign is still there in the running first server", block_is(sid, 2, 171, 2, "minecraft:oak_sign")); stop(sid)
c.done("(\"Open folder\" was not pressed, it opens a window: the folder was read from the server's settings and the disk.)")
