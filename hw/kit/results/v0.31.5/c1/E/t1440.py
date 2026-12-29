"""1440: another server picked in a second tab while one is being set up."""
from elib import *
A, B = ("test-1413", "Test 1413"), ("test-1440", "Test 1440")
if __name__ == "__main__":
    t = Test(1440); w = kit.session(T); fr = Friend("t1440"); b = Browser()
    try:
        for sid, name in (A, B):
            fr.join(invite(w, sid)); fr.open(b)
            if sid == A[0]: fr.extra(b, "More mods", "Physics Mod")  # (58 MB: its setup takes a moment)
            r = fr.add(b); t.eq(f"{name} set up", r["ends"], [["Prism Launcher", "ready"]]); fr.quit()
        # (so that setting it up again takes a while: its mods are gone from the game's folder)
        shutil.rmtree(fr.game("test-1413") / "mods")
        url = fr.join(); b.js("await S.newPage('two')"); fr.open(b, url); fr.open(b, url, "two")
        one, two = fr.joined(b), fr.joined(b, "two"); t.eq("the two tabs list", [sorted(x[0] for x in one), sorted(x[0] for x in two)], [[A[1], B[1]]] * 2)
        fr.update(b, A[1])
        # as a person: press in the first tab, and Update for the other one in the second while the first is busy
        got = b.js("""await page.getByRole('button', {name: 'Add to my launchers'}).click();
            await page.waitForFunction(() => /Setting up Minecraft/.test(document.querySelector('#log').innerText));
            const q = S.pages.two; await q.locator('ul.list li', {has: q.locator('strong', {hasText: arg})}).first().getByRole('button', {name: 'Update'}).click();
            await q.locator('.notice.bad').waitFor(); const busy = await page.evaluate(() => setupRunning);
            await S.shot('1440-second-tab', q); return {said: await q.locator('.notice.bad').innerText(), busy, list: await q.$$eval('ul.list li strong', (x) => x.map((e) => e.innerText))}""", B[1])
        t.ok("the second tab says", lambda v: "already setting things up" in v.lower(), got["said"]); t.eq("while the first was still being set up", got["busy"], True)
        r = fr.add(b, press=False); t.eq("the first one's setup", r["ends"], [["Prism Launcher", "ready"]]); b.shot("1440-first-tab")
        kept = json.loads((fr.mc / "craft-conductor" / "invites.json").read_text(encoding="utf-8"))
        whose = {invite(w, s, True): n for s, n in (A, B)}; t.eq("invites.json: each name with its own server's invite", sorted([x["name"], whose.get(x["code"])] for x in kept), [[A[1], A[1]], [B[1], B[1]]])
        fr.back(b); st = fr.joined(b); t.eq("the list right after it", sorted(st), [[A[1], "up to date"], [B[1], "up to date"]]); b.shot("1440-list")
        fr.open(b, url, "two"); fr.joined(b, "two"); fr.update(b, B[1], "two"); head = b.text(".join-head h1", "two"); t.eq("Update in the second tab opens", head, B[1])
        t.done("t1440.py, 1440-*.png")
    finally: b.close(); fr.quit()
