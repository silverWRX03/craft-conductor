"""1455, its last sentence: a server whose copies were split over two folders in the Drive (test-1404 of 28 Dec: b1, b2 in test-1404-2 and b3, b4 in test-1404-3, both its own). Only looks and downloads: nothing new goes to the Drive."""
from c import *
import shutil
c = Check("1455-split"); sid = "test-1404"; B = bdir(sid); names = sorted(p.name for p in B.glob("*.tar.gz")); old, new = names[:2], names[2:]; say(old, new)
aside = OUT / "practice" / "1455-aside"; aside.mkdir(exist_ok=True); first = old[0]
for n in (first, first + ".json"): shutil.move(str(B / n), str(aside / n))  # (as if it was no longer kept here)
was = zlib.crc32((aside / first).read_bytes())
try:
    down(); up(); r = brows(sid); say(r); cloud = r["cloud"] or []
    c.ok("the page lists the copies of both folders, once each: " + ", ".join(names), [sum(n in l for l in cloud) for n in names] == [1] * 4, cloud)
    c.ok("the older one that isn't here any more is Cloud only, with Download", any(first in l and "Cloud only" in l and "Download" in l for l in cloud) and not any(first in l for l in r["here"]), (cloud, r["here"]))
    j = ui("""await u.go(a.sid,'backups'); const row = page.locator('tr', { hasText: a.n }).last(); await row.getByRole('button', { name: 'Download' }).waitFor({ timeout: 60000 }); return u.job(() => row.getByRole('button', { name: 'Download' }).click())""", sid=sid, n=first); say(j)
    now = zlib.crc32((B / first).read_bytes()) if (B / first).exists() else None; here = [l for l in brows(sid)["here"] if first in l]
    c.ok("Download brings it back: " + str(j.get("message")), j["ok"] and len(here) == 1, (j, here)); c.ok("and it's the same file as before, byte for byte", now == was, f"checksum before {was}, now {now}")
finally:
    for n in (first, first + ".json"):
        if not (B / n).exists(): shutil.copy2(aside / n, B / n)
c.done("(The first of the split backups was moved out of the server's backups folder by the script, so that it was in the cloud only.)")
shutil.rmtree(aside)
