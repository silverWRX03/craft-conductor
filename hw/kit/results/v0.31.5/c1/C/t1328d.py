"""1328 and issue 839, on purpose: a server with copies in the cloud is deleted while its list there is still being looked up, then one of the same name is made: are the new one's copies its own, and all still listed after the servers folder was moved? (DRIVE=1 python t1328d.py [times])"""
from c import *
if not DRIVE: raise SystemExit("needs the signed-in copy: DRIVE=1")
def cloud(sid):
    r = w().get("/api/backups/cloud?list=fresh", sid=sid); return sorted(b["name"] for b in r.get("backups", [])), r.get("error") or r.get("problem") or ""
new_, old = D / "servers-1328d", HOME / "servers"; D.mkdir(exist_ok=True)
def move(to): r = ui("return await u.place('Servers', a.to)", to=str(to), timeout=1800); PLACE["servers"] = to; return r["toasts"]
def free(n):
    while f"test-1328d{n}" in ids(): n += 1
    return n
c = Check("1328-deleted", "t1328d.py")
with internet() as net:
    for t in range(1, int(sys.argv[1] if len(sys.argv) > 1 else 1) + 1):
        name = f"Test 1328d{free(t)}"; sid = cloud_on(name, 33); first = [backup_now(sid, l)["backup"]["name"] for l in ("a1", "a2")]; cloud_settled(sid, first); before = cloud(sid); say(f"try {t}, the first {name}:", before)
        c.ok(f"try {t}: the first server's two copies are in the cloud", before[0] == sorted(first), before)
        down(); up(); net.slow(int(os.environ.get("SLOW", 2000)))  # (opened again, whose folder is whose has to be looked up; slow, so that this takes longer than deleting it by hand)
        r = ui("""const asked = []; const cloud = (q) => /backups\\/cloud.*list=/.test(q.url());
page.on('request', (q) => { if (cloud(q)) asked.push({ q, from: Date.now(), to: 0 }); }); for (const e of ['requestfinished', 'requestfailed']) page.on(e, (q) => { const x = asked.find((y) => y.q === q); if (x) x.to = Date.now(); });
await u.go(a.sid, 'backups'); for (let i = 0; i < 100 && !asked.length; i++) await page.waitForTimeout(100);
const d = await u.deleteServer(a.sid, a.name), at = Date.now(); return { gone: d.gone, said: d.said, looks: asked.map((x) => ({ before: at - x.from, open: !x.to || x.to > at })) };""", sid=sid, name=name, timeout=900)
        going = verbs(); say("deleted:", r, "| rclones still running:", going); hit = bool(r["gone"] and "cat" in going)  # (opened just now, only the page's list makes it look)
        c.ok(f"try {t}: the server was deleted while the program was still looking up which folder in the cloud is its own", hit, (r, f"rclones still running: {going}")); end = time.time() + 180
        while rclones() and time.time() < end: time.sleep(1)
        net.on(); cloud_on(name, 33); names = [backup_now(sid, l)["backup"]["name"] for l in ("one", "two")]; cloud_settled(sid, names); now = cloud(sid)
        c.ok(f"try {t}: the new server of the same name lists its own two copies, not the deleted one's", now[0] == sorted(names), now); say(move(new_)); got = []
        for i in range(6): got.append(cloud(sid)); time.sleep(5)
        c.ok(f"try {t}: after the move both are listed, at each of six looks", all(g[0] == sorted(names) for g in got), got); page_ = brows(sid)
        c.ok(f"try {t}: and on the Backups page", all(any(n in x for x in page_["cloud"] or []) for n in names), page_)
        x = backup_now(sid, "three")["backup"]["name"]; cloud_settled(sid, [x]); there = cloud(sid); c.ok(f"try {t}: a third backup's copy is with the other two", there[0] == sorted([*names, x]), there)
        say(move(old)); back = cloud(sid); c.ok(f"try {t}: moved back, all three are listed", back[0] == sorted([*names, x]), back)
        if c.bad: break
c.done("(The internet slow while the server was deleted, for the program only, through a proxy of our own.)")
