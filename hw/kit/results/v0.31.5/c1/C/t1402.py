"""1402: copies to the cloud waiting or on their way when the program is quit, or ended: they go on by themselves once it's open again."""
from c import *
c = Check(1402); sid = cloud_on("Test 1402-" + time.strftime("%H%M"), 33); (sdir(sid) / "world" / "slow.bin").write_bytes(os.urandom(700 << 10))  # (about 1 MB a copy at 25 KB a second: one takes about 40 seconds)
NOTES = []
def again(n): ui("await u.go(a.sid,'backups'); const r = page.locator('tr', { hasText: a.n }).first(); await r.getByRole('button', { name: /Try again/ }).click(); await page.waitForTimeout(2000)", sid=sid, n=n)
def three(tag, end_it):
    n = [w().post("/api/backups/create", {"label": f"{tag}{i}"}, sid=sid) and idle(sid) and max(backups(sid), key=lambda b: b["time"])["name"] for i in (1, 2, 3)]; cells = lines(sid, n); say(cells)
    c.ok(f"{tag}: the first says Uploading, the others Waiting", "Uploading" in cells[0] and all("Waiting" in x for x in cells[1:]), cells); was = rclones(); t = time.time(); end_it(); took = time.time() - t; time.sleep(2); left = rclones()
    seen = (f"{took:.1f} s", f"rclone before: {len(was)}, after: {len(left)}")
    if tag == "quit": c.ok(f"quit: it closes as fast as ever ({took:.0f} s), and no rclone is left running", took < 15 and was and not left, seen)
    else: c.ok("ended by force while an rclone was copying", len(was) == 1, seen)
    up(); opened, looks = time.time(), []
    while time.time() < opened + 60:  # (the program ends it itself some seconds after it was opened, just before its own first copy: the two must never run at once)
        x = rclones(); looks.append((round(time.time() - opened), len([p for p in x if p in left]), len([p for p in x if p not in left])))
        if not looks[-1][1]: break
    still, both = looks[-1][1], sum(1 for _, o, nw in looks if o and nw)
    c.ok(f"{tag}: opened again, the rclone from before is ended within a minute, and never runs beside a new one", still == 0 and both == 0, f"left when it ended: {len(left)}; {len(looks)} looks in {looks[-1][0]} s, at the last one {still} from before; looks with one from before and a new one at once: {both}")
    cells = lines(sid, n); say("opened again:", cells)
    c.ok(f"{tag}: the Backups page shows them as Waiting (or going up)", all(re.search("Waiting|Uploading|In ", x) for x in cells) and any("Waiting" in x for x in cells), cells); began = None
    while began is None and time.time() < opened + 90: began = round(time.time() - opened) if "copyto" in verbs() else None
    cells = lines(sid, n); c.ok(f"{tag}: within a minute they go on by themselves (an rclone copies {began} s after the program was open)", began is not None and began <= 60 and any(re.search("Uploading|In ", x) for x in cells), (began, cells))
    r = cloud_settled(sid, n, 900); late = [k for k in n if any(k in x and "Not copied" in x and "Try again" in x for x in r["here"])]
    if late:  # (a slow cloud didn't answer in time: the page says so and why, and Try again copies it. Right so, the main agent said on 28 Dec)
        why = [x for x in r["here"] if any(k in x for k in late)]; say("not copied by themselves:", why); NOTES.append(f"{tag}: {len(late)} of the three didn't get there by itself, the page said Not copied, the reason and Try again, and Try again was pressed: {why}"); [again(k) for k in late]; r = cloud_settled(sid, n, 900)
    c.ok(f"{tag}: all three get there, once each" + (f" ({len(late)} of them after Try again)" if late else ""), all(sum(k in x for x in r["cloud"] or []) == 1 for k in n), r); return n
with internet() as net:
    net.slow(25000); a = three("quit", down) if os.environ.get("ONLY") != "ended" else []; b = three("ended", kill); net.on()
    aside = HOME / "aside-1402"; aside.mkdir(exist_ok=True)
    for n in a + b:
        for e in ("", ".json"): shutil.move(str(bdir(sid) / (n + e)), str(aside / (n + e)))
    got = []
    for n in a + b:  # (what's in the cloud, brought back by the page: each with its .json)
        j = ui("""await u.go(a.sid,'backups'); const row = page.locator('tr', { hasText: a.n }).last(); await row.getByRole('button', { name: 'Download' }).waitFor({ timeout: 60000 }); return u.job(() => row.getByRole('button', { name: 'Download' }).click())""", sid=sid, n=n)
        got.append((n, j["ok"], [(bdir(sid) / (n + e)).exists() and (bdir(sid) / (n + e)).stat().st_size == (aside / (n + e)).stat().st_size for e in ("", ".json")]))
    say(got); c.ok(f"each of the {len(a + b)} is in the cloud with its .json: downloaded again, both files are there", all(x[1] and x[2][0] and (bdir(sid) / (x[0] + ".json")).exists() for x in got), got); shutil.rmtree(aside)
    net.off(); x = backup_now(sid, "offline")["backup"]["name"]
    def cell():  # (one page, opened once and left open: without the internet it can take minutes until it shows the backups at all, and each page more makes it longer)
        r = ui("""await u.go(a.sid, 'backups'); const at = Date.now(); let blank = 0, row = ''; while (Date.now() - at < 400000) { const rows = await page.evaluate(() => [...document.querySelectorAll('table.backup-table tbody tr')].map((r) => r.innerText.replace(/\\s*[\\n\\t]\\s*/g, ' | ')));
          if (!rows.length) blank = Math.round((Date.now() - at) / 1000); row = rows.find((x) => x.includes(a.x)) || ''; if (row.includes('Not copied')) break; await page.waitForTimeout(1000); } return { row, blank, after: Math.round((Date.now() - at) / 1000) };""", sid=sid, x=x, timeout=700)
        say("without the internet:", r); NOTES.append(f"Without the internet the page showed no backups at all for {r['blank']} s, and Not copied after {r['after']} s."); return re.sub(r"(https?://[^\s\"'?]*)\?[^\s\"']*", r"\1", r["row"])  # (what follows a "?" in an address isn't noted, on purpose: cloud.py, _save_copies)
    first = cell(); c.ok("the internet off, a backup: Not copied, with the reason", re.search(r"Not copied .*Try again .*\w{4}", first), first); down(); up(); then = cell(); c.ok("closed and opened: it still says so, with the same reason", "Not copied" in then and then == first, (first, then)); net.on()
    again(x); r = cloud_settled(sid, [x]); c.ok("on again, Try again copies it", any(x in l for l in r["cloud"] or []), r)
c.done("(The internet slow, then off, for the program only, through a proxy of our own.)" + (" (Only the half with ending it by force and without the internet; the half with Quit was right on 21b9b832 at 15:52.)" if os.environ.get("ONLY") == "ended" else "") + "".join(" " + x for x in NOTES))
