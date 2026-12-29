"""1396: a whole server folder with a big world copied into the servers folder while the program is open: it waits until the copy is done."""
from c import *
import shutil
c = Check(1396); src, there = "test-1396", D / "test-1396-copy"; D.mkdir(exist_ok=True)
if src not in ids():
    with slot("1396-make"): new("Test 1396", "vanilla", "latest", 24)
    local(src); no_auto(src)
    with slot("1396"): start(src); place(src, 5, 160, 5, "minecraft:gold_block"); save(src); stop(src)
    (sdir(src) / "world" / "one-very-big.bin").write_bytes(b""); f = open(sdir(src) / "world" / "one-very-big.bin", "wb"); [f.write(os.urandom(1 << 20) * 100) for _ in range(30)]; f.close()
    d = sdir(src) / "world" / "many"; d.mkdir(); [(d / f"{i:04}.bin").write_bytes(os.urandom(1 << 20)) for i in range(800)]
# its hours are on now: set on the Schedule page ("Always on" isn't hours: Mon-Sun 00-24 by its own address), then the folder is copied away and the server deleted, so that the copy is new here
say(api_set(src, hours_on=True, hours=[f"{d} 00:00-24:00" for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")])); say(status(src).get("hours"))
down()
if there.exists(): shutil.rmtree(there)
shutil.move(str(root(src)), str(there)); up(); listed_ = sorted(ids()).count(src); c.ok("the folder is away, the server isn't on the list", listed_ == 0, f"{src} is on the list {listed_} times")
was = fingerprint(there); dst = root(src)
# Explorer's way: every file made with its whole size first, then written, one after another (robocopy does the same, without a window)
with slot("1396"):
    p = subprocess.Popen(["robocopy", str(there), str(dst), "/E", "/NFL", "/NDL", "/NJH", "/NP", "/J"], stdout=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=NW); t0 = time.time(); seen = []; known = {q.relative_to(there).as_posix() for q in there.rglob("*")}; made = set()
    while p.poll() is None:
        x = ids().get(src)
        if x: seen.append((round(time.time() - t0), x.get("state"), str(x.get("problem") or x.get("error") or x.get("message") or x)[:300]))
        made |= {q.relative_to(dst).as_posix() for q in dst.rglob("*")} - known if dst.exists() else set()
        time.sleep(1)
    done = time.time(); say(f"copied in {done - t0:.0f} s; seen meanwhile: {len(seen)}", seen[:2], seen[-1:]); c.ok("the copy takes long enough to see it", len(seen) > 5, seen)
    c.ok("while it copies, the list shows it as unavailable: its files are still being copied into its folder", seen and all(s[1] not in ("running", "starting", "stopped") or "still being copied" in s[2] for s in seen) and any("still being copied" in s[2] for s in seen), seen[:3])
    states = sorted({s[1] for s in seen}); c.ok("and it isn't started", states == ["unavailable"], f"{len(seen)} looks while it was copied, always: {states}")
    new_files = len(made); c.ok("and nothing new is made in it", new_files == 0, f"files and folders in it that the copied folder doesn't have, at {len(seen)} looks: {sorted(made)}")
    while time.time() < done + 120:
        x = ids().get(src) or {}
        if x.get("state") in ("starting", "running"): break
        time.sleep(1)
    took = time.time() - done; say(f"{took:.0f} s after the copy:", x.get("state")); c.ok("within about half a minute after the copy it's there and its hours start it", x.get("state") in ("starting", "running") and took < 45, (took, x))
    idle(src); start(src) if status(src)["state"] not in ("running", "starting") else None
    while status(src)["state"] != "running": time.sleep(2)
    c.ok("with its whole world", block_is(src, 5, 160, 5, "minecraft:gold_block") and all((dst / k).exists() and (dst / k).stat().st_size == v[0] for k, v in was.items() if "/many/" in k or "very-big" in k))
    n = set(ids()); api_set(src, hours_on=False); stop(src)
down(); up(); first = ids(); c.ok("closed and opened again: every server is there at once", set(first) == n and not any("still being copied" in json.dumps(x) for x in first.values()), sorted(first))
c.done("(Copied with robocopy, unbuffered, instead of an Explorer window.)")
if not c.bad: shutil.rmtree(there, ignore_errors=True)
