"""1427: a new computer with the same name of server, the same second folder (and cloud) and 2 copies to keep: the old computer's copies stay."""
from c import *
c = Check(1427); name = f"Test 1427-{time.strftime('%H%M')}"; sid = name.lower().replace(" ", "-"); copies = D / "copies-1427" / sid;  # (a name no server here had before: one of a deleted server met #839)
copies.mkdir(parents=True, exist_ok=True); away, second = HOME.with_name(HOME.name + "-first"), HOME.with_name(HOME.name + "-second")
if away.exists() or second.exists(): raise SystemExit("a home of an earlier run is still put aside: look first")
S = Path(".craft-conductor") / "cloud"
def put(a, b, t=180):
    """a renamed to b; a program that just ended can hold the folder a while (an rclone looking up the list, up to 80 s after Quit): tried again, and said."""
    at = time.time()
    while True:
        try: a.rename(b); break
        except PermissionError:
            if time.time() - at > t: raise
            if time.time() - at < 1: say("held by:", ps(f"Get-Process | Where-Object {{ $_.Path -like '{a}*' }} | ForEach-Object {{ $_.Name }}").split())
            time.sleep(2)
    if time.time() - at > 1: say(f"the folder could be renamed after {time.time() - at:.0f} s")
def make():
    with slot("1427-make"): new(name, "vanilla", "latest", 29, small=True)
    local(sid); no_auto(sid)
    say(bset(sid, copy_to=copies, copyKeep=2, **({"cloud": True, "cloudKeep": 2} if DRIVE else {})))
make() if sid not in ids() else None
old = [backup_now(sid, l)["backup"]["name"] for l in ("old1", "old2")]
if DRIVE: say(cloud_settled(sid, old))
down()
try:
    put(HOME, away); say("the first computer's folder is put aside"); kit.make_home("C")
    if DRIVE:  # (the same cloud connected on the new computer: the sign-in is moved there, never copied, and moved back at the end)
        shutil.move(str(away / S), str(HOME / S)); shutil.copytree(away / ".craft-conductor" / "tools", HOME / ".craft-conductor" / "tools", dirs_exist_ok=True)
    up(); c.ok("opened again it starts empty", not ids(), sorted(ids())); make()
    fresh = [backup_now(sid, l)["backup"]["name"] for l in ("new1", "new2", "new3")]; here = {p.name: files(p) for p in copies.iterdir()}; every = sorted(x for v in here.values() for x in v); say(here)
    c.ok("in the folder are old1, old2 and the two newest new ones", every == sorted(old + fresh[1:]), here)
    if DRIVE:
        r = cloud_settled(sid, fresh); say(r); c.ok("in the cloud's list too", len(r["cloud"]) == 4 and all(any(n in x for x in r["cloud"]) for n in old + fresh[1:]), r); c.ok("the old ones have Download there", all("Download" in next((x for x in r["cloud"] if n in x), "") for n in old), r["cloud"])
        for when in ("", " after closing and opening it"):
            r = brows(sid); line = " ".join(x for x in r["here"] if fresh[0] in x); c.ok("the first new backup's line says Not kept there" + when, "Not kept there" in line, line)
            if not when: down(); up()
finally:
    if kit.pid("C") and kit.alive(kit.pid("C")): down()
    if away.exists():
        put(HOME, second) if HOME.exists() else None; put(away, HOME)
    if (second / S).exists() and not (HOME / S).exists(): shutil.move(str(second / S), str(HOME / S))
    up(); say("the first folder is back:", sorted(ids()), "| the sign-in is in my home:", (HOME / S / "rclone.conf").exists(), "| in the second one:", (second / S).exists())
c.done("(The sign-in was moved to the new computer's folder and back.)" if DRIVE else "Folder half only.", "" if DRIVE else "the cloud's half: the signed-in copy isn't here yet")
if not c.bad and not (second / S).exists(): shutil.rmtree(second, ignore_errors=True)
