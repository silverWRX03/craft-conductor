"""1387: an import cut off while it says Unpacking… (Quit, then by force): nothing of it stays, and the first server's own backups folder is left alone."""
from c import *
c = Check(1387); sid = "test-1387"; own = HOME / "own backups 1387"
if sid not in ids():
    with slot("1387-make"): new("Test 1387", "vanilla", "latest", 23)
    local(sid); no_auto(sid)
    with slot("1387"): start(sid); place(sid, 5, 160, 5, "minecraft:gold_block"); save(sid); stop(sid)
    down(); t = root(sid) / "craft-conductor.toml"; s = t.read_text(encoding="utf-8"); line = f'dir = {json.dumps(str(own))}'
    s = re.sub(r"(?ms)(^\[backups\][^\[]*?)^dir *=[^\n]*\n", r"\1", s, count=1); s = re.sub(r"(?m)^\[backups\][^\n]*$", lambda m: m[0] + "\n" + line, s, count=1) if re.search(r"(?m)^\[backups\]", s) else s + f"\n[backups]\n{line}\n"; import tomllib; say("its own backups folder:", tomllib.loads(s)["backups"]["dir"]); t.write_text(s, encoding="utf-8")
    d = sdir(sid) / "world" / "many"; d.mkdir()  # (a few thousand files in its world, and 1.5 GB)
    for i in range(6000): (d / f"{i:05}.dat").write_bytes(os.urandom(2000))
    for i in range(3): (d / f"big{i}.bin").write_bytes(os.urandom(1 << 20) * 500)
    up(); local(sid)
W = sdir(sid) / "world"
for l in ("one", "two"): say(backup_now(sid, l)["message"]) if not any(l in b["name"] for b in backups(sid)) else None
names = [b["name"] for b in backups(sid)]; c.ok("its two backups are in the folder set in craft-conductor.toml", all((own / n).exists() for n in names) and len(names) >= 2, (names, [p.name for p in own.iterdir()]))
e = ui("await u.go(a.sid,'settings'); return await u.exportServer({ backups: true })", sid=sid, timeout=1800); say(e["message"]); z = exports()[-1]; was = fingerprint(W); before = set(ids()); there = {p.name for p in (HOME / "servers").iterdir()}  # (the program's own README.txt too)
IMPORT = """await u.go(null, 'servers'); await page.getByRole('button', { name: 'Import a server…' }).first().click();
  await page.locator('#exports-list .mod-manager-row', { hasText: a.f }).first().getByRole('button', { name: 'Import' }).click();
  for (let i = 0; i < 300; i++) { await page.waitForTimeout(200); const t = await page.evaluate(() => document.body.innerText); if (/Unpacking/.test(t)) { await u.shot('1387-unpacking'); await page.waitForTimeout(a.ms); return (t.match(/.*Unpacking.*/) || [''])[0]; } } throw new Error('never said Unpacking')"""
# Quit can let an import finish before the program closes. The test's text (28 Dec): either nothing of the import is there, or the
# whole server, once, and it starts with its world. False: only nothing counts
WHOLE_COUNTS = True
def log_since(n): return [l[l.find("]") + 2:].strip() for l in (kit.out("C") / "panel.out").read_text(encoding="utf-8", errors="replace").splitlines()[n:] if "import" in l or "quitting" in l]
def clean(how, whole=False):
    end = time.time() + 75; left = None
    while time.time() < end:
        left = [p.name for p in (HOME / "servers").iterdir() if p.name not in there]
        if not left: break
        time.sleep(3)
    if not whole: c.ok(f"{how}: only the first server is on the list", set(ids()) == before, sorted(ids()))  # (whole: it was there, was looked at above and is deleted)
    c.ok(f"{how}: its two backups are still there", [b["name"] for b in backups(sid)] == names and all((own / n).exists() for n in names), [p.name for p in own.iterdir()])
    c.ok(f"{how}: the servers folder has no folder of the import, nor one named .new, after a minute", not left, left)
for how, end_it, ms in (("Quit", down, 700), ("ended by force", kill, 700)):
    say(ui(IMPORT, f=z.name, ms=ms)); n = sorted(p.name for p in (HOME / "servers").iterdir() if p.name not in there); at = len((kit.out("C") / "panel.out").read_text(encoding="utf-8", errors="replace").splitlines()); t0 = time.time(); end_it(); say(how, f"- closed after {time.time() - t0:.0f} s; the log since:", log_since(at)); say(how, "- in the servers folder then:", n, "| now:", sorted(p.name for p in (HOME / "servers").iterdir() if p.name not in there)); up()
    done = [x for x in ids() if x not in before]
    if done:  # (the import was over before the program closed: is it all there? then away with it, so that the rest starts clean)
        d = differ(was, fingerprint(HOME / "servers" / done[0] / "server" / "world")); n = [b["name"] for b in backups(done[0])]; local(done[0])
        with slot("1387"): start(done[0]); b_ = block_is(done[0], 5, 160, 5, "minecraft:gold_block"); stop(done[0])
        c.ok(f"{how}: the import had been finished first, and that server is whole (its world, its two backups, it starts)", len(done) == 1 and not d and sorted(n) == sorted(names) and b_, (done, d[:8], n, b_))
        if not WHOLE_COUNTS: c.ok(f"{how}: only the first server is on the list", set(ids()) == before, sorted(ids()))
        delete(done[0])
    clean(how, bool(done))
    r = ui("return await u.importServer(a.f)", f=z.name, timeout=1800); say(r); i = r["id"]; new_ = [x for x in ids() if x not in before]
    c.ok(f"{how}, imported again to the end: it's on the list once", i and new_ == [i], new_)
    d = differ(was, fingerprint(HOME / "servers" / i / "server" / "world")); c.ok(f"{how}: with the whole world", not d, d[:8])
    theirs = [b["name"] for b in backups(i)]; f = [str(p) for p in own.iterdir()]
    page = ui("await u.go(a.sid,'backups'); await page.waitForTimeout(1500); return await page.locator('table.backup-table').first().innerText().catch(() => u.text())", sid=i)
    c.ok(f"{how}: its Backups page doesn't list the first server's backups (its own are the copies that came with the export, in its own folder)", not str(settings(i).get("backups_dir") or "").startswith(str(own)) and all((HOME / "servers" / i / "backups" / n).exists() for n in theirs), (theirs, page[:500], f))
    local(i)
    with slot("1387"): start(i); c.ok(f"{how}: it starts with its world", block_is(i, 5, 160, 5, "minecraft:gold_block")); stop(i)
    delete(i); c.ok(f"{how}: the first one's backups stay when the import is deleted", all((own / n).exists() for n in names))
c.done()
