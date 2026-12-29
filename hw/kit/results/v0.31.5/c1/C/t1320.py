"""1320: an area put back from a Minecraft 1.21.11 backup on a server that's on Minecraft 26 now; and the End, which the backup doesn't hold."""
from c import *
sid = "test-1320"; c = Check(1320)
if not root(sid).exists():
    with slot("1320-make"): new("Test 1320", "vanilla", "1.21.11", 7)
local(sid); no_auto(sid); W = sdir(sid) / "world"
HOUSE = [(x, y, z) for x in range(40, 44) for y in (150, 151) for z in range(40, 44)]
with slot("1320"):
    start(sid); place(sid, 40, 150, 40, "minecraft:gold_block"); ask(sid, "fill 40 150 40 43 151 43 minecraft:gold_block", r"filled|No blocks", 20); save(sid); stop(sid)
c.ok("built on Minecraft 1.21.11: 32 gold blocks at 40..43 150..151 40..43", mc(sid) == "1.21.11" and all(block(W, *p) == "minecraft:gold_block" for p in HOUSE), mc(sid)); say("folder:", region_dir(W))
b = backup_now(sid, "house"); name = b["backup"]["name"]; say(b["message"])
k = check(sid); say(k["page"][:250])
with slot("1320"):
    r = apply(sid); say(r["message"]); new_mc = mc(sid)
    c.ok(f"updated to Minecraft {new_mc}", r["ok"] and new_mc.startswith("26"), r)
    if status(sid)["state"] != "running": start(sid)
    ask(sid, "forceload add 40 40", "."); ask(sid, "fill 40 150 40 43 151 43 minecraft:air", r"filled", 20); place(sid, 100, 150, 100, "minecraft:diamond_block"); place(sid, 60, 150, 40, "minecraft:iron_block"); save(sid); stop(sid)
say("folder now:", region_dir(W))
c.ok("broken on the new Minecraft, and new things built beside it", all(block(W, *p) == "minecraft:air" for p in HOUSE) and block(W, 100, 150, 100) == "minecraft:diamond_block")
def land():  # every saved chunk outside the area: its saved bytes
    out = {}
    for f in region_dir(W).glob("r.*.mca"):
        rx, rz = map(int, f.name.split(".")[1:3]); d = f.read_bytes()
        for i in range(1024):
            loc = int.from_bytes(d[i*4:i*4+3], "big") if len(d) >= 8192 else 0
            if loc: n = int.from_bytes(d[loc*4096:loc*4096+4], "big"); out[(rx*32 + i % 32, rz*32 + i // 32)] = zlib.crc32(d[loc*4096+4:loc*4096+4+n])
    return out
before = land()
r = ui("await u.go(a.sid,'backups'); const r = await u.area(a.name, 38, 38, 46, 46, 'overworld'); await u.shot('1320-area'); return r", sid=sid, name=name); say(r)
c.ok("Put back an area…: " + r["message"], r["ok"], r)
after = land(); changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
c.ok("what was built is there again in the world's files", all(block(W, *p) == "minecraft:gold_block" for p in HOUSE), {block(W, *p) for p in HOUSE})
c.ok("only the chunk of the area changed; the land around it is as it was", changed == {(2, 2)}, sorted(changed)[:20])
with slot("1320"):
    start(sid)
    c.ok("in the running game: the gold is back, the diamond and iron blocks beside it stayed", all(block_is(sid, *p) for p in ((40, 150, 40, "minecraft:gold_block"), (43, 151, 43, "minecraft:gold_block"), (100, 150, 100, "minecraft:diamond_block"), (60, 150, 40, "minecraft:iron_block"))))
    stop(sid)
fp = fingerprint(sdir(sid))
r = ui("await u.go(a.sid,'backups'); const r = await u.area(a.name, -20, -20, 20, 20, 'end'); await u.shot('1320-end'); return r", sid=sid, name=name); say(r)
c.ok("the End is refused: " + r["message"], not r["ok"] and re.search(r"(doesn't hold|hasn't got|isn't in).*", r["message"]), r)
c.ok("the server's worlds are as they were", not differ(fp, fingerprint(sdir(sid))), differ(fp, fingerprint(sdir(sid)))[:10])
c.done()
