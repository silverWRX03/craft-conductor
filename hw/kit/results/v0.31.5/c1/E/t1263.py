"""1263: a server's Friends page on a busy PC: how friends outside join shows at once, and that playit.gg runs."""
from elib import *
from prep import SERVERS
from t1269 import hog, load
PLAYIT = "https://github.com/playit-cloud/playit-agent/releases/download/v2.1.1/playit-windows-x86_64-signed.msi"


def programs(): return sorted(set(re.findall(r'"(playit[^"]*)"', subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace", creationflags=NW).stdout.lower())))


def playit_in():
    """Only on GitHub's computers: the real playit.gg program from its own release, without an account (no tunnel)."""
    import urllib.request
    f = BASE / "friends" / "playit.msi"; f.parent.mkdir(exist_ok=True); f.write_bytes(urllib.request.urlopen(PLAYIT, timeout=120).read())
    r = subprocess.run(["msiexec", "/i", str(f), "/qn", "/norestart"], creationflags=NW).returncode; subprocess.run(["sc", "start", "playitd"], capture_output=True, creationflags=NW); time.sleep(8)
    say("playit.gg installed:", r, programs(), [str(x) for x in Path(os.environ["ProgramFiles"]).glob("playit*/**/*.exe")])


def playit_stopped(t, b, sid):
    """Only on GitHub's computers: its service stopped, then its tray icon alone."""
    def page():
        time.sleep(11.5); x = b.js("""await page.evaluate((x) => { location.hash = x }, arg + '/dashboard'); await page.waitForTimeout(1500); await page.evaluate((x) => { location.hash = x }, arg + '/friends');
            await page.locator('.playit-setup li').first().waitFor(); await page.waitForTimeout(800); return page.locator('.playit-setup li').first().innerText()""", f"#s/{sid}"); return " ".join(x.split())
    no = lambda v: "isn't running" in v and "It's running on this computer" not in v
    subprocess.run(["sc", "stop", "playitd"], capture_output=True, creationflags=NW); time.sleep(4)
    for x in programs(): subprocess.run(["taskkill", "/F", "/IM", x], capture_output=True, creationflags=NW)
    t.eq("its service stopped, its programs running", programs(), []); t.ok("after 11 seconds the page says", no, page()); b.shot("1263-stopped")
    tray = next((x for x in Path(os.environ["ProgramFiles"]).glob("playit*/**/*tray*.exe")), None); p = subprocess.Popen([str(tray)]) if tray else None; time.sleep(4)
    t.ok("only its tray icon started, its programs running", lambda v: len(v) == 1 and "tray" in v[0], programs()); t.ok("after 11 seconds the page says, with the tray icon", no, page()); b.shot("1263-tray")
    if p: p.kill()


if __name__ == "__main__":
    if GH: playit_in()
    t = Test(1263); w = kit.session(T); b = Browser(); h = None
    sid = server(w, "Test 1440", **SERVERS["Test 1440"])
    try:
        t.ok("playit.gg's programs running on this PC", lambda v: "playitd.exe" in v or "playit.exe" in v, programs())
        w.post("/api/reach", {"way": "playit"}, sid=sid)
        b.panel(w, f"#s/{sid}/dashboard"); b.js("await page.waitForTimeout(3000)")
        h = hog(75); time.sleep(6); t.ok("CPU load, percent", lambda v: 85 <= v <= 100, load())
        took, said = [], []
        for n in range(4):  # (more than 10 seconds apart: what's known of playit.gg is kept for 10)
            r = b.js("""const t0 = Date.now(); await page.evaluate((x) => { location.hash = x }, arg + '/friends');
                await page.locator('[data-reach=playit][aria-pressed=true]').waitFor(); const a = Date.now() - t0;
                await page.locator('.playit-setup li').first().waitFor(); const c = Date.now() - t0; await S.shot('1263', page);
                const s = await page.locator('.playit-setup li').first().innerText(); await page.evaluate((x) => { location.hash = x }, arg + '/dashboard'); return [Math.round(a / 100) / 10, Math.round(c / 100) / 10, s];""", f"#s/{sid}")
            took.append(r[:2]); said.append(" ".join(r[2].split())); time.sleep(11.5)
        t.ok("seconds until the choice, and playit.gg's part, were there each time", lambda v: len(v) == 4 and all(max(x) <= 3 for x in v), took)
        t.ok("each time it says", lambda v: len(v) == 1 and "It's running on this computer" in v[0], sorted(set(said)))
        if GH: playit_stopped(t, b, sid)
        else: t.unseen("playit.gg stopped: it says so after 10 seconds, also with only its tray icon (needs the owner: it's their playit.gg)")
        t.done("t1263.py, 1263.png")
    finally:
        w.post("/api/reach", {"way": "home"}, sid=sid); b.close()
        if h: h.wait(100)
