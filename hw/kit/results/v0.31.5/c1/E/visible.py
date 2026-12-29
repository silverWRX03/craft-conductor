"""For the main agent: a friend's Prism folder with the instances that only the real, visible Prism and Minecraft can show.
python visible.py  makes friends\\visible (nothing is opened) and prints what to start and what to look at. The panel must run; the
servers of the tests are made when they aren't there. python visible.py servers  starts/stops nothing: it only prints their states."""
from elib import *
from prep import SERVERS, FUN
import base64
invite0 = invite


def invite(w, sid):
    """The server's invite with this PC's own address (127.0.0.1): the servers here listen on nothing else (brief, 12:53), and the game must join."""
    code = invite0(w, sid, code=True).removeprefix("craft-conductor-"); parts = base64.urlsafe_b64decode(code + "=" * (-len(code) % 4)).decode().split("|")
    return "craft-conductor-" + base64.urlsafe_b64encode("|".join(["127.0.0.1", *parts[1:]]).encode()).decode().rstrip("=")
if __name__ == "__main__":
    w = kit.session(T); fr = Friend("visible", official=True); b = Browser()
    try:
        ids = {n: server(w, n, **SERVERS[n]) for n in ("Test 1413", "Test 1440", FUN, "Test 1284")}
        for s in ids.values(): no_trial_start(s)
        fr.join(invite(w, ids["Test 1284"])); fr.open(b); fr.extra(b, "More mods", "Zoomify"); say("1284", fr.add(b)["ends"]); fr.quit()
        fr.join(invite(w, ids[FUN])); fr.open(b); say("1350", fr.add(b)["ends"]); fr.quit()
        old = hold(w, ids["Test 1413"], "balm", 1); fr.join(invite(w, ids["Test 1413"])); fr.open(b); b.js("await page.locator('select[name=memory]').selectOption('6')"); say("1413, 1414, 1415, 1438", fr.add(b)["ends"]); fr.quit()
        new = hold(w, ids["Test 1413"], "balm", 0)
        rename(w, ids["Test 1440"], "Castle 🏰"); fr.join(invite(w, ids["Test 1440"])); fr.open(b); say("1422", fr.add(b)["ends"])
        dat = next(p for p in fr.prism.rglob("servers.dat") if any(x[0] == "Castle 🏰" for x in servers_dat(p))); servers_dat(dat, "Pirates 🏴‍☠️ Bay 🌊", "198.51.100.7")
        fr.back(b); fr.joined(b); fr.update(b, "Castle 🏰"); say("1422 again", fr.add(b)["ends"], servers_dat(dat)); fr.quit()
        # 1412 and 1285: a pack, a shader and a mod of their own, the server moves to 26.3, Continue, the pack switched on again
        N, PACKS = "Test 1412", ("Detailed Animations", "Enchant Icons"); sid = server(w, N, **SERVERS[N]); no_trial_start(sid); fr.join(invite(w, sid)); fr.open(b)
        [fr.extra(b, "Resource packs", x) for x in PACKS]; fr.extra(b, "Shaders", "Mini Shaders"); fr.extra(b, "More mods", "Cave Dust"); say("1412, 1285 on 26.1.2", fr.add(b)["ends"])
        update_server(w, sid, "26.3"); fr.back(b); fr.joined(b); fr.update(b, N); r = fr.add(b); say("  asked:", r["asked"][:200]); fr.answer(b, "Continue"); say("Continue", fr.add(b, press=False)["ends"])
        fr.back(b); fr.joined(b); fr.update(b, N); [b.js("await page.locator('#extras-list li', {has: page.locator('strong', {hasText: arg})}).first().locator('input[type=checkbox]').click(); await page.waitForTimeout(1500)", x) for x in PACKS]
        say("the packs on again", fr.add(b)["ends"])
    finally: b.close(); fr.quit(); rename(w, ids["Test 1440"], "Test 1440")
    print(f"""
Prism with this friend's folder (its own data, not the owner's): prismlauncher.exe --dir "{fr.prism}"
  instances: {', '.join(sorted(p.name for p in (fr.prism / 'instances').iterdir()))}
  one straight away: add  --launch craft-conductor-test-1413
It has no account: whoever starts it signs in there, or it's left at the launcher's window.""")
