"""1440: another server picked in a second tab while one is being set up."""
from elib import *
import socket, threading
PORTP, RATE = 25796, 3_000_000  # bytes a second


def slow_line():
    """The friend's internet line, as slow as one at home (GitHub's is so fast that the first setup was over before the second tab was pressed):
    a proxy on this computer that only the friend's program uses. It passes everything on unread and unchanged."""
    lock, sent = threading.Lock(), [0]
    def pump(a, b, slow):
        try:
            while d := a.recv(65536):
                if slow:
                    with lock: sent[0] += len(d); time.sleep(len(d) / RATE)
                b.sendall(d)
        except OSError: pass
        finally:
            for x in (a, b):
                with contextlib.suppress(OSError): x.shutdown(socket.SHUT_RDWR)
    def one(c):
        try:
            head = b""
            while b"\r\n\r\n" not in head:
                d = c.recv(4096)
                if not d: return
                head += d
            host, port = head.split()[1].decode().rsplit(":", 1); o = socket.create_connection((host.strip("[]"), int(port)), 20); o.settimeout(None)
            c.sendall(b"HTTP/1.1 200 OK\r\n\r\n"); threading.Thread(target=pump, args=(c, o, False), daemon=True).start(); pump(o, c, True)
        except (OSError, ValueError, IndexError): c.close()
    s = socket.create_server(("127.0.0.1", PORTP))
    def serve():
        while True: threading.Thread(target=one, args=(s.accept()[0],), daemon=True).start()
    threading.Thread(target=serve, daemon=True).start(); return sent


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
        for x in [x for x in fr.dir.rglob("*.jar") if "physics" in x.name.lower()]: x.unlink()  # (nor kept anywhere else)
        sent = slow_line(); fr.more_env = {"HTTPS_PROXY": f"http://127.0.0.1:{PORTP}"}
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
        t.ok("MB that came over the friend's slowed-down line (3 MB a second)", lambda v: 10 < v < 1000, round(sent[0] / 1e6))
        kept = json.loads((fr.mc / "craft-conductor" / "invites.json").read_text(encoding="utf-8"))
        whose = {invite(w, s, True): n for s, n in (A, B)}; t.eq("invites.json: each name with its own server's invite", sorted([x["name"], whose.get(x["code"])] for x in kept), [[A[1], A[1]], [B[1], B[1]]])
        fr.back(b); st = fr.joined(b); t.eq("the list right after it", sorted(st), [[A[1], "up to date"], [B[1], "up to date"]]); b.shot("1440-list")
        fr.open(b, url, "two"); fr.joined(b, "two"); fr.update(b, B[1], "two"); head = b.text(".join-head h1", "two"); t.eq("Update in the second tab opens", head, B[1])
        t.done("t1440.py, 1440-*.png")
    finally: b.close(); fr.quit()
