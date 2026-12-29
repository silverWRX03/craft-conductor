"""1233: Play on this computer. The panel runs as on a computer of its own: APPDATA, LOCALAPPDATA, USERPROFILE and Program Files are separate folders with stub programs (the browser and
Prism Launcher only write down what they're asked to open), so nothing opens on this PC; the pages it would have opened are opened in a hidden Edge."""
from packlib import *
t = Test(1233); pc = Friend("t1233pc"); own_env = kit.env; NAME, NAME2, GAME, FRIENDS = "Test 1233", "Test 1410", "Game 1233", "Test 1233 friend's"
KEY, BEFORE, AFTER = r"HKCU\Software\Classes\craft-conductor", BASE / "url-handler-before-1233.reg", BASE / "url-handler-after-1233.reg"
def handler(to):
    """The craft-conductor:// link handler of this PC, exported (b"": not there)."""
    to.unlink(missing_ok=True); subprocess.run(["reg", "export", KEY, str(to), "/y"], capture_output=True, creationflags=NW); return to.read_bytes() if to.exists() else b""
b = None; w = None; sid = other = theirs = ""; seen_ = [0]
def as_pc(x):
    e = own_env(x); pe = pc.env; return {**e, **{k: pe[k] for k in ("APPDATA", "LOCALAPPDATA", "USERPROFILE", "ProgramFiles", "ProgramFiles(x86)", "BROWSER", "STUB_LOG")}}
def press(s):
    """Dashboard, Play on this computer, as a person presses it: the address of the page it opens (new: the browser was asked to open it)."""
    b.panel(w, f"#s/{s}/dashboard", "panel"); n = len(pc.opened("browser.exe"))
    r = b.js("""const said = page.waitForResponse((r) => r.url().includes('/play-here') && r.request().method() === 'POST', {timeout: 60000}); await page.getByRole('button', {name: 'Play on this computer'}).first().click();
        await page.locator('.toast-dialog').getByRole('button', {name: 'Set up Minecraft here'}).click();
        const x = await said; return [x.status(), await x.json()]""", None, "panel")
    if r[0] != 200: raise RuntimeError(r)
    time.sleep(2); return r[1]["url"], [x[2] for x in pc.opened("browser.exe")[n:]]
def head(page): return b.js("return page.locator('.join-head h1').innerText()", None, page)
def mods(page): b.js("for (const x of await page.locator('details summary').all()) await x.click().catch(() => null)", None, page); return b.text("body", page)
def setup(page, *keys): pc.tick(b, *keys, page=page); return pc.add(b, page)["ends"]
handler_was = handler(BEFORE); say('the link handler was there before:', bool(handler_was))
try:
    kit.down(T); kit.env = as_pc; m.ENV = as_pc(T); w = kit.up(T); b = Browser(); b.js("await S.plain('panel', {})", None, None); b.js("await S.plain('two', {})", None, None); b.js("await S.plain('game', {})", None, None)
    sid = server(w, NAME, loader="fabric", minecraft="26.1.2", mods=["fabric-api"], friends=True); other = "test-1410"; no_trial_start(sid)
    theirs = server(w, FRIENDS, minecraft="26.1.2", friends=True)
    url, asked = press(sid); t.eq("Play on this computer pressed: the browser was asked to open", asked == [url], True); pc.open(b, url); t.eq("its page is for", head("main"), NAME)
    url2, asked = press(sid); t.eq("pressed again with the tab open: the same page", url2 == url, True); t.eq("and it was shown in the browser again", asked == [url], True); pc.open(b, url2); t.eq("for the same server", head("main"), NAME)
    before = mods("main"); w.post("/api/mods/add", {"source": "modrinth", "id": "appleskin"}, sid=sid); m.idle(w, sid, 600); update_server(w, sid); url3, asked = press(sid); pc.open(b, url3); after = mods("main"); t.eq("pressed again: the same page, shown in the browser once more", [url3 == url, asked == [url]], [True, True])
    t.eq("AppleSkin added to the server and updated, pressed again: the page lists it [before, now]", ["AppleSkin" in before, "AppleSkin" in after], [False, True])
    u, asked = press(other); t.eq("pressed on another server: a page is opened", asked == [u] and u != url, True); pc.open(b, u, "two"); t.eq("it's for", head("two"), NAME2)
    b.js("await page.goto('about:blank')", None, "main"); b.js("await page.goto('about:blank')", None, "two"); say("  tabs closed; 4 minutes"); time.sleep(245)
    u, asked = press(sid); t.eq("the tab closed, 4 minutes later, pressed again: a page opens", asked == [u], True); pc.open(b, u); t.eq("it works, for", head("main"), NAME); t.eq("Minecraft set up from it", setup("main", "prism"), [["Prism Launcher", "ready"]]); b.shot("1233-ready", full=True)
    # a single-player game's page left alone, and a server set up from its own
    g = w.post("/api/hub/singleplayer", {"name": GAME, "loader": "fabric", "minecraft": "26.1.2", "mods": ["fabric-api"], "memory_gb": 4}); n = len(pc.opened("browser.exe")); gu = w.post("/api/hub/singleplayer/install", {"id": g["id"]})["url"]; time.sleep(2)
    pc.open(b, gu, "game"); t.eq("Put it in my launcher: its page is for", head("game"), GAME); u, _ = press(sid); pc.open(b, u); t.eq("Play on this computer pressed on a server and set up", setup("main", "prism"), [["Prism Launcher", "ready"]])
    x = next(x for x in w.get("/api/hub/singleplayer")["games"] if x["name"] == GAME); t.eq("the single-player game is shown as installed", bool(x.get("installed")), False)
    # a friend's invite opened on this computer meanwhile
    pc.join(invite(w, theirs)); pc.open(b, page="two"); t.eq("a friend's invite opened on this computer: its page is for", head("two"), FRIENDS); t.eq("set up", setup("two", "prism"), [["Prism Launcher", "ready"]])
    u, _ = press(sid); pc.open(b, u); t.eq("Play on this computer pressed again and set up", setup("main", "prism"), [["Prism Launcher", "ready"]]); pc.quit(); pc.join(); pc.open(b, page="two"); lst = [x[0] for x in pc.joined(b, "two")]
    t.eq("Servers you've joined has", lst, [FRIENDS]); b.shot("1233-joined", "two"); t.eq("what the program started (stubs only)", sorted({x[1] for x in pc.opened()}), ["browser.exe", "prismlauncher.exe"]); t.eq("errors on the pages", b.js("return S.errors", None, None), []); t.done()
finally:
    if b: b.close()
    pc.quit(); w = kit.session(T)
    for g in w.get("/api/hub/singleplayer")["games"]: w.post("/api/hub/singleplayer/delete", {"id": g["id"]})
    for s in (sid, theirs):
        if s: drop(w, s)
    kit.down(T); kit.env = own_env; m.ENV = own_env(T); kit.up(T)
    now = handler(AFTER); say("the link handler is as it was:", now == handler_was)
    if now != handler_was and handler_was:  # (put back from the export above, as the main agent asked)
        subprocess.run(["reg", "import", str(BEFORE)], capture_output=True, creationflags=NW); say("put back; as it was now:", handler(AFTER) == handler_was)
    elif now != handler_was: say("IT WASN'T THERE BEFORE AND IS NOW: tell the main agent")
