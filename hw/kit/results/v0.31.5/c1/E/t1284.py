"""1284: Zoomify for a friend on Fabric 26.3 without a word on KotlinLangForge; Backpacks! on a NeoForge server without Fabric API."""
from elib import *
from prep import SERVERS
F, N = "Test 1284", "Test 1284 NeoForge"
if __name__ == "__main__":
    t = Test(1284); w = kit.session(T); fr = Friend("t1284"); b = Browser()
    try:
        sid = server(w, F, **SERVERS[F]); no_trial_start(sid)
        fr.join(invite(w, sid)); fr.open(b); got = fr.extra(b, "More mods", "Zoomify")
        t.ok("picked Zoomify: what comes along", lambda v: "Zoomify" in v[0] and "KotlinLangForge" not in " ".join(v) and v[1], [got["said"], " ".join(got["toasts"])])
        t.ok("Your extras", lambda v: v and "Zoomify" in v[0], fr.extras(b))
        r = fr.add(b); b.shot("1284-zoomify", full=True); t.eq("Add to my launchers: a question, and its end", [r["asked"], r["ends"]], ["", [["Prism Launcher", "ready"]]])
        t.ok("Zoomify and what it needs are among the mods", lambda v: any("zoomify" in x.lower() for x in v) and any("kotlin" in x.lower() for x in v), jars(fr.game(list(fr.slugs().values())[0])))
        t.ok("its Progress, without KotlinLangForge", lambda v: "done: added" in v and "kotlinlangforge" not in v.lower(), r["log"])
        fr.quit()
        # NeoForge: Backpacks! added on the server's Mods page
        with slot("1284"):  # (one for making it, which starts Minecraft for a moment, and for its start)
            n = server(w, N, **SERVERS[N])
            d = w.get("/api/mods", sid=n)
            if d["configured"] or d["players_only"] or d["players_mods"]: drop(w, n); n = server(w, N, **SERVERS[N])  # (of an earlier try)
            t.eq("NeoForge server: its mods before", [x["name"] for x in w.get("/api/mods", sid=n)["configured"]], [])
            b.js("await S.newPage('panel')"); b.panel(w, f"#s/{n}/mods", "panel")
            b.js("""await page.getByRole('button', {name: /Download mods/}).click(); await page.locator('.browse-results .result').first().waitFor();
            await page.locator('input[type=search]:visible').first().fill('Backpacks!'); await page.waitForTimeout(3000)""", None, "panel")
            said = b.js("""const row = page.locator('.browse-results .result', {has: page.locator('.name', {hasText: /^Backpacks!/})}).first(); await row.waitFor(); await row.locator('input[type=checkbox]').check();
                await page.waitForTimeout(5000); await S.shot('1284-picked', page); return page.locator('.browse-footer:visible').first().innerText()""", None, "panel")
            t.ok("NeoForge: Backpacks! ticked in the mod browser", lambda v: "Backpacks!" in v and "Fabric" not in v, " ".join(said.split()))
            b.js("await page.locator('.browse-footer:visible').first().getByRole('button', {name: /^Add selected/}).click(); await page.waitForTimeout(6000); await page.locator('#bell').click(); await page.waitForTimeout(600)", None, "panel"); b.shot("1284-added", "panel")
            t.ok("added: the message (in the bell)", lambda v: "Fabric" not in v and "Backpacks" in v, b.js("return page.locator('.bell-item .bell-text').first().innerText()", None, "panel"))
            c = w.get("/api/mods", sid=n)["configured"]; t.eq("the server's list: each mod and what comes with it", [[x["name"], [d["name"] for d in x["deps"]]] for x in c], [["Backpacks!", []]])
            b.panel(w, f"#s/{n}/dashboard", "panel"); b.js("await page.getByRole('button', {name: 'Start', exact: true}).first().click()", None, "panel")
            t0 = time.time()
            while time.time() - t0 < 400 and w.get("/api/status", sid=n)["state"] not in ("running", "crashed", "failed"): time.sleep(3)
            time.sleep(5); b.shot("1284-started", "panel"); t.eq("Start: the server is", w.get("/api/status", sid=n)["state"], "running")
            t.ok("installed on the server", lambda v: any("ackpacks" in x for x in v) and not any("abric" in x for x in v), sorted(m.installed(w, n)))
            log = (HOME / "servers" / n / "server" / "logs" / "latest.log").read_text(encoding="utf-8", errors="replace")
            t.ok("its log", lambda v: "backpacks" in v[0].lower() and "Done (" in v[1], [next((x[-120:] for x in log.splitlines() if "backpacks" in x.lower()), ""), next((x[-60:] for x in log.splitlines() if 'For help, type' in x), "")])
            m.stop(w, n)
        t.unseen("the real game starting with Zoomify and joining the server (its files are set up; the game wasn't started)")
        t.done("t1284.py, 1284-*.png"); say(drop(w, n)) if "--keep" not in sys.argv else None
    finally: b.close(); fr.quit()
