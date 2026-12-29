"""1395: moving the servers' folder and the backups' folder to another drive, ended by force in the middle, then finished."""
from c import *
import shutil, signal, threading
c = Check(1395); D.mkdir(exist_ok=True); A, B = "test-1395-a", "test-1395-b"
for i, n in enumerate(("Test 1395 A", "Test 1395 B")):
    if n.lower().replace(" ", "-") not in ids():
        with slot("1395-make"): sid = new(n, "vanilla", "latest", 21 + i)
        with slot("1395"): local(sid); start(sid); place(sid, 5, 160, 5 + i, "minecraft:gold_block"); save(sid); stop(sid)
        (sdir(sid) / "world" / "big.bin").write_bytes(os.urandom(1 << 20) * 900)  # (so that there's time to end it)
        backup_now(sid, "one")
down(); up()  # (opened once more: what it writes into a new server's settings at its first opening, the friends' download switched on, is done before the comparing)
every = sorted(ids()); say("on the list:", every)
OWN = ("logs", "session.lock", ".craft-conductor/daemon.pid", ".craft-conductor/daemon.pid.started", ".craft-conductor/copies-owner.json")  # (which process looks after it, and whose its copies are: written anew at each opening or move)
def look(where): return {s: fingerprint(where / s, OWN) for s in (A, B)}
def right(how, where, was): c.ok(f"{how}: both on the list with their worlds and backups", {A, B} <= set(ids()) and all(backups(s) for s in (A, B)) and not any((d := {s: differ(was[s], fingerprint(where / s, OWN))[:6] for s in (A, B)}).values()), f"files: {[len(x) for x in was.values()]}, other than before: {d}; backups: {[len(backups(s)) for s in (A, B)]}")
# (the page says it once in a browser: loading it a second time could miss it)
def cut(kind, to):
    """Ended by force the moment the page says Moving…; and what its own note of the move said then."""
    flag = OUT / "cut.flag"; flag.unlink(missing_ok=True); pids = kit.procs("C"); note = HOME / ".craft-conductor" / "move.json"
    def end_it():
        till = time.time() + 600
        while time.time() < till and not flag.exists(): time.sleep(0.01)
        for p in pids if flag.exists() else []:
            try: os.kill(p, signal.SIGTERM)  # (on Windows this ends it at once, as End task does)
            except OSError: pass
    t = threading.Thread(target=end_it, daemon=True); t.start()
    r = ui("const r = await u.place(a.kind, a.to, { until: 'Moving' }); require('fs').writeFileSync(a.flag, '1'); return r", sid=None, kind=kind, to=str(to), flag=str(flag), timeout=600); t.join(30); time.sleep(1); say(r); flag.unlink(missing_ok=True)
    n = json.loads(note.read_text(encoding="utf-8")) if note.exists() else {}; n = {"phase": n.get("phase", "no note: the move was over"), "items": [(Path(i["dst"]).name, i["how"], "done" if i["done"] else "not done") for i in n.get("items", [])], "files there": sum(1 for x in to.rglob("*") if x.is_file()) if to.exists() else 0}
    say("ended:", pids, "still there:", kit.procs("C"), "| its note of the move:", n); up()
    said = ui("await page.goto(u.base + '/#craft-conductor'); await page.getByRole('button', { name: 'Folders', exact: true }).click(); for (let i = 0; i < 40 && !(await u.toasts()).length; i++) await page.waitForTimeout(500); await u.shot('1395-back'); return [await u.toasts(), await u.text()]"); say(said[0]); return r, n, said
old = HOME / "servers"; to = D / "servers-1395"; was = look(old)
r, n, said = cut("Servers", to)
mid = lambda n: n["phase"] == "moving" and any(how == "copy" and done == "not done" for _, how, done in n["items"])
c.ok("ended while it said Moving…, in the middle of copying: " + str(r["words"]), r["words"] and mid(n), n); c.ok("opened again it says that everything was put back: " + str(said[0]), any("everything was put back" in t for t in said[0]), said)
right("after it", old, was); left = [p.name for p in to.iterdir()] if to.exists() else []; c.ok("the new folder has no servers in it", not left, f"in it: {left}")
r = ui("return await u.place('Servers', a.to)", to=str(to), timeout=1800); say(r); PLACE["servers"] = to
c.ok("moved again to the end: " + str(r["toasts"]), any("Saved" in t for t in r["toasts"]) and str(to) in r["rows"], r); right("moved", to, was); stays = [old.name, *(p.name for p in old.iterdir())] if old.exists() else []; c.ok("the old folder is gone", not stays, f"left of it: {stays}")
with slot("1395"):
    for i, s in enumerate((A, B)): start(s); c.ok(f"{s} starts with its world", block_is(s, 5, 160, 5 + i, "minecraft:gold_block")); stop(s)
# the backups' folder
was = look(to); names = {s: [b["name"] for b in backups(s)] for s in (A, B)}; bto = HOME / "backups-1395"  # (the servers are on the other drive now: so this is another drive again, and files are copied, not only renamed)
r, n, said = cut("Backups", bto); c.ok("the backups' folder, ended while it said Moving…, in the middle of copying: " + str(r["words"]), r["words"] and mid(n), n); c.ok("again everything was put back: " + str(said[0]), any("everything was put back" in t for t in said[0]), said)
right("after it", to, was); left = [str(p) for p in bto.rglob("*.tar.gz*")] if bto.exists() else []; c.ok("the new backups folder has none in it", not left, f"in it: {left}")
r = ui("return await u.place('Backups', a.to)", to=str(bto), timeout=1800); say(r)
c.ok("moved to the end: both servers list their backups, in the new folder", any("Saved" in t for t in r["toasts"]) and all([b["name"] for b in backups(s)] == names[s] and all((bto / s / n).exists() for n in names[s]) for s in (A, B)), (r, [str(p) for p in bto.rglob("*")][:10]))
left = [str(p) for s in (A, B) for p in (to / s / "backups").glob("*")]; c.ok("the servers' own backups folders are gone or empty", not left, f"in them: {left}")
with slot("1395"):
    for i, s in enumerate((A, B)): start(s); c.ok(f"{s} starts after it", block_is(s, 5, 160, 5 + i, "minecraft:gold_block")); stop(s)
c.done()
# back to where they were, for the other tests
say(ui("await page.goto(u.base + '/#craft-conductor'); await page.reload(); await page.getByRole('button', { name: 'Folders', exact: true }).click(); await page.getByRole('button', { name: \"Keep them in each server's folder\" }).click(); const b = u.box(); await b.waitFor(); await b.locator('button').first().click(); for (let i = 0; i < 600; i++) { await page.waitForTimeout(1000); if ((await u.toasts()).length) break; } return await u.toasts()", timeout=1800))
say(ui("return await u.place('Servers', a.to)", to=str(old), timeout=1800)); PLACE["servers"] = old
