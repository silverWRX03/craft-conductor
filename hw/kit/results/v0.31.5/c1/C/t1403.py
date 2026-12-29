"""1403: rclone that can't be started: the Cloud column says so, and Try again copies once it can."""
from c import *
import getpass
c = Check(1403); sid = cloud_on("Test 1403", 34); n = backup_now(sid, "before")["backup"]["name"]; r = cloud_settled(sid, [n]); c.ok("a backup is copied", any(n in x for x in r["cloud"] or []), r)
rc = next((HOME / ".craft-conductor").rglob("rclone.exe")); me = getpass.getuser(); acl = lambda *x: subprocess.run(["icacls", str(rc), *x], capture_output=True, text=True, creationflags=NW).returncode
try:
    say("right taken away:", acl("/deny", f"{me}:(RX)")); x = backup_now(sid, "locked")["backup"]["name"]; end = time.time() + 180; cell = lambda: next(l for l in brows(sid)["here"] if x in l)
    while "Not copied" not in cell() and time.time() < end: time.sleep(4)
    s = cell(); c.ok("its Cloud column says Not copied, with “rclone couldn't run: …” and Try again: " + s, "Not copied" in s and "rclone couldn't run" in s and "Try again" in s, s)
finally: say("right given back:", acl("/remove:d", me))
ui("await u.go(a.sid,'backups'); const r = page.locator('tr', { hasText: a.n }).first(); await r.getByRole('button', { name: /Try again/ }).click(); await page.waitForTimeout(2000)", sid=sid, n=x); r = cloud_settled(sid, [x]); c.ok("the right given back, Try again: it's copied", any(x in l for l in r["cloud"] or []), r); c.done()
