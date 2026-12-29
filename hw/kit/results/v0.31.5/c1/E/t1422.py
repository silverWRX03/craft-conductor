"""1422: servers with an emoji in their names in the game's Multiplayer list. The list is read and written with Java's own
readUTF/writeUTF, as Minecraft does."""
from elib import *
OTHER, ONE, TWO = "Pirates 🏴‍☠️ Bay 🌊", "Castle 🏰", "Dragon 🐉 Keep"
def names(dat): return sorted(x[0] for x in servers_dat(dat))


if __name__ == "__main__":
    t = Test(1422); w = kit.session(T); fr = Friend("t1422"); b = Browser()
    sid = "test-1440"; old = next(x["name"] for x in w.get("/api/hub")["servers"] if x["id"] == sid)
    try:
        # issue 807: somebody has the invite page open, the server gets its new name, the page is opened again within a few seconds
        link = invite(w, sid); fr.join(link); fr.open(b); t.eq("the invite page before", b.text(".join-head h1"), old); fr.quit()
        rename(w, sid, ONE, renew=False); t0 = time.time(); fr.join(link); fr.open(b); s = round(time.time() - t0)
        t.ok("issue 807: renamed, the invite page opened again: its name, and seconds after the panel had the new one", lambda v: v[0] == ONE and v[1] <= 15, [b.text(".join-head h1"), s]); fr.quit()
        rename(w, sid, ONE)
        # the friend's game folder is there already, with a server of their own in its list: set up, then the list as the game writes it
        fr.join(link); fr.open(b); t.eq("the friend's page shows the name", b.text(".join-head h1"), ONE)
        r = fr.add(b); slug = list(fr.slugs().values())[0]; dat = fr.game(slug) / "servers.dat"
        t.eq("set up", r["ends"], [["Prism Launcher", "ready"]])
        dat.unlink(); servers_dat(dat, OTHER, "198.51.100.7"); t.eq("the list as the game wrote it (Java's writeUTF)", names(dat), [OTHER])
        fr.back(b); fr.joined(b); fr.update(b, ONE); r = fr.add(b); t.eq("set up with that list, read with Java's readUTF", names(dat), sorted([OTHER, ONE]))
        c = ini(fr.instance(slug) / "instance.cfg"); t.eq("the instance's name, read as Prism does", c.get("name", c.get("General/name")), ONE)
        rename(w, sid, TWO); fr.back(b); fr.joined(b); fr.update(b, ONE); r = fr.add(b)
        t.eq("the server renamed, set up once more", r["ends"], [["Prism Launcher", "ready"]])
        # (a server keeps the name it got first on a friend's computer, joinui.name_here: #306, #355)
        t.eq("the names in the list", names(dat), sorted([OTHER, ONE]))
        # the same as somebody who no longer has it under Servers you've joined: now it comes under its new name
        fr.quit(); (fr.mc / "craft-conductor" / "invites.json").unlink(); fr.join(link); fr.open(b)
        t.eq("opened from the invite again: the page shows", b.text(".join-head h1"), TWO); r = fr.add(b); b.shot("1422")
        t.eq("set up under the other name", r["ends"], [["Prism Launcher", "ready"]])
        dats = sorted(fr.prism.rglob("servers.dat")); t.eq("lists there, and the names in it", [len(dats), names(dats[0])], [1, sorted([OTHER, TWO])])
        t.unseen("the real game's Multiplayer screen (its list read with Java's own readUTF, which refuses a wrong name)")
        t.done("t1422.py, 1422.png")
    finally: rename(w, sid, old); b.close(); fr.quit()
