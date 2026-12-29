"""1438: the friend's setup fails while the game is open; after closing it the same page's button works. The open game is a stand-in
(real Java that holds the mods open); the server's part and the page are real."""
from elib import *
SID, NAME = "test-1413", "Test 1413"


def mod(w, add, slug, update=True):
    pid = modrinth(f"/project/{slug}")["id"]
    r = w.post("/api/mods/add-many", {"mods": [{"source": "modrinth", "id": pid, "name": slug}]}, sid=SID) if add else w.post("/api/mods/remove", {"source": "modrinth", "id": slug if any(x["id"] == slug for x in w.get("/api/mods", sid=SID)["configured"]) else pid}, sid=SID)
    say("  ", "added" if add else "removed", slug, {k: r.get(k) for k in ("added", "skipped", "message")})
    if update: update_server(w, SID)


def button(b): return b.js("return page.getByRole('button', {name: 'Add to my launchers'}).isEnabled()")


if __name__ == "__main__":
    t = Test(1438); w = kit.session(T); fr = Friend("t1438")
    if any("architectury" in str(x).lower() for x in w.get("/api/mods", sid=SID)["configured"]): mod(w, False, "architectury-api", False)
    old = hold(w, SID, "balm", 1); had = {x["filename"] for x in w.get("/api/mods", sid=SID)["installed"]}
    b = Browser()
    try:
        fr.join(invite(w, SID)); fr.open(b); fr.tick(b, "prism"); r = fr.add(b)
        t.eq("set up", r["ends"], [["Prism Launcher", "ready"]])
        game = fr.game(list(fr.slugs().values())[0]); java = Game(game)
        try:
            # as the test says: a mod is added, and the server updates (which also brings the newer build of another mod)
            mod(w, True, "architectury-api", False); new = hold(w, SID, "balm", 0)
            fr.back(b); t.ok("the list says changed", lambda v: v[0][1].startswith("changed"), fr.joined(b)); fr.update(b, NAME)
            t.eq("ticked", fr.ticked(b), ["prism"])
            r = fr.add(b); b.shot("1438-open"); 
            t.ok("with the game open: failed, and to close Minecraft", lambda v: v[0][1] == "failed" and "close Minecraft" in v[0][2], r["results"])
            t.eq("the button can be pressed again", button(b), True)
        finally: java.close()
        b.js("await page.getByRole('button', {name: 'Add to my launchers'}).click()")
        end = time.time() + 20; gone = False
        while time.time() < end and not gone:
            gone = "failed" not in b.js("return page.$eval('#results', (e) => e.innerText)"); time.sleep(0.05)
        t.eq("pressed again on the same page: the old result went away", gone, True)
        r = fr.add(b, press=False); b.shot("1438-closed")
        t.eq("it ends with", r["ends"], [["Prism Launcher", "ready"]])
        t.ok(f"its mods: {new} instead of {old}, and the added one", lambda v: new in v and old not in v and any("architectury" in x for x in v) and len(v) == len(had) + 1, jars(game))
        # only a mod added, nothing replaced: does it need the game closed?
        mod(w, False, "architectury-api"); fr.back(b); fr.joined(b); fr.update(b, NAME); fr.add(b); java = Game(game)
        try:
            mod(w, True, "architectury-api"); fr.back(b); fr.joined(b); fr.update(b, NAME); r = fr.add(b)
            t.note("With only a mod added and none replaced, Update with the game open", r["results"])
        finally: java.close()
        mod(w, False, "architectury-api")
        t.unseen("the real game open in the real Prism (stand-in: real Java that holds the mods open)")
        t.done("t1438.py, 1438-*.png")
    finally: b.close(); fr.quit()
