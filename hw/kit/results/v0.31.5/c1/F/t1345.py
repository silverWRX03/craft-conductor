"""1345: what an invited person reads in a phone notification, against what the owner reads. Real push, a real server whose Java is ended by force."""
from flib import *
quiet(75, 400); t = Test(1345); w = kit.session(T); no_devices(w); d = Devices(); sid = "test-1410"; OTHER = "Secret other 1345"; ME, V = "t1345-owner", "t1345-viewer"
LEAK = {"an address": r"\b\d{1,3}(\.\d{1,3}){3}\b|\[address hidden\]", "a folder": r"[A-Za-z]:[\\/]|\\\\|\[(server )?folder( hidden)?\]|~[\\/]", "a console line": r"\[\d\d:\d\d:\d\d\]|/(INFO|WARN|ERROR)\]|Exception|\bat java\.|Server thread"}
def leaks(text): return [k for k, p in LEAK.items() if re.search(p, text)]
def both(words, viewer):
    """What the two devices got with these words (the viewer's waited for only when it should come)."""
    a = d.wait_for(ME, words, 60); b = d.wait_for(V, words, 30) if viewer else (time.sleep(8), [x for x in d.got(V) if words.lower() in " ".join(x).lower()])[1]; return a, b
def java_pid(port):
    """The Java that listens on my port, only when it's a child of my own panel."""
    r = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, creationflags=NW).stdout
    p = next(int(x.split()[-1]) for x in r.splitlines() if "LISTENING" in x and x.split()[1] == f"127.0.0.1:{port}")
    q = subprocess.run(["powershell", "-NoProfile", "-Command", f"$p = Get-CimInstance Win32_Process -Filter 'ProcessId={p}'; $p.Name; $p.CommandLine; $p.ExecutablePath"], capture_output=True, text=True, creationflags=NW).stdout
    if "java" not in q.lower() or "v0.31.5-win11-f" not in q: raise RuntimeError("not my Java: " + q[:300])
    return p
def props(s, **v):
    f = HOME / "servers" / s / "server" / "server.properties"; x = f.read_text(encoding="utf-8")
    for k, y in v.items(): x = re.sub(rf"(?m)^{k.replace('_', '-')}=.*$", f"{k.replace('_', '-')}={y}", x)
    f.write_text(x, encoding="utf-8"); time.sleep(3)
other = server(w, OTHER, minecraft="26.1.2")
try:
    with network(w, "1345: an invite link for a person") as r: vic = invite_person(w, r, "Vic 1345", "vic1345", {sid: caps(w, "Viewer")})
    d.open(ME, fresh=True); d.goto(ME); d.signin(ME, password()); d.settings(ME, d.NOTIFY); d.turn_on(ME)
    d.open(V, phone=True, fresh=True); d.goto(V); d.signin(V, secret("vic1345"), "vic1345"); d.settings(V, d.NOTIFY); d.turn_on(V)
    t.eq("whose devices have notifications on", sorted(x[1].split(":")[0] for x in push_list(w)), ["owner", "user"])
    with slot("1345"):
        m.start(w, sid); d.clear(ME, V); ask_to_join(sid, "pal1345a"); a, b = both("pal1345a", False)
        t.eq("a friend asks to join: how many messages the owner and the Viewer got", [len(a), len(b)], [1, 0]); t.note("the owner's", a)
        d.clear(ME, V); p = java_pid(25820); subprocess.run(["taskkill", "/F", "/PID", str(p)], capture_output=True, creationflags=NW); say(f"  Java {p} ended by force")
        a, b = both("Test 1410", True); t.ok("its Java ended by force: the owner's message", lambda v: len(v) >= 1 and re.search("crashed|stopped unexpectedly", " ".join(v[0])), a)
        t.ok("the Viewer's message says the server crashed", lambda v: len(v) >= 1 and re.search("crashed|stopped unexpectedly", " ".join(v[0])), b); t.eq("what it gives away", leaks(json.dumps(b, ensure_ascii=False)), [])
        # (Craft Conductor starts it again by itself a few seconds later: wait for that before going on)
        end = time.time() + 180
        while (s := w.get("/api/status", sid=sid))["state"] != "running" or s.get("job"):
            if time.time() > end: break
            time.sleep(2)
        t.note("the server after it", [s["state"], s.get("problem"), s.get("last_job")])
        t.eq("the owner's message is whole, nothing is taken out: [its first line with the exit code, console lines after it]", [a[0][1].split("\n")[0], "[Server thread/" in a[0][1]], ["Server crashed (exit code 1); restarting.", True]); t.eq("a word of the panel in place of something taken out", [x for x in ("hidden]", "[address", "[folder", "[server folder") if x in a[0][1]], [])
        t.note("its length (every message is cut at 300 characters, push.py's BODY_CHARS; that's meant)", len(a[0][1]))
        w.post("/api/hub/users/update", {"id": vic, "grants": {sid: caps(w, "Moderator")}}); d.clear(ME, V); ask_to_join(sid, "pal1345b"); a, b = both("pal1345b", True)
        t.eq("made a Moderator, another friend asks: messages of the owner and of them", [len(a), len(b)], [1, 1]); t.eq("what theirs gives away", leaks(json.dumps(b, ensure_ascii=False)), []); t.note("theirs", b)
        # another server of mine on the same port
        if w.get("/api/status", sid=sid)["state"] != "stopped": m.stop(w, sid)
        port = int(re.search(r"(?m)^server-port=(\d+)", (HOME / "servers" / other / "server" / "server.properties").read_text()).group(1)); props(other, server_port=25820); m.start(w, other)
        try:
            d.clear(ME, V)
            d.goto(ME, f"#s/{sid}/dashboard"); d.goto(V, f"#s/{sid}/dashboard"); time.sleep(4)
            d.js("await page.locator('#btn-start').click(); await page.waitForTimeout(2500); const y = page.locator('.toast-dialog').getByRole('button', {name: /^Start/}).first(); if (await y.count()) await y.click()", None, ME)
            # (a page says a failure for 12 seconds: both are watched from the moment Start is pressed, and what's on them each time is put together)
            mine = theirs = ""; end = time.time() + 40
            while time.time() < end and not ("already used" in mine and "already used" in theirs):
                x, y = [d.js("return page.locator('body').innerText()", None, z) for z in (ME, V)]; mine += "\n" + x; theirs += "\n" + y; time.sleep(0.5)
            time.sleep(3); theirs += "\n" + d.js("return page.locator('body').innerText()", None, V); find = lambda x: list(dict.fromkeys(y for y in x.splitlines() if "25820" in y and "already used" in y))[:3]
            t.ok("started while another one runs on its port: the owner's page names that server", lambda v: v and all(OTHER in x for x in v), find(mine)); t.ok("theirs says 'another server here'", lambda v: v and all("another server here" in x for x in v), find(theirs))
            t.eq("the other server's name anywhere on their page, or in their messages", [OTHER in theirs, OTHER in json.dumps(d.got(V))], [False, False]); d.shot("1345-owner", ME); d.shot("1345-theirs", V); t.note("messages then", [d.got(ME), d.got(V)])
        finally: m.stop(w, other); props(other, server_port=port)
    t.eq("errors on the pages", d.js("return S.errors", None, None), []); d.settings(ME, d.NOTIFY); d.turn_off(ME); t.done()
finally:
    d.close(); w = kit.session(T)
    for s in (sid, other):
        with contextlib.suppress(Exception):
            if w.get("/api/status", sid=s)["state"] != "stopped": m.stop(w, s)
    for p in w.get("/api/hub/users")["people"]:
        if p["name"] == "Vic 1345": w.post("/api/hub/users/remove", {"id": p["id"]})
