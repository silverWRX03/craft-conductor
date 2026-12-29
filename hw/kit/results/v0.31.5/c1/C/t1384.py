"""1384: a roll back of a server with a world of 1 GB, cut off by force when server.replaced is there."""
from c import *
import shutil, threading, ctypes
sid = "test-1384"; c = Check(1384); W = sdir(sid) / "world"
if not root(sid).exists():
    with slot("1384-make"): new("Test 1384", "fabric", "1.21.10", mods=["ferrite-core", "lithium"])
local(sid)
def size(): return sum(p.stat().st_size for p in W.rglob("*") if p.is_file())
no_auto(sid)
if size() < 1 << 30:  # (more land: its own region files once more, under names far away, where nobody goes)
    if not any("big" in b["name"] for b in backups(sid)):
        with slot("1384-world"):
            start(sid)
            place(sid, 5, 150, 5, "minecraft:diamond_block")
            for i in range(-4, 4): cmd(sid, f"forceload add {i*128} -256 {i*128+127} -129", 6)  # (64 chunks at a time: 256 at once stopped the server's clock for a minute)
            cmd(sid, "forceload remove all"); cmd(sid, "forceload add 5 5"); save(sid); stop(sid)
    src = sorted(region_dir(W).glob("r.*.mca"), key=lambda p: -p.stat().st_size)[:6]; i = 0
    if not src or src[0].stat().st_size < 100000: raise SystemExit("no land to copy")
    while size() < 1.15 * (1 << 30):
        for p in src: shutil.copy2(p, region_dir(W) / f"r.{2000 + i}.2000.mca"); i += 1
big = size(); say(f"world {big / 2**30:.2f} GB, marker", block(W, 5, 150, 5))
c.ok("the world is 1 GB or more", big >= 1 << 30, f"{big / 2**30:.2f} GB")
b = backup_now(sid, "big"); say(b["message"]); name = b["backup"]["name"]
# (the Settings page has no difficulty, only the setup page had: the view distance there is changed in its place)
r = set_page(sid, what={"adv:View distance": 7 if prop(sid, "view-distance") != "7" else 9}); say(r)
say(added(sid, "AppleSkin"))
with slot("1384"):
    k = check(sid); say(k["page"][:200]); r = apply(sid); say(r["message"])
    if status(sid)["state"] != "stopped": stop(sid)
import tarfile
with tarfile.open(bdir(sid) / name) as t: old_props = t.extractfile("server/server.properties").read().decode()
then = {"view": re.search(r"(?m)^view-distance=(.*)$", old_props)[1].strip(), "apple": False}
new_ = {"view": prop(sid, "view-distance").strip(), "apple": True}
def seen():
    names = " ".join(x["text"] for x in rows(sid)); files = mods_files(sid)
    page = ui("await u.go(a.sid,'settings'); await page.locator('details.advanced > summary').click(); return await page.locator('.props label', { hasText: 'View distance' }).locator('input').first().inputValue()", sid=sid)
    return {"page_mod": "AppleSkin" in names, "file": any("appleskin" in f.lower() for f in files), "view_page": page, "view_file": prop(sid, "view-distance").strip(), "files": files}
s0 = seen(); say("after the update:", s0)
c.ok("the mod and the setting (view distance) went in", s0["page_mod"] and s0["file"] and s0["view_page"] == new_["view"] != then["view"], (s0, then))
k32 = ctypes.windll.kernel32
NOTED = root(sid) / ".craft-conductor" / "roll-back"
def cut(done):
    """The program ended by force in a roll back: as soon as server.replaced is there, or (done) as soon as the program has written down that it's done, while it's still tidying up.
    None: it was over before that was seen, or before the end came (nothing of it is left, so there's nothing to say at the next opening)."""
    pids = kit.procs("C"); hs = [k32.OpenProcess(1, False, p) for p in pids]; got = {}
    def press():
        try: got["r"] = rollback(sid, name)
        except Exception as e: got["e"] = str(e)[:200]
    th = threading.Thread(target=press); th.start(); aside = NOTED / "done.json" if done else root(sid) / "server.replaced"; end = time.time() + 900
    while not aside.exists():
        if not th.is_alive() and (got.get("r") or {}).get("ok"): [k32.CloseHandle(h) for h in hs]; return None  # (it's there for a moment only: the roll back was over before it was seen)
        if time.time() > end or not th.is_alive(): raise RuntimeError(f"{aside.name} never came: {got}")
        time.sleep(.001)
    for h in hs: k32.TerminateProcess(h, 1); k32.CloseHandle(h)
    left = sorted(p.name for p in root(sid).iterdir()); th.join(15); end_page(); th.join()  # (its page waits for a program that is gone)
    notes = sorted(p.name for p in NOTED.iterdir()) if NOTED.exists() else []; say(f"ended when {aside.name} was there; beside the server:", left, "| in the note's folder:", notes)
    return left if notes else None
for n, late in enumerate((False, True), 1):
    when = "when the roll back was written down as done" if late else "as soon as server.replaced was there"
    for again in range(6 if late else 1):
        left = cut(late)
        if left is not None: break
        say(f"try {n}: the roll back was over before it could be cut off"); up()
    if left is None:  # (never a pass without having seen it)
        c.ok(f"try {n}: the program was ended {when}", left is not None, "the roll back was over each time"); break
    up()
    bell = ui("await u.go(a.sid,'dashboard'); await page.waitForTimeout(3000); return [await u.toasts(), await u.bell(6), await u.text()]", sid=sid)
    text = " ".join(bell[0] + bell[1]).replace("\n", " "); say("said:", text[:700])
    undone, done = "interrupted" in text and "put back as it was before it" in text, "had finished" in text
    c.ok(f"try {n} (ended {when}): a message says which: " + ("interrupted, all put back" if undone else "it had finished" if done else "NOTHING"), done and not undone if late else undone != done, bell)
    s = seen(); say(s); want = new_ if undone else then
    c.ok(f"try {n}: true of the Mods page, the setting (view distance, page and file) and the mods folder", s["page_mod"] == s["file"] == want["apple"] and s["view_page"] == s["view_file"] == want["view"], (want, s))
    c.ok(f"try {n}: server.replaced and server.restoring are gone", replaced(sid) == [], replaced(sid))
    with slot("1384"):
        start(sid); c.ok(f"try {n}: the server starts with its world (the diamond block is there)", block_is(sid, 5, 150, 5, "minecraft:diamond_block")); stop(sid)
    if not undone: break
# what's put into the server's folder after the cut stays (round 11 deleted it)
from since import since
since(c, sid, name, "put in since: ")
c.done("(Settings has no difficulty to change, only the setup page has: the view distance was changed there in its place.)")
