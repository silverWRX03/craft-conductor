"""1411: the same Fabric backup without its .json: refused on other types, restored on Fabric. (After t1409: its backup.)"""
from c import *
import shutil
c = Check(1411); BLOCK = "mcwbridges:oak_log_bridge_middle"
def make(name, loader, nth, **k):
    sid = name.lower().replace(" ", "-")
    if not root(sid).exists():
        with slot("1411-make"): sid = new(name, loader, "1.21.11", nth, really=True, **k)
    local(sid); return sid
base = "test-1409"; src = next(p for p in bdir(base).glob("*blocks*.tar.gz")); name = src.name; fabric_mods = mods_files(base)
def bring(sid): bdir(sid).mkdir(exist_ok=True); shutil.copy2(src, bdir(sid) / name)
def refused(sid, how, label, text):
    c.ok(f"{how}: refused, it says a backup of a Fabric server, this server is {label}, and to make a new Fabric server and restore it there", f"This is a backup of a Fabric server, and this server is {label}" in text and "make a new Fabric server and restore it there" in text, text)
for label, loader, nth in (("Vanilla", "vanilla", 11), ("Paper", "paper", 12), ("NeoForge", "neoforge", 13)):
    with slot("1411"): sid = make(f"Test 1411 {label}", loader, nth); no_auto(sid); start(sid); place(sid, 9, 160, 9, "minecraft:emerald_block"); save(sid); stop(sid)
    down(); up()  # (a new server's craft-conductor.toml gets a line at the first opening: the friends' download, always on now)
    bring(sid); fp = fingerprint(sdir(sid)); toml = (root(sid) / "craft-conductor.toml").read_bytes()
    r = rollback(sid, name); say(r["question"], "=>", r["message"])
    refused(sid, label, label, r["message"]); c.ok(f"{label}: it isn't called done", not r["ok"], r)
    down(); code, text = cli(sid, "restore", name, "-y"); refused(sid, f"{label}, command line", label, text); c.ok(f"{label}: the command ends with an error", code != 0, code); up()
    d = differ(fp, fingerprint(sdir(sid))); c.ok(f"{label}: world, mods and settings are as they were", not d and (root(sid) / "craft-conductor.toml").read_bytes() == toml and not replaced(sid), (d[:8], replaced(sid), "craft-conductor.toml the same: " + str((root(sid) / "craft-conductor.toml").read_bytes() == toml)))
    with slot("1411"): start(sid); c.ok(f"{label}: and it starts, with its own world", block_is(sid, 9, 160, 9, "minecraft:emerald_block")); stop(sid)
    if loader != "vanilla": delete(sid)
sid = make("Test 1411 Fabric", "fabric", 12); no_auto(sid); bring(sid)
r = rollback(sid, name); say(r["question"], "=>", r["message"])
c.ok("a new Fabric server: it's restored: " + r["message"], r["ok"], r)
c.ok("the world and the mod files are there", block(sdir(sid) / "world", 6, 160, 6) == BLOCK and mods_files(sid) == fabric_mods, (block(sdir(sid) / "world", 6, 160, 6), mods_files(sid)))
local(sid)
with slot("1411"): start(sid); c.ok("and it starts on Fabric with the mod's block", block_is(sid, 6, 160, 6, BLOCK)); stop(sid)
delete(sid)
sid = "test-1411-vanilla"; b = backup_now(sid, "own"); own = b["backup"]["name"]; (bdir(sid) / (own + ".json")).unlink()
for p in sdir(sid).iterdir(): shutil.rmtree(p) if p.is_dir() else p.unlink()
left_in = sorted(x.name for x in sdir(sid).iterdir()); infos = sorted(x.name for x in bdir(sid).glob("*.tar.gz.json")); c.ok("a Vanilla server's own backup without its .json, and its server folder empty", left_in == [] and own + ".json" not in infos, f"in the server folder: {left_in}; details files in the backups folder: {infos}")
r = rollback(sid, own); say(r); c.ok("it isn't refused: " + r["message"], r["ok"] and block(sdir(sid) / "world", 9, 160, 9) == "minecraft:emerald_block", r)
with slot("1411"): start(sid); c.ok("and it starts with its world", block_is(sid, 9, 160, 9, "minecraft:emerald_block")); stop(sid)
delete(sid); c.done()
