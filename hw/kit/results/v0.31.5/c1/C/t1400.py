"""1400: a download that ends too soon, for a NeoForge server's setup and a friend's set-up: said as it is after three tries, and it works once the site is well again."""
from c import *
c = Check(1400); SAID = r"the download from \S+ was cut off before it was complete, so it wasn't used; try again"; MC = "1.21.10"
def cuts(): return (OUT / "proxy.out").read_text(errors="replace").count("cut maven.neoforged.net")
with internet() as net:
    net.cut("maven.neoforged.net", 400000); n = cuts()
    r = w().post("/api/hub/create", {"loader": "neoforge", "minecraft": MC, "motd": "Test 1400", "port": kit.T["C"][3] + free_nth(), "accept_eula": True, "memory_gb": 2, "whitelist_off_ok": True, "reach": "home"})
    sid = r["id"]; s = idle(sid, 900); j = job(sid); say(j, "cut", cuts() - n, "times")
    page = ui("await page.goto(u.base + '/#s/' + a.sid + '/setup'); await page.reload(); await page.waitForTimeout(4000); await u.shot('1400-setup'); return (await u.text()).slice(0, 1200)", sid=sid)
    c.ok("the setup stops with: " + j.get("message", "")[:250], not j.get("ok") and re.search(SAID, j.get("message", "")) and re.search(SAID, page), (j, page)); c.ok("not with Invalid or corrupt jarfile", "corrupt jarfile" not in json.dumps(j) + page.lower())
    c.ok("after three tries", cuts() - n == 3, cuts() - n)
    net.on()
    with slot("1400"):
        r = ui("""await u.go(null, 'servers'); await page.goto(u.base + '/#s/' + a.sid + '/setup'); await page.reload(); await page.waitForTimeout(3500); const e = page.getByRole('checkbox', { name: /EULA/ }).first(); if (await e.count() && !await e.isChecked()) await e.check();
          await page.getByRole('button', { name: 'Create my server', exact: true }).click(); for (let i = 0; i < 3 && await u.box().waitFor({ timeout: 5000 }).then(() => true, () => false); i++) await u.box().locator('button').first().click();
          for (let i = 0; i < 900; i++) { await page.waitForTimeout(1000); const s = await u.status(); if (s && !s.job && i > 8) break; } return (await u.status()).last_job""", sid=sid, timeout=1200); say(r)
        c.ok("the real site again, Create my server once more: it works", r and r["ok"] and not status(sid).get("setup_pending"), r); local(sid); start(sid); c.ok("and it runs", status(sid)["state"] == "running"); stop(sid)
    net.cut("maven.neoforged.net", 400000); n = cuts(); proxy = {k: os.environ[k] for k in ("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY")}
    code, jars, text = friend(sid, "cut", proxy); c.ok("a friend's set-up stops with the same words", code != 0 and re.search(SAID, text) and "corrupt jarfile" not in text.lower(), text[-1500:]); c.ok("after three tries", cuts() - n == 3, cuts() - n)
    net.on(); code, jars, text = friend(sid, "well", proxy); c.ok("and works once the site is well", code == 0 and "neoforge" in text.lower(), text[-1500:])
c.done("(The real maven.neoforged.net through a proxy of our own that closes each connection from it after 400,000 bytes, so the real program gets a file cut off in the middle.)")
