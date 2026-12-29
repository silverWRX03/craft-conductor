"""1269: a friend's invite on a busy PC, and the page's address in four more tabs quickly after each other."""
from elib import *
from prep import SERVERS


def hog(seconds, n=os.cpu_count()):
    """Every core busy for a moment, below normal priority (tools/hog.py)."""
    return subprocess.Popen([sys.executable, str(TOOLS / "hog.py"), str(n), str(seconds)], creationflags=NW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def load():
    r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average"], capture_output=True, text=True, creationflags=NW)
    return round(float(r.stdout.strip().replace(",", ".") or 0))


if __name__ == "__main__":
    t = Test(1269); w = kit.session(T); fr = Friend("t1269", official=True); b = Browser(); h = None
    try:
        sid = server(w, "Test 1413", **SERVERS["Test 1413"]); link = invite(w, sid)
        h = hog(45); time.sleep(6); t.ok("CPU load, percent", lambda v: 85 <= v <= 100, load())
        t0 = time.time(); fr.join(link); t.note("seconds until the friend's page opened", round(time.time() - t0, 1))
        r = b.js("""const names = ['main', 'two', 'three', 'four', 'five']; for (const n of names.slice(1)) await S.newPage(n);
            const one = async (n, i) => { const p = S.pages[n]; await page.waitForTimeout(300 * i); const t0 = Date.now(); await p.goto(arg, {waitUntil: 'commit'});
                await p.waitForFunction(() => document.querySelector('#join .join-head h1') && document.querySelector('input[name=launcher]'), null, {timeout: 60000});
                return [Math.round((Date.now() - t0) / 100) / 10, await p.locator('#join .join-head h1').innerText(), await p.$$eval('.launcher.choice', (x) => x.map((e) => e.querySelector('strong').innerText + ': ' + e.querySelector('.tag').innerText.toLowerCase())), /Loading the server/.test(await p.locator('#join').innerText())]; };
            const all = await Promise.all(names.map(one)); await S.shot('1269', S.pages.five); return all;""", fr.url())
        t.ok("seconds until each of the five tabs showed the server and the launchers", lambda v: len(v) == 5 and max(v) < 8, [x[0] for x in r])
        t.eq("the server in each", [x[1] for x in r], ["Test 1413"] * 5)
        t.ok("the launchers in each", lambda v: all(x == ["Minecraft Launcher: found", "Prism Launcher: found", "Modrinth App: not found", "CurseForge: not found"] for x in v), [x[2] for x in r])
        t.eq("still at Loading the server's details", [x[3] for x in r], [False] * 5)
        t.note("CPU load right after, percent", load())
        t.done("t1269.py, 1269.png")
    finally:
        b.close(); fr.quit()
        if h: h.wait(60)
