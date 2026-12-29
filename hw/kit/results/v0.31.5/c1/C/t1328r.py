"""1328, looked at further: a new server's first copies in the cloud, then the servers folder moved soon after, and back. Are all its copies still listed? (python t1328r.py [times])"""
from c import *
if not DRIVE: raise SystemExit("needs the signed-in copy: DRIVE=1")
def cloud(sid):
    r = w().get("/api/backups/cloud?list=fresh", sid=sid); return sorted(b["name"] for b in r.get("backups", [])), r.get("error") or r.get("problem") or ""
new_, old = D / "servers-1328r", HOME / "servers"; D.mkdir(exist_ok=True)
def move(to): r = ui("return await u.place('Servers', a.to)", to=str(to), timeout=1800); PLACE["servers"] = to; return r["toasts"]
c = Check("1328-again", "t1328r.py")
for n in range(1, int(sys.argv[1] if len(sys.argv) > 1 else 1) + 1):
    sid = cloud_on(f"Test 1328r{n}", 33); names = [backup_now(sid, l)["backup"]["name"] for l in ("one", "two")]; cloud_settled(sid, names); before = cloud(sid); say(f"try {n}, before the move:", before)
    t = time.time(); say(move(new_)); got = []
    for i in range(6):
        got.append((round(time.time() - t), *cloud(sid))); time.sleep(5)
    say("moved:", got); x = backup_now(sid, "three")["backup"]["name"]; cloud_settled(sid, [x]); there = cloud(sid); say("after a third backup:", there); say(move(old)); back = cloud(sid); say("moved back:", back)
    c.ok(f"try {n}: before the move both are listed", before[0] == sorted(names), before); c.ok(f"try {n}: after the move both are listed, at each of six looks", all(g[1] == sorted(names) for g in got), got)
    c.ok(f"try {n}: a third backup's copy is with the other two", there[0] == sorted([*names, x]), there); c.ok(f"try {n}: moved back, all three are listed", back[0] == sorted([*names, x]), back)
    if c.bad: break
c.done("(1328's cloud part on a new small server, the list asked for afresh through the panel.)")
