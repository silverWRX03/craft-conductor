"""1317: data packs put by hand in an unfinished server's world folder stay when a world with one of the same name is imported."""
from c import *
import zipfile
c = Check(1317); sid = "test-1317"
def pack(says):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("pack.mcmeta", json.dumps({"pack": {"description": says, "pack_format": 48, "supported_formats": [48, 999], "min_format": 48, "max_format": 999}}))
        z.writestr("data/testerc/function/hello.mcfunction", f"say {says}")
    return b.getvalue()
WORLDS, MINE, OTHER = pack("of the world"), pack("put by hand"), pack("the other one")
# Castle.zip: the world of my vanilla test server, with datapacks/mine.zip in it
src = sdir("test-1316") / "world"; castle = OUT / "files" / "Castle.zip"; castle.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(castle, "w", zipfile.ZIP_DEFLATED) as z:
    for p in src.rglob("*"):
        if p.is_file() and p.name != "session.lock" and "datapacks" not in p.parts: z.write(p, "Castle/" + p.relative_to(src).as_posix())
    z.writestr("Castle/datapacks/mine.zip", WORLDS)
mark = block(src, 3, 160, 3); say("Castle has at 3 160 3:", mark)
with internet() as net:
    net.off(); say("the program's internet is off")
    r = w().post("/api/hub/create", {"loader": "vanilla", "minecraft": mc("test-1316"), "motd": "Test 1317", "port": kit.T["C"][3] + free_nth(), "accept_eula": True, "memory_gb": 2, "whitelist_off_ok": True, "reach": "home"})
    sid = r["id"]; s = idle(sid, 900); say(sid, s.get("setup_pending"), job(sid))
    c.ok("with the internet off the new server's setup fails: " + job(sid).get("message", "")[:150], s.get("setup_pending") and not job(sid).get("ok"), s.get("last_job"))
    d = sdir(sid) / "world" / "datapacks"; d.mkdir(parents=True, exist_ok=True); (d / "mine.zip").write_bytes(MINE); (d / "other.zip").write_bytes(OTHER)
    net.on(); say("on again")
    with slot("1317"):
        r = ui("""await page.goto(u.base + '/#s/' + a.sid + '/setup'); await page.reload(); await page.waitForTimeout(3500); await u.shot('1317-setup', true);
          await page.locator('button.choice', { hasText: 'Import a world' }).first().click();
          await page.locator('#pick-world input[type=file]').setInputFiles(a.zip);
          await page.locator('#pick-world').waitFor({ state: 'detached', timeout: 180000 }); await page.waitForTimeout(1500);
          const eula = page.getByRole('checkbox', { name: /EULA/ }).first(); if (await eula.count() && !await eula.isChecked()) await eula.check();
          await u.shot('1317-form', true); const seen = (await u.toasts()).length;
          await page.getByRole('button', { name: 'Create my server', exact: true }).click();
          const asks = []; for (let i = 0; i < 4; i++) { const b = u.box(); if (await b.waitFor({ timeout: 6000 }).then(() => true, () => false)) { asks.push(await b.innerText()); await b.locator('button').first().click(); } else break; }
          for (let i = 0; i < 900; i++) { await page.waitForTimeout(1000); const s = await u.status(); if (s && !s.job && i > 8) break; }
          await page.waitForTimeout(4000); await u.shot('1317-done');
          return { asks, toasts: (await u.toasts()).slice(seen), bell: await u.bell(4), status: await u.status(), page: (await u.text()).slice(0, 1500) }""", sid=sid, zip=str(castle), timeout=1200)
        say({k: v for k, v in r.items() if k != "status"}); s = r["status"]; text = " ".join(r["toasts"] + r["bell"] + [r["page"], (s.get("last_job") or {}).get("message") or ""])
        c.ok("the server is ready", not s.get("setup_pending") and (s.get("last_job") or {}).get("ok"), s.get("last_job"))
        c.ok("the message says that yours is kept as world/datapacks/mine.zip.old", "world/datapacks/mine.zip.old" in text, text[:900])
        got = {p.name: p.read_bytes() for p in d.iterdir()}
        c.ok("world/datapacks holds the world's own mine.zip, yours as mine.zip.old and the other one, whole", got.get("mine.zip") == WORLDS and got.get("mine.zip.old") == MINE and got.get("other.zip") == OTHER, {k: len(v) for k, v in got.items()})
        c.ok("and the world is Castle", block(sdir(sid) / "world", 3, 160, 3) == mark == "minecraft:emerald_block", block(sdir(sid) / "world", 3, 160, 3))
        local(sid); start(sid); packs = " ".join(cmd(sid, "datapack list", 3)); say(packs); c.ok("Minecraft runs with it and sees both packs", "mine.zip" in packs and "other.zip" in packs and block_is(sid, 3, 160, 3, "minecraft:emerald_block"), packs); stop(sid)
c.done("(The internet was off for the program only, through a proxy of our own that refuses.)")
