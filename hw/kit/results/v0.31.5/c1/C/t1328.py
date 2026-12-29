"""1328: the second folder (and the cloud's) of a server's backups stays its own when the servers are moved; a copy of the server gets one of its own (-2)."""
from c import *
import shutil
c = Check(1328); sid = "test-1328"; copies = D / "copies-1328"; new_ = D / "servers-1328"; D.mkdir(exist_ok=True); copies.mkdir(exist_ok=True); old = PLACE["servers"]
if sid not in ids():
    with slot("1328-make"): new("Test 1328", "vanilla", "latest", 27, small=True)
    local(sid); no_auto(sid)
say(bset(sid, copy_to=copies, **({"cloud": True, "cloudKeep": 10} if DRIVE else {})))
for l in ("one", "two"): r = backup_now(sid, l); say(r["message"])
def there(): return {p.name: (files(p), files(p, ".tar.gz.json")) for p in copies.iterdir() if p.is_dir()}
t = there(); say(t); c.ok("the folder has a .tar.gz and a .tar.gz.json for each of the two", list(t) == [sid] and len(t[sid][0]) >= 2 and [x + ".json" for x in t[sid][0]] == t[sid][1], t)
names = [b["name"] for b in backups(sid) if re.search("one|two", b["name"])]
if DRIVE: r = cloud_settled(sid, names); c.ok("both are in the cloud", all(any(n in x for x in r["cloud"] or []) for n in names), r)
def move(to): r = ui("return await u.place('Servers', a.to)", to=str(to), timeout=1800); say(r["toasts"]); PLACE["servers"] = to; return r
move(new_); c.ok("the servers are moved", sid in ids() and root(sid).exists() and not old.exists(), sorted(ids()))
if DRIVE: r = brows(sid); c.ok("the Backups page still lists both copies in the cloud", all(any(n in x for x in r["cloud"] or []) for n in names), r)
r = backup_now(sid, "three"); t = there(); c.ok("a new backup's copy goes to the same folder; no second folder is made", list(t) == [sid] and any("three" in x for x in t[sid][0]), t)
if DRIVE: names.append(r["backup"]["name"]); r = cloud_settled(sid, names[-1:]); c.ok("in the cloud too: with the first two, in one list", len(r["cloud"] or []) == 3 and all(any(n in x for x in r["cloud"]) for n in names), r["cloud"])
there_ = D / "elsewhere-1328" / sid; shutil.copytree(root(sid), there_); twin = add_elsewhere(there_)
c.ok("a copy of the server's folder in another place is a server of its own on the list", twin and twin != sid and sid in ids(), {k: v.get("folder") for k, v in ids().items()}); idle(twin); r = backup_now(twin, "twin"); say(r["message"]); t = there(); say({k: v[0] for k, v in t.items()})
c.ok(f"backed up, it gets a folder of its own: {sid}-2", any(k.endswith("-2") and any("twin" in x for x in v[0]) for k, v in t.items()) and not any("twin" in x for x in t[sid][0]), {k: v[0] for k, v in t.items()})
if DRIVE: r = cloud_settled(twin, [r["backup"]["name"]]); c.ok("in the cloud the copy has a folder of its own too: only its own backup is listed", len(r["cloud"] or []) == 1 and "twin" in r["cloud"][0], r)
delete(twin); move(old); r = backup_now(sid, "four"); t = there(); c.ok("the servers moved back: the first server still uses its own folder", any("four" in x for x in t[sid][0]) and not any("four" in x for k, v in t.items() if k != sid for x in v[0]), {k: v[0] for k, v in t.items()})
if DRIVE: names.append(r["backup"]["name"]); r = cloud_settled(sid, names[-1:]); c.ok("in the cloud too: with the first three, in one list", len(r["cloud"] or []) == 4 and all(any(n in x for x in r["cloud"]) for n in names), r["cloud"])
c.done("" if DRIVE else "Folder half only.", "" if DRIVE else "everything about the cloud: the signed-in copy isn't here yet")
if not c.bad: shutil.rmtree(D / "elsewhere-1328", ignore_errors=True)
