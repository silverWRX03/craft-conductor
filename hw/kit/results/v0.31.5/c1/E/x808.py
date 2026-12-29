"""Issue 808 on the fixed build: a mod taken off the server and out of the friends' mods leaves the open Manage Mods list at once."""
from elib import *
from prep import SERVERS
F, MOD, ID = "Test 1284", "AppleSkin", "EsAfCjCV"
if __name__ == "__main__":
    t = Test(808); w = kit.session(T); b = Browser(); had = []
    try:
        sid = server(w, F, **SERVERS[F]); no_trial_start(sid)
        def rows(): return b.js("return page.evaluate(() => [...document.querySelectorAll('.mod-manager-row')].map((r) => r.innerText.replace(/\\s+/g, ' ').slice(0, 60)))")
        had = w.get("/api/mods", sid=sid)["players_mods"]
        b.panel(w, f"#s/{sid}/mods"); b.js("await page.getByRole('button', {name: /Download mods/}).click(); await page.locator('.browse-results .result').first().waitFor({timeout: 150000})")
        b.js("""await page.locator('input[type=search]:visible').first().fill(arg); const row = page.locator('.browse-results .result', {has: page.locator('.name', {hasText: arg})}).first(); await row.waitFor({timeout: 150000});
            await page.waitForTimeout(3000); await page.locator('.browse-results .result', {has: page.locator('.name', {hasText: arg})}).first().locator('input[type=checkbox]').check(); await page.waitForTimeout(3000);
            await page.locator('.browse-footer:visible').first().getByRole('button', {name: /^Add selected/}).click(); await page.waitForTimeout(6000)""", MOD)
        m.idle(w, sid, 300); d = w.get("/api/mods", sid=sid)
        say("  friends' mods:", d["players_mods"]); ID = next((x for x in d["players_mods"] if x.lower() in ("appleskin", "esafcjcv")), "none")
        t.eq("added: on the server's list, and in the friends' mods", [MOD in [x["name"] for x in d["configured"]], ID in d["players_mods"]], [True, True])
        b.panel(w, f"#s/{sid}/mods"); b.js("await page.getByRole('button', {name: /^Manage Mods/}).first().click(); await page.locator('.mod-manager-drawer').waitFor(); await page.waitForTimeout(1500)")
        t.ok("Manage Mods has its row", lambda v: any(MOD in x for x in v), rows()); b.shot("808-before")
        asked = b.js("""const box = page.locator('.modal-backdrop').last(), said = [];
            await page.locator('.mod-manager-row', {hasText: arg}).first().locator('button.danger', {hasText: 'Remove'}).click();
            for (let i = 0; i < 2 && await box.waitFor({timeout: 15000}).then(() => true, () => false); i++) { said.push(await box.innerText()); await box.locator('button').first().click(); await page.waitForTimeout(700); }
            await page.waitForTimeout(3000); return said""", MOD)
        t.ok("the second question", lambda v: len(v) == 2 and "is also in your friends' mods" in v[1], asked); b.shot("808-after")
        t.ok("3 seconds later, the page not loaded again: the rows", lambda v: len(v) > 0 and not any(MOD in x for x in v) and any("abric" in x for x in v), rows())
        m.idle(w, sid, 300); d = w.get("/api/mods", sid=sid); t.eq("the server's list and the friends' mods", [MOD in [x["name"] for x in d["configured"]], ID in d["players_mods"]], [False, False])
        t.done("x808.py, 808-*.png")
    finally:
        b.close(); d = w.get("/api/mods", sid=sid)
        for x in d["configured"]:
            if x["name"] == MOD: w.post("/api/mods/remove", {"source": x["key"].split(":")[0], "id": x["id"]}, sid=sid); m.idle(w, sid, 300)
        if d["players_mods"] != had: w.post("/api/client", {"mods": had, "was": d["players_mods"]}, sid=sid)
