"""1275: a running program with a letter like ü in its name: the Friends page and Uninstall still read the list of programs."""
from elib import *
from prep import SERVERS
WHO = "Ádám Žižka"


def stand_in(d):
    """A program called tailscale, first on the panel's PATH, that answers as Tailscale does (UTF-8) for a network with such a name in it."""
    d.mkdir(parents=True, exist_ok=True)
    (d / "ts.py").write_text("import json, sys, os\nopen(os.path.join(os.path.dirname(__file__), 'asked.log'), 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
                             "a = {'BackendState': 'Running', 'Self': {'DNSName': 'example-pc.example.ts.net.', 'HostName': 'example-pc'}, 'User': {'1': {'DisplayName': " + repr(WHO) + "}}} if sys.argv[1] == 'status' else {}\n"
                             "sys.stdout.buffer.write(json.dumps(a, ensure_ascii=False).encode('utf-8'))\n", encoding="utf-8")
    (d / "tailscale.cmd").write_text(f'@"{sys.executable}" "%~dp0ts.py" %*\n', encoding="ascii")


if __name__ == "__main__":
    t = Test(1275); d = BASE / "friends" / "t1275"; d.mkdir(parents=True, exist_ok=True); stand_in(d / "ts"); (d / "ts" / "asked.log").unlink(missing_ok=True)
    kit.down(T); path = os.environ["PATH"]; os.environ["PATH"] = str(d / "ts") + ";" + path; kit.up(T); os.environ["PATH"] = path
    w = kit.session(T); b = Browser(); p = None
    sid = server(w, "Test 1440", **SERVERS["Test 1440"])
    try:
        runs_here = "playitd" in subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace", creationflags=NW).stdout.lower()
        shutil.copy2(r"C:\Windows\System32\cmd.exe", d / "Müller.exe")
        p = subprocess.Popen([str(d / "Müller.exe"), "/Q", "/K"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NW, cwd=d)
        time.sleep(11)  # (what's known of the running programs is kept for 10 seconds)

        def runs(): return subprocess.run(["powershell.exe", "-NoProfile", "-Command", f"[Console]::OutputEncoding = [Text.Encoding]::UTF8; (Get-Process -Id {p.pid}).ProcessName"], capture_output=True, creationflags=NW).stdout.decode("utf-8").strip()
        t.eq("running", runs(), "Müller")
        b.panel(w, f"#s/{sid}/friends"); b.js("await page.locator('[data-reach=playit]').first().click(); await page.locator('.playit-setup li').first().waitFor(); await page.waitForTimeout(1500)"); b.shot("1275-friends", full=True)
        x = b.js("return page.locator('.card', {has: page.locator('[data-reach=playit]')}).first().innerText()")
        t.ok("the Friends page, playit.gg chosen", lambda v: "Get playit.gg's program." in v and ("It's running on this computer" in v) == runs_here and "error" not in v.lower(), " ".join(x[x.index("Get playit"):].split())[:200] if "Get playit" in x else x[:200])
        t.eq("errors on the page (red notices, messages)", b.js("return [await page.locator('.notice.bad:visible, .bad-text:visible').allInnerTexts(), await page.locator('#toasts .toast.bad').allInnerTexts(), S.errors].flat()"), [])
        b.js("""await page.getByText('Craft Conductor settings').first().click(); await page.waitForTimeout(1500); await page.getByText('About & updates').first().click(); await page.waitForTimeout(1500);
            await page.getByRole('button', {name: 'Uninstall Craft Conductor…'}).click(); await page.waitForFunction(() => { const u = document.querySelector('#uninstall'); return u && u.querySelectorAll('li').length > 3; }, null, {timeout: 60000}); await page.waitForTimeout(800)""")
        b.shot("1275-uninstall"); x = b.js("return page.locator('#uninstall').innerText()")
        t.ok("Uninstall lists its parts", lambda v: {"The program", "Settings and state", "Servers and worlds", "Invite link handler"} <= set(v), b.js("return page.$$eval('#uninstall li', (x) => x.map((e) => e.innerText.split('\\n')[0].trim().slice(0, 60)))"))
        t.eq("errors in it", b.js("return page.locator('#uninstall .notice.bad:visible, #uninstall .bad-text:visible').allInnerTexts()"), [])
        t.eq("the program still runs", runs(), "Müller")
        b.js("await page.locator('#uninstall').getByRole('button', {name: 'Cancel'}).click(); await page.waitForTimeout(500)")
        t.eq("Cancel: the window is", b.js("return page.locator('#uninstall').count()"), 0)
        b.js("""await page.getByText('Craft Conductor settings').first().click(); await page.waitForTimeout(1500); await page.getByText('Connections', {exact: true}).first().click(); await page.getByRole('button', {name: 'Check for Tailscale'}).first().click(); await page.waitForTimeout(5000)"""); b.shot("1275-tailscale", full=True)
        x = " ".join(b.js("return page.locator('body').innerText()").split()); i = x.find("Tailscale is on (") if "Tailscale is on (" in x else x.find("Tailscale is")
        t.ok("Connections, Phone app, with a stand-in for Tailscale that answers with such a name", lambda v: v.startswith("Tailscale is on (example-pc.example.ts.net)"), x[i:i + 120] if i >= 0 else x[:300])
        t.ok("the stand-in was asked", lambda v: "status --json" in v, sorted(set((d / "ts" / "asked.log").read_text().split("\n"))))
        t.unseen("a real Tailscale (needs a Tailscale network with somebody whose name has such a letter)")
        t.done("t1275.py, 1275-*.png")
    finally:
        w.post("/api/reach", {"way": "home"}, sid=sid); b.close()
        if p:
            p.stdin.close(); p.wait(20)
        kit.down(T); kit.up(T)
