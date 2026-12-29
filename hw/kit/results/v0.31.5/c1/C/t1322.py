"""1322: backups without the world or without the mods, after an update to a newer Minecraft: what the question says."""
from c import *
sid = "test-1322"; c = Check(1322)
if not root(sid).exists():
    with slot("1322-make"): new("Test 1322", "fabric", "1.21.10", 8, mods=["ferrite-core"])
local(sid); no_auto(sid)
with slot("1322"): start(sid); place(sid, 4, 160, 4, "minecraft:gold_block"); save(sid); stop(sid)
def tick(**p): return ui("await u.go(a.sid,'backups'); return await u.backupSettings(a.p)", sid=sid, p=p["p"])
names = {}
for label, parts in (("noworld", {"World": False}), ("nomods", {"World": True, "Mods and plugins": False}), ("whole", {"World": True, "Mods and plugins": True})):
    say(tick(p=parts)); b = backup_now(sid, label); say(b["message"], b["backup"].get("holds")); names[label] = b["backup"]["name"]
old = mc(sid); check(sid)
with slot("1322"):
    r = apply(sid); say(r["message"]); new_mc = mc(sid); c.ok(f"updated from {old} to Minecraft {new_mc} and started", r["ok"] and new_mc != old, r)
    if status(sid)["state"] != "running": start(sid)
    cmd(sid, "setblock 4 160 4 minecraft:diamond_block"); save(sid); stop(sid)
q = {k: question(sid, n)["question"] for k, n in names.items()}
for k, v in q.items(): say(k, "asks:", v)
LOST = "World changes since then are lost too"
c.ok("noworld: the world isn't in it, it stays as the newer Minecraft saved it, the server gets the older one, and what that can lose", f"The world isn't in this backup: it stays as Minecraft {new_mc} saved it, and the server gets Minecraft {old}" in q["noworld"] and "can lose" in q["noworld"], q["noworld"])
c.ok("noworld: it doesn't say that the world's changes are lost", LOST not in q["noworld"] and "world changes since then are lost" not in q["noworld"], q["noworld"])
c.ok("nomods: the mods stay the ones for the newer Minecraft and the server may not start", f"they stay the ones for Minecraft {new_mc}" in q["nomods"] and "may not start" in q["nomods"], q["nomods"])
c.ok("whole: neither, and that the world's changes since then are lost too", "isn't in this backup" not in q["whole"] and "aren't in this backup" not in q["whole"] and LOST in q["whole"], q["whole"])
c.ok("Cancel changed nothing", mc(sid) == new_mc and not replaced(sid))
de = question(sid, names["noworld"], lang="de")["question"]; es = question(sid, names["nomods"], lang="es")["question"]; say("de:", de); say("es:", es)
c.ok("in German and Spanish too, with both versions named", not re.search(r"\b(The world|The mods|isn't|aren't|Roll back)\b", de + es) and new_mc in de and old in de and new_mc in es, (de, es))
r = rollback(sid, names["noworld"]); say(r)
line = next((l for l in q["noworld"].splitlines() if l.startswith("The world isn't")), "?")
said = "\n".join(r["bell"] + [r["message"]]); c.ok("rolled back to noworld: the message after says the same as the question did", r["ok"] and line in said, (line, said))
c.ok(f"the server is on Minecraft {old} again, the world as the newer one left it", mc(sid) == old and block(sdir(sid) / "world", 4, 160, 4) == "minecraft:diamond_block", (mc(sid), block(sdir(sid) / "world", 4, 160, 4)))
c.done()
