"""1404: a server deleted and made again under the same name: its copies go to a folder of their own, the old server's stay."""
from c import *
c = Check(1404); name = f"Test 1404-{time.strftime('%H%M')}"; sid = name.lower().replace(" ", "-"); copies = D / "copies-1404" / sid; copies.mkdir(parents=True, exist_ok=True)  # (a name no server here had before)
def make(nth):
    with slot("1404-make"): new(name, "vanilla", "latest", nth, small=True)
    local(sid); no_auto(sid)
    say(bset(sid, copy_to=copies, copyKeep=2, **({"cloud": True, "cloudKeep": 10} if DRIVE else {})))
make(28) if sid not in ids() else None
first = [backup_now(sid, l)["backup"]["name"] for l in ("a1", "a2")]; c.ok("two backups, both copied", files(copies / sid) == sorted(first), files(copies / sid))
if DRIVE: say(cloud_settled(sid, first))
r = ui("return await u.deleteServer(a.sid, a.name)", sid=sid, name=name); say(r)
line = next((l for l in r["dialog"].split("\n") if "Copies of its backups stay in" in l), ""); c.ok("the Delete window says below Delete everything where the copies of its backups stay: " + line, str(copies) in line and (not DRIVE or "Google Drive" in line), r["dialog"])
c.ok("deleted", r["gone"] and sid not in ids(), r["said"]); make(28)
second = [backup_now(sid, l)["backup"]["name"] for l in ("b1", "b2", "b3")]; here = {p.name: files(p) for p in copies.iterdir()}
c.ok("the new server's copies are in a folder of their own, <its name>-2, two of them kept", here.get(sid + "-2") == sorted(second)[1:], here); c.ok("the deleted server's two backups are still in the first folder", here.get(sid) == sorted(first), here)
if DRIVE: r = cloud_settled(sid, second); c.ok("in the cloud the new server has its three, and not in the old one's folder", all(any(n in x for x in r["cloud"] or []) for n in second) and not any(n in x for n in first for x in r["cloud"] or []), r)
c.done("" if DRIVE else "Folder half only.", "" if DRIVE else "the cloud's half: the signed-in copy isn't here yet")
