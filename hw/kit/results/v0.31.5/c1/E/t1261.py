"""1261: a playit.gg address saved while the server is still starting: its whitelist goes on once it's up.
1351: a server name with colours, and the check of its playit.gg address. One start of one server for both.
The address of 1351 leads straight to this same server (localhost:<port>): the check is the real one, only playit.gg's relay isn't there."""
from elib import *
NAME = "Test 1261"
ADDRESS = "name-for-a-test.gl.joinmc.link"


def activity(b): return b.js("""const sw = page.locator('.console-view label', {hasText: 'Activity'}); if (await sw.count()) await sw.click(); return page.locator('.activity-log').innerText()""")


if __name__ == "__main__":
    w = kit.session(T); t = Test(1261); u = Test(1351); b = Browser(); sid = ""
    try:
        with slot("1261"):  # (one for making it, which starts Minecraft for a moment, and for its start)
            sid = server(w, NAME, loader="vanilla", minecraft="26.1.2"); props = HOME / "servers" / sid / "server" / "server.properties"
            s = props.read_text(encoding="utf-8")
            s = re.sub(r"(?m)^white-list=.*$", "white-list=false", re.sub(r"(?m)^motd=.*$", lambda _: "motd=\\u00A7aWeekend \\u00A7lServer", s)); props.write_text(s, encoding="utf-8"); time.sleep(3)
            t.eq("friends outside join by; whitelist", [w.get("/api/reach", sid=sid)["way"], w.get("/api/players", sid=sid)["whitelist_enabled"]], ["home", False])
            b.panel(w, f"#s/{sid}/dashboard"); b.js("await page.waitForTimeout(2500)")
            b.js("await page.getByRole('button', {name: 'Start', exact: true}).first().click()")
            for _ in range(60):
                st = w.get("/api/status", sid=sid)["state"]
                if st == "starting": break
                time.sleep(0.3)
            b.js("await page.evaluate((x) => { location.hash = x }, arg)", f"#s/{sid}/settings")
            b.js("""const f = page.getByPlaceholder('e.g. name.gl.joinmc.link (optional)'); await f.fill(arg);
                await page.getByRole('button', {name: 'Save settings'}).click()""", ADDRESS)
            time.sleep(0.7); t.eq("the server, right after Save on its Settings page", w.get("/api/status", sid=sid)["state"], "starting")
            t.note("the page said", b.js("return page.locator('#toasts .toast').allInnerTexts()"))
            t.eq("the address is saved", w.get("/api/settings", sid=sid).get("tunnel_address"), ADDRESS)
            m.wait("running", lambda: w.get("/api/status", sid=sid)["state"] == "running", 400, 2); time.sleep(8)
            b.js("await page.locator('#bell').click(); await page.waitForTimeout(800)"); b.shot("1261-bell")
            t.ok("the bell", lambda v: "whitelist" in v and "is now on" in v and "Weekend Server" in v, next((x for x in b.js("return page.locator('.bell-item .bell-text').allInnerTexts()") if "whitelist" in x.lower()), ""))
            b.js("await page.keyboard.press('Escape'); await page.evaluate((x) => { location.hash = x }, arg); await page.waitForTimeout(3000)", f"#s/{sid}/dashboard")
            a = activity(b); b.shot("1261-activity")
            t.ok("the server's Activity", lambda v: "whitelist" in v and "is now on" in v, next((x for x in a.split("\n") if "whitelist" in x.lower() and "now on" in x), a[-200:]))
            c = b.js("""await page.locator('.console-view label', {hasText: 'Console'}).click(); await page.waitForTimeout(800); return page.locator('.console:not(.activity-log)').first().innerText()"""); b.shot("1261-console")
            t.ok("the console", lambda v: any(re.search(r"whitelist on\b", x) for x in v), [x for x in c.split("\n") if "whitelist" in x.lower()])
            b.js("await page.evaluate((x) => { location.hash = x }, arg); await page.getByText('Whitelist is').first().waitFor(); await page.waitForTimeout(1000)", f"#s/{sid}/players"); b.shot("1261-players")
            t.ok("the Players page", lambda v: "Whitelist is on" in v, " ".join(b.js("return page.getByText('Whitelist is').first().innerText()").split()))
            t.ok("server.properties", lambda v: v == ["white-list=true"], re.findall(r"(?m)^white-list=.*$", props.read_text(encoding="utf-8")))

            # ------------------------------------------------ 1351
            port = re.search(r"(?m)^server-port=(\d+)", props.read_text(encoding="utf-8")).group(1)
            u.eq("the name in server.properties", re.sub(r"\\u([0-9a-fA-F]{4})", lambda y: chr(int(y.group(1), 16)), re.search(r"(?m)^motd=(.*)$", props.read_text(encoding="utf-8")).group(1)), "§aWeekend §lServer")
            b.js("await page.evaluate((x) => { location.hash = x }, arg); await page.waitForTimeout(3000)", f"#s/{sid}/friends")
            b.js("await page.locator('[data-reach=playit]').first().click(); await page.waitForTimeout(3000)"); b.shot("1351-playit", full=True)
            f = b.js("""const f = page.getByLabel('playit.gg address').first(); await f.fill(arg); await f.locator('xpath=..').getByRole('button', {name: 'Save'}).click(); await page.waitForTimeout(6000);
                return page.locator('#toasts .toast').allInnerTexts()""", "localhost:" + port)
            u.note("saved on the Friends page", f)
            b.js("await page.evaluate((x) => { location.hash = x }, arg); await page.waitForTimeout(4000)", f"#s/{sid}/dashboard")
            u.ok("the Dashboard's card playit.gg tunnel", lambda v: "friends can join through playit.gg" in v.lower() and "localhost" in v, " / ".join(b.js("return page.locator('.card', {has: page.locator('h3', {hasText: 'playit.gg tunnel'})}).first().innerText()").split("\n")))
            b.js("await page.getByRole('button', {name: /Check my setup/}).click(); await page.locator('#doctor .doctor-item').first().waitFor({timeout: 120000}); await page.waitForTimeout(500)")
            b.shot("1351-check"); rows = b.js("return page.locator('#doctor .doctor-item').allInnerTexts()")
            u.ok("Check my setup", lambda v: "friends can join through playit.gg" in v.lower(), next((" / ".join(y.split("\n")) for y in rows if "playit" in y.lower()), ""))
            u.unseen("a real playit.gg tunnel (the address leads straight to this server's own port instead)")
            m.stop(w, sid)
        t.done("t1261.py, 1261-*.png"); u.done("t1261.py, 1351-*.png")
    finally:
        b.close()
        if sid:
            if w.get("/api/status", sid=sid)["state"] != "stopped": m.stop(w, sid)
            if "--keep" not in sys.argv: say(drop(w, sid))
