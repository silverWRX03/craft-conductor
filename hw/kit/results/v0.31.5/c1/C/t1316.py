"""1316: what a restore that was cut off leaves, with the world's level.dat held open: Start says so and doesn't start; then it's put back."""
from c import *
from c import _re
import shutil
sid = "test-1316"; c = Check(1316)
if not root(sid).exists():
    with slot("1316-make"): new("Test 1316", "vanilla", "latest", 3)
local(sid); no_auto(sid); W = sdir(sid) / "world"
with slot("1316"): start(sid); place(sid, 3, 160, 3, "minecraft:emerald_block"); save(sid); stop(sid)
c.ok("a world with an emerald block at 3 160 3", block(W, 3, 160, 3) == "minecraft:emerald_block", block(W, 3, 160, 3)); fp = fingerprint(W)
down()
st = root(sid) / "server.restoring"; (st / "server").mkdir(parents=True); (st / "craft-conductor").mkdir()
W.rename(st / "server" / "world"); (st / "craft-conductor" / "kept.json").write_text('["world"]', encoding="utf-8")
with held(st / "server" / "world" / "level.dat"):
    up()
    r = ui("await u.go(a.sid,'dashboard'); await u.shot('1316-before'); const r = await u.start(120000); await u.shot('1316-refused'); return r", sid=sid); say(r)
    text = " ".join(r["toasts"] + r["bell"]).replace("\n", " ")
    c.ok("with level.dat held open the server doesn't start", r["state"] == "stopped" and not (W / "level.dat").exists() and (st / "server" / "world" / "region").parent.exists(), r)
    c.ok("the message names the folder the world is in", str(st / "server") in text or "server.restoring" in text, text)
    c.ok("and says to close the program that has a file open", re.search(r"close (it|the program)|open in another program", text), text)
with slot("1316"):
    r = ui("await u.go(a.sid,'dashboard'); return await u.start(600000)", sid=sid); say(r)
    text = " ".join(r["toasts"] + r["bell"]).replace("\n", " ") + json.dumps(activity(sid))[-3000:]
    c.ok("the file closed, Start again: the server starts", r["state"] == "running", r)
    c.ok("with its own world (the emerald block)", block_is(sid, 3, 160, 3, "minecraft:emerald_block"))
    c.ok("the message says that the server folder was put back", "the server folder was put back" in " ".join(r["toasts"] + r["bell"]), text)
    stop(sid)
c.ok("the world is in the server's own folder", block(W, 3, 160, 3) == "minecraft:emerald_block" and not (st / "server" / "world").exists())
# issue 806 (its fix adds this to the test's text): nothing of server.restoring stays, and a second opening says nothing
left = [p.relative_to(st).as_posix() for p in st.rglob("*")] if st.exists() else "gone"; c.ok("no server.restoring is left beside the server", left == "gone", f"server.restoring: {left}")
down(); up(); r = ui("await u.go(a.sid,'dashboard'); await page.waitForTimeout(3000); return [await u.toasts(), await u.bell(3)]", sid=sid); words = json.dumps(r, ensure_ascii=False)
c.ok("opened a second time it says nothing of an interruption", not re.search("stopped in the middle|interrupted|roll back", words), f"said: {words}")
# the same cut once more, and another world is put into the server's folder before the program is opened: neither may be lost
down(); (st / "server").mkdir(parents=True); (st / "craft-conductor").mkdir(); W.rename(st / "server" / "world"); (st / "craft-conductor" / "kept.json").write_text('["world"]', encoding="utf-8")
W.mkdir(); (W / "put in since.txt").write_text("another world", encoding="utf-8"); up(); text = said_at_opening(sid); say("said:", text[:800])
named = [Path(x) for x in dict.fromkeys(_re.findall(r"[A-Z]:\\\S*?server\.restoring(?:-\d{8}-\d{6})?", text))]; beside = sorted(p.name for p in root(sid).iterdir() if p.name.startswith("server"))
kept = [p for p in root(sid).glob("server*/world/put in since.txt")] + [p for p in root(sid).glob("server*/server/world/put in since.txt")]; c.ok("the world put in since is still there", kept, f"{[p.relative_to(root(sid)).as_posix() for p in kept]}; beside the server: {beside}")
own = [p for p in named if (p / "server" / "world" / "level.dat").is_file()]; c.ok("and the server's own world is in the folder that the message names", own and block(own[0] / "server" / "world", 3, 160, 3) == "minecraft:emerald_block", f"named: {[p.name for p in named]}; beside the server: {beside}; said: {text[:400]}")
if own: down(); shutil.rmtree(W); (own[0] / "server" / "world").rename(W); shutil.rmtree(own[0]); up()  # (its own world where it was, for 1317)
c.done()
