"""1444 (#807): the server gets a new name while a friend has its invite open. The page has it at once, and so has a game set up from it.
Two sentences follow the test's own words: "in Settings" (that page has no field for the name, so motd is changed in
server.properties) and "load the invite page again" (the page only loaded again, F5, has to have the new name too)."""
from urllib.parse import unquote
from elib import *
from prep import SERVERS
OLD, NEW = "Test 1444", "Otter Bay 1444"


def words():
    """The test's text as corrected in dfe0ad59 (12-28), after 0.31.5's own catalog.json, which still says "motd in Settings" and "load the invite page again"."""
    return "change the server's name (stop it, and change motd in the server.properties file in its server folder) and open the same link again: the new name is there at once"


if __name__ == "__main__":
    t = Test(1444); w = kit.session(T); fr = Friend("t1444"); b = Browser(); sid = ""; said = words()
    def seen(): fr.open(b); return [b.text(".join-head h1"), round(time.time() - t0)]
    def new(v): return v[0] == NEW and v[1] <= 90  # (before the fix the old name stayed for 300 seconds)
    try:
        sid = server(w, OLD, **SERVERS["Test 1440"]); no_trial_start(sid)
        # the owner looks for the name on the Settings page
        b.panel(w, f"#s/{sid}/settings")
        there, labels = b.js("""await page.locator('#main form.card h3').first().waitFor(); await page.waitForTimeout(1500);
            return page.$$eval('#main form.card input, #main form.card select', (x) => [x.map((e) => e.value), x.map((e) => (e.closest('label') || e).innerText).filter((s) => /name/i.test(s))])""")
        t.note("Settings: how many fields, whether one holds the server's name, and those with \"name\" in their words", [len(there), OLD in there, labels])
        if OLD in there: t.unseen("the name changed on the Settings page: it has a field for it now, and this script doesn't use it yet")
        elif "in Settings" in said: t.unseen("the name changed on the Settings page: it has no field for it, so motd was changed in server.properties")
        # a friend has the invite open, the name changes, and the invite is loaded again: the page (F5), the link with their program open, and with it closed
        t.eq("the server is", w.get("/api/status", sid=sid)["state"], "stopped")
        link = invite(w, sid); fr.join(link); fr.open(b); t.eq("the invite opened: its page shows", b.text(".join-head h1"), OLD)
        rename(w, sid, NEW, renew=False); t0 = time.time(); what = "the name there, and seconds after the panel had the new one"
        if "load the invite page again" in said: t.ok(f"the page loaded again (F5): {what}", new, seen())
        else: t.note(f"the page loaded again (F5): {what}", seen())
        mine = fr.pid; fr.join(link); fr.pid = mine; t.ok(f"the link opened again, the friend's program still open: {what}", new, seen()); b.shot("1444-page")
        fr.quit(); fr.join(link); t.ok(f"the friend's program closed, and the link opened again: {what}", new, seen())
        # the page that the link itself opens in a browser reads the name in the link, after the # (which a browser never sends)
        now = invite(w, sid); t.eq("the name in the link that the panel gives now", unquote(now.rsplit("/", 1)[1]), NEW)
        titles = [b.js("""await page.goto(arg[0]); await page.evaluate((x) => { location.hash = x; }, arg[1]); await page.locator('h1', {hasText: 'invited'}).waitFor();
            return page.locator('h1').first().innerText()""", x.split("#", 1)) for x in (link, now)]
        t.eq("the page on the web, with that link", titles[1], f"You're invited to play on {NEW}"); t.note("the page on the web, with the link sent before", titles[0])
        fr.open(b); r = fr.add(b); b.shot("1444"); t.eq("a friend's game set up from the invite", r["ends"], [["Prism Launcher", "ready"]])
        slug = list(fr.slugs().values())[0]; c = ini(fr.instance(slug) / "instance.cfg")
        t.eq("the instance's name, read as Prism does", c.get("name", c.get("General/name")), NEW)
        t.eq("the names in its server list, read with Java's readUTF", [x[0] for x in servers_dat(fr.game(slug) / "servers.dat")], [NEW])
        fr.back(b); t.eq("Servers you've joined", [x[0] for x in fr.joined(b)], [NEW])
        t.done("t1444.py, 1444-page.png, 1444.png")
    finally:
        b.close(); fr.quit()
        if sid and "--keep" not in sys.argv: say(drop(w, sid))
