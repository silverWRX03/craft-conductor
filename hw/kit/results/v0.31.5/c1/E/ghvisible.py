"""Only on GitHub's computers: the visible part (visible_go.py's steps) with the real Prism Launcher 12 and the real game, without an account:
Prism itself offers "Play Demo" then. The servers let players in without a sign-in there (as for bots). Pictures and the windows' texts: practice/shots
and practice/windows-*.txt.   python ghvisible.py"""
import os, sys
if os.environ.get("GITHUB_ACTIONS") != "true": raise SystemExit("only for GitHub's computers: it opens windows")
import io, json, time, traceback, urllib.request, zipfile
from pathlib import Path
B = Path(__file__).parent; F = B / "friends"; F.mkdir(exist_ok=True); PR = F / "prism12"
DEMO = sys.argv[1:] == ["demo"]  # (this script again as a process of its own: it answers Prism's questions while the first one waits)
get = lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "mod-test-script/1.0"}), timeout=300).read()
if not DEMO and not (PR / "prismlauncher.exe").exists(): zipfile.ZipFile(io.BytesIO(get("https://github.com/PrismLauncher/PrismLauncher/releases/download/12.0.0/PrismLauncher-Windows-MSVC-12.0.0.zip"))).extractall(PR)
os.environ["VISIBLE_PRISM"] = json.dumps([str(PR / "prismlauncher.exe")]); os.environ.setdefault("LOOK", "20"); os.environ["GALLIUM_DRIVER"] = "llvmpipe"
import pywinauto  # noqa: E402
from pywinauto import Desktop  # noqa: E402
from PIL import ImageGrab  # noqa: E402
from elib import *  # noqa: E402
from prep import FUN  # noqa: E402
if "VISIBLE_DIR" not in os.environ and not (B / "friends" / "visible").exists(): raise SystemExit("visible.py must have run first: it makes the friend's folder and the servers")
import visible_go as go  # noqa: E402


class Tee:
    """What's said also in practice/ghvisible.log (the job's own log keeps only the end)."""
    def __init__(self, a): self.a, self.b = a, open(OUT / "ghvisible.log", "a", encoding="utf-8")
    def write(self, x): self.a.write(x); self.b.write(x); self.b.flush()
    def flush(self): self.a.flush()


sys.stdout = Tee(sys.stdout)
DIR = go.DIR


def java():
    """The Java of the home with Mesa's OpenGL beside it: these computers have no graphics card."""
    j = F / "java25"; shutil.rmtree(j, ignore_errors=True); shutil.copytree(go.JAVA.parents[1], j); z = F / "mesa.7z"; z.write_bytes(get("https://github.com/pal1000/mesa-dist-win/releases/download/26.3.3/mesa3d-26.3.3-release-msvc.7z"))
    subprocess.run(["7z", "x", "-y", f"-o{F / 'mesa'}", str(z)], check=True, capture_output=True)
    for x in (F / "mesa" / "x64").glob("*.dll"): shutil.copy2(x, j / "bin")
    return j / "bin" / "java.exe"


def shot(name):
    try: ImageGrab.grab().save(OUT / "shots" / f"{name}.png"); say("  picture:", name)
    except Exception as e: say("  no picture:", e)


def windows():
    pids = {*go.ours()[0], *go.ours()[1]}; return [x for x in Desktop(backend="uia").windows() if x.process_id() in pids]


def value(e):
    for f in (lambda: e.iface_value.CurrentValue, lambda: e.iface_range_value.CurrentValue, lambda: e.get_value()):
        try: return f()
        except Exception: pass
    return ""


def dump(name):
    """Every element of our windows: kind, name, value."""
    rows = []
    for win in windows():
        for e in [win, *win.descendants()]:
            try: rows.append((e.element_info.control_type, e.element_info.name, value(e), e.element_info.automation_id))
            except Exception: pass
    (OUT / f"windows-{name}.txt").write_text("\n".join(" | ".join(map(repr, x)) for x in rows), encoding="utf-8"); return rows


def choose(kind, label, there):
    """Click the middle of a list entry or tab (Invoke does nothing on them), and again another way until there() says that its page is shown."""
    for way in ("click", "select", "click"):
        for win in windows():
            for e in win.descendants(control_type=kind):
                if e.element_info.name.replace("&", "") != label: continue
                try: win.set_focus(); e.click_input() if way == "click" else e.select()
                except Exception as x: say(f"  ({way} {label}: {x!r:.120})")
        time.sleep(2)
        if there(): return True
    return False


def game_window(wait_s=60):
    """The game's window (it isn't in Windows' list for a moment while the game is busy)."""
    end = time.time() + wait_s
    while True:
        w = next((w for w in windows() if w.window_text().startswith("Minecraft")), None)
        if w or time.time() > end: return w
        time.sleep(2)


def game_click(x, y, press=True):
    """A click in the game's picture (or only the mouse there), at these parts of its width and height (the game shows its buttons to nobody else)."""
    import ctypes, ctypes.wintypes as W
    win = game_window(); win.set_focus(); r, p = W.RECT(), W.POINT(0, 0)
    ctypes.windll.user32.GetClientRect(win.handle, ctypes.byref(r)); ctypes.windll.user32.ClientToScreen(win.handle, ctypes.byref(p)); (pywinauto.mouse.click if press else pywinauto.mouse.move)(coords=(int(p.x + x * r.right), int(p.y + y * r.bottom)))


def go_on(g):
    """The very first start asks "Welcome to Minecraft!": Continue; then the game goes to the server by itself (its log says so)."""
    for _ in range(6):
        time.sleep(5)
        if "Connecting to" in g.text(): return True
        game_click(.5, .931)
    time.sleep(5); return "Connecting to" in g.text()


def press(*labels, within=None, wait_s=0):
    """Press the first of these buttons (menu entries, tabs, list entries) in our windows."""
    end = time.time() + wait_s
    while True:
        for win in windows():
            for e in win.descendants():
                try:
                    if e.element_info.name.replace("&", "") in labels and e.is_enabled() and (within is None or e.element_info.control_type in within):
                        try: e.invoke()
                        except Exception: e.click_input()
                        return e.element_info.name
                except Exception: pass
        if time.time() > end: return ""
        time.sleep(1)


def demo():
    """Answers Prism's questions on the way to the game: no account now, no account at all, play the demo, the player's name."""
    while True:
        try:
            for win in windows():
                b = {e.element_info.name.replace("&", ""): e for e in win.descendants(control_type="Button")}
                x = next((b[n] for n in ("Play Demo", "Finish") if n in b), None) or (b["No"] if {"Yes", "No"} <= set(b) else None) or (b["OK"] if {"OK", "Cancel"} <= set(b) else None)
                if x is not None and x.is_enabled():
                    say("  answered in Prism:", repr(win.window_text()), "->", x.element_info.name)
                    try: x.invoke()
                    except Exception: x.click_input()
                    break
        except Exception as e: say("  (the questions:", repr(e)[:150] + ")")
        time.sleep(1.5)


def part(name, f):
    d = subprocess.Popen([sys.executable, str(B / "ghvisible.py"), "demo"], cwd=B, creationflags=NW) if name not in ("names", "memory") else None; say("--- part", name)
    try: f()
    except BaseException as e: say("  PART", name, "didn't end:", repr(e)[:500]); traceback.print_exc(file=sys.stdout); shot(f"gh-{name}-stuck"); dump(f"{name}-stuck")
    finally:
        if d: d.kill()
        go.close_all()
        for x in (DIR / "instances").iterdir():
            f2 = x / ".minecraft" / "logs" / "latest.log"
            if f2.exists(): shutil.copy2(f2, OUT / f"game-{name}-{x.name[-20:]}.txt")


def start(*more):
    subprocess.Popen([*go.PRISM, "--dir", str(DIR), *more]); time.sleep(12); say("  first question:", press("Finish", within=("Button",), wait_s=15)); time.sleep(6)  # (to sign in)


def settings(part_name, what):
    """An instance's Edit, Settings: what its tabs General and Java hold. (--show opens its window, only in a Prism that isn't running yet.)"""
    inst = next(p.name for p in (DIR / "instances").iterdir() if part_name in p.name); start("--show", inst); sid = inst.removeprefix("craft-conductor-")
    texts = lambda: [x for w in windows() for x in w.descendants(control_type="Text")]; tabs = lambda: [x for w in windows() for x in w.descendants(control_type="TabItem")]
    say("  page Settings:", choose("ListItem", "Settings", lambda: any(x.element_info.name == "Settings" and x.element_info.automation_id.endswith("PageContainer.QLabel") for x in texts())))
    say("  its tabs:", [x.element_info.name for x in tabs()]); shot(f"gh-{what}-general"); general = dump(f"{what}-general")
    say("  tab Java:", choose("TabItem", "Java", lambda: any(x.element_info.name == "Java" and x.is_selected() for x in tabs()))); shot(f"gh-{what}-java"); java_tab = dump(f"{what}-java"); go.close_all()
    port = re.search(r"(?m)^server-port=(\d+)", (HOME / "servers" / sid / "server" / "server.properties").read_text(encoding="utf-8"))[1]
    had = lambda rows, *kinds: [f"{r[3].split('.')[-1]}: {r[2]}" for r in rows if r[0] in kinds and str(r[2]).strip()]
    return had(general, "Edit"), had(java_tab, "Spinner"), f"127.0.0.1:{port}"


def names():
    """1350: Prism's window, the instance's name and settings."""
    start(); until = time.time() + 90  # (its main window can take a while: on 12-30 the picture was taken before it was there)
    while time.time() < until and not any(FUN in str(x[1]) for x in dump("main")): time.sleep(5)
    shot("gh-prism"); seen = {str(x[1]) for x in dump("main")}; go.close_all(); general, java_tab, address = settings("creative", "1350"); t = Test(1350)
    t.ok("the real Prism 12 shows the instance's whole name", lambda v: any(FUN in x for x in v), sorted(x for x in seen if "creative" in x.lower()))
    t.ok(f"Edit, Settings: the server's address ({address})", lambda v: any(x.endswith(": " + address) for x in v), general); t.ok("Edit, Settings, Java: the memory (4096)", lambda v: any("maxMem" in x and "4096" in x for x in v), java_tab)
    t.unseen("Launch joining the server: in the next line"); t.done("ghvisible.py, gh-prism.png, gh-1350-general.png, gh-1350-java.png")


def memory():
    """1415: the friend's choice (6 GB; the server suggests 4) after an Update, in Prism's own window. (After 1414, which updated Test 1413.)"""
    general, java_tab, address = settings("test-1413", "1415"); t = Test(1415); t.ok("set up with 6 GB, then updated: Edit, Settings, Java has", lambda v: any("maxMem" in x and "6144" in x for x in v), java_tab)
    t.unseen("the test's other sentences: in t1415.py's line"); t.done("ghvisible.py, gh-1415-java.png")


def joins(id, server_name, part_name, what=""):
    def f():
        w = kit.session(T); sid = next(x["id"] for x in w.get("/api/hub")["servers"] if x["name"] == server_name); kit.for_bots(T, sid); m.start(w, sid)
        try:
            g = go.Real(part_name); say("  it goes to the server by itself, after Continue:", go_on(g)); log = HOME / "servers" / sid / "server" / "logs" / "latest.log"; end = time.time() + 180; n = []
            while not n and time.time() < end: time.sleep(2); n = [x[-40:] for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if "joined the game" in x]
            time.sleep(8); shot(f"gh-{id}-joined"); t = Test(id); t.ok("the real game, started by the real Prism 12's Launch (its demo, no account): its log", lambda v: len(v) > 0 and "Loading Minecraft" in v[0], g.lines("Loading Minecraft"))
            if n: t.ok("the server's log", lambda v: "joined the game" in v[0], n)
            else: t.unseen(f"joining the server: the game's log says {[x[-120:] for x in g.lines('Connecting to|Disconnect|connect to server', 3)]}; what it shows: gh-{id}-joined.png")
            if what: t.ok("the game's log", lambda v: len(v) > 0 and what in v[0].lower(), g.lines(what))
            t.unseen("the test's other sentences: they are in its other lines"); t.done("ghvisible.py")
        finally: m.stop(w, sid)
    return f


def open_game():
    """1413, 1414, 1438: the update while the real game is open."""
    from visible import invite as here
    w = kit.session(T); fr = Friend("visible", official=True, fresh=False); b = Browser(); t = Test(1414); N, S = "Test 1413", "test-1413"; says = lambda: [x[1] for x in fr.joined(b) if x[0] == N]
    try:
        g = go.Real(S); shot("gh-1414-open"); before = files(g.dir); mods = jars(g.game); new = hold(w, S, "balm", next(n for n in (0, 1) if builds("balm", "26.1.2")[n][2] not in mods))
        fr.join(here(w, S)); fr.open(b); t.eq("both are ticked", fr.ticked(b), ["minecraft", "prism"]); r = fr.add(b); b.shot("gh-1414-page")
        t.ok("the real game open in the real Prism 12, the server updated", lambda v: [x[:2] for x in v] == [["Minecraft Launcher", "ready"], ["Prism Launcher", "failed"]] and "in use" in v[1][2] and "close Minecraft" in v[1][2], r["results"])
        t.eq("the instance's mods", jars(g.game), mods); t.eq("mmc-pack.json (its Minecraft and loader) is the one Prism saved before", files(g.dir)["mmc-pack.json"], before["mmc-pack.json"]); t.eq("games still open", len(go.ours()[1]), 1)
        fr.quit(); fr.join(); fr.open(b); t.ok("opened again, the list says", lambda v: len(v) == 1 and v[0].startswith("changed"), says()); fr.update(b, N); t.eq("Update has only this ticked", fr.ticked(b), ["prism"]); go.close_all()
        r = fr.add(b); t.eq("the game closed", r["ends"], [["Prism Launcher", "ready"]]); t.ok("the new mod is there, the old one gone", lambda v: [x for x in v if x.startswith("balm")] == [new], jars(g.game)); fr.back(b); t.eq("the list says", says(), ["up to date"])
        hold(w, S, "balm", 2); fr.quit(); fr.join(); fr.open(b); t.ok("the server updated once more, the list says", lambda v: len(v) == 1 and v[0].startswith("changed"), says()); fr.update(b, N); t.eq("ticked again", fr.ticked(b), ["minecraft", "prism"]); t.done("ghvisible.py, gh-1414-*.png")
    finally: b.close(); fr.quit()


def same_page():
    """1438, and 1413's Prism half: the update fails while the real game is open; the game closed, the same page's button brings it to ready."""
    from visible import invite as here
    from t1438 import mod, button
    w = kit.session(T); fr = Friend("visible", official=True, fresh=False); b = Browser(); t, u = Test(1438), Test(1413); N, S, READY = "Test 1413", "test-1413", [["Prism Launcher", "ready"]]; added = False
    try:
        old = hold(w, S, "balm", 1); fr.join(here(w, S)); fr.open(b); fr.tick(b, "prism"); r = fr.add(b); [x.eq("set up in Prism", r["ends"], READY) for x in (t, u)]
        g = go.Real(S); shot("gh-1438-open"); [x.ok("the real game, started by the real Prism 12's Launch: its log", lambda v: len(v) > 0 and "Loading Minecraft" in v[0], g.lines("Loading Minecraft")) for x in (t, u)]
        before, pack = files(g.game / "mods"), files(g.dir)["mmc-pack.json"]; u.ok(f"the older build ({old}) is among its mods", lambda v: old in v, list(before))
        added = True; mod(w, True, "architectury-api", False); new = hold(w, S, "balm", 0)
        fr.back(b); fr.joined(b); fr.update(b, N); fr.tick(b, "prism"); r = fr.add(b); b.shot("gh-1438-page")
        t.ok("a mod added, the server updated, the game open: failed, and to close Minecraft", lambda v: len(v) == 1 and v[0][1] == "failed" and "close Minecraft" in v[0][2], r["results"])
        u.ok("the server updated, the game open: failed, in use, close Minecraft (and your launcher), update again", lambda v: len(v) == 1 and v[0][1] == "failed" and re.search(r"in use.*close Minecraft \(and your launcher, if that doesn't help\).*update again", v[0][2]), r["results"])
        u.eq("the files in its mods folder are the same", files(g.game / "mods"), before); u.eq("mmc-pack.json (its Minecraft and loader) too", files(g.dir)["mmc-pack.json"], pack); [x.eq("games still open", len(go.ours()[1]), 1) for x in (t, u)]
        t.eq("the button isn't grey", button(b), True); go.close_all(); [x.eq("games open now", len(go.ours()[1]), 0) for x in (t, u)]
        b.js("await page.getByRole('button', {name: 'Add to my launchers'}).click()"); end = time.time() + 20; gone = False
        while time.time() < end and not gone: gone = "failed" not in b.js("return page.$eval('#results', (e) => e.innerText)"); time.sleep(0.05)
        t.eq("the game closed, pressed again on the same page: the old result went away", gone, True); r = fr.add(b, press=False); b.shot("gh-1438-closed"); [x.eq("it ends with", r["ends"], READY) for x in (t, u)]
        [x.ok(f"its mods: {new}, not {old}, and the added one", lambda v: new in v and old not in v and any("architectury" in y for y in v) and len(v) == len(before) + 1, jars(g.game)) for x in (t, u)]
        t.done("ghvisible.py, gh-1438-*.png"); u.unseen("the same with the real Minecraft Launcher (needs an account; its half with a stand-in for the open game is in t1413.py's line)"); u.done("ghvisible.py, gh-1438-*.png")
    finally:
        b.close(); fr.quit()
        if added: mod(w, False, "architectury-api", False)


def multiplayer():
    """1422: that server is off, so the game says so and offers its server list."""
    g = go.Real("castle"); say("  it goes to the server by itself, after Continue:", go_on(g)); time.sleep(8); shot("gh-1422-refused"); game_click(.5, .619); time.sleep(8); shot("gh-1422-list"); t = Test(1422)
    t.ok("the real game went to the server by itself, after Continue", lambda v: len(v) > 0 and "Connecting to 127.0.0.1" in v[0], g.lines("Connecting to")); t.unseen("the names in the game's server list: to be read from gh-1422-list.png"); t.done("ghvisible.py, gh-1422-list.png")


def loaded(g):
    """The packs that the game started with (its log), without the mods' own."""
    x = re.search(r"Reloading ResourceManager: (.*)", g.text()); return [y for y in x[1].split(", ") if not y.startswith("fabric-")] if x else []


def extras():
    """1412, 1285: starts after Continue; both packs on at the first start after Update and at the second one, the shader off. Neither pack has a build for 26.3:
    Detailed Animations says itself that it fits (formats 15 to 999), Enchant Icons that it doesn't (76 to 84; 26.3 has 97)."""
    inst = next(p for p in (DIR / "instances").iterdir() if "test-1412" in p.name); t = Test(1412)
    packs = lambda: [x for x in (inst / ".minecraft" / "options.txt").read_text(encoding="utf-8").splitlines() if x.startswith(("resourcePacks:", "incompatibleResourcePacks:"))]
    def both_on(which):
        seen = loaded(g)
        for x in ("DetailedAnimations", "nchant"): t.ok(f"{which}: the game's own list of loaded packs has {x}, once", lambda v: sum(y.startswith("file/") and x in y for y in v) == 1, seen)
    t.note("options.txt as Craft Conductor left it", packs()); g = go.Real("test-1412"); time.sleep(25); shot("gh-1412-first"); (OUT / "game-1412-first-start.txt").write_text(g.text(), encoding="utf-8")
    t.ok("the real game", lambda v: "Loading Minecraft 26.3 " in v[0], g.lines("Loading Minecraft")); both_on("first start after Update"); t.ok("the shader is off: its log", lambda v: "Shaders are disabled" in v[0], g.lines("Shaders are"))
    t.note("the game's words", [x[-110:] for x in g.lines("resource pack .*(options|incompat)")]); mods = [x.strip() for x in g.text().splitlines() if re.match(r"\s+- [a-z]", x)]
    u = Test(1285); u.ok("the real game started after Continue", lambda v: "Loading Minecraft 26.3 " in v[0], g.lines("Loading Minecraft")); u.ok("the mod that was left out (Cave Dust) isn't among its mods", lambda v: len(v) > 3 and any(y.startswith("- iris") for y in v) and not any("cave" in y for y in v), mods)
    u.unseen("the test's other sentences: in t1412.py's line"); u.done("ghvisible.py")
    go.close_all(); t.note("options.txt after the first start", packs()); g = go.Real("test-1412"); time.sleep(25); both_on("second start, nothing changed between"); shot("gh-1412-second")
    for n, (x, y) in {"list": (.5, .619), "title": (None, None), "options": (.38, .792), "packs": (.315, .704)}.items():  # (Back to Server List, Esc, Options, Resource Packs)
        go_key("{ESC}") if x is None else game_click(x, y); time.sleep(4); shot(f"gh-1412-{n}")
    for n, y in enumerate((.3, .42, .54)): game_click(.75, y, press=False); time.sleep(2); shot(f"gh-1412-packs-{n}")  # (the mouse on the list to the right: on the red one it says "Made for an older version of Minecraft" then)
    # switched off on the friend's page: off in the real game too (as after Continue, which leaves the same options.txt)
    from visible import invite as here
    go.close_all(); w = kit.session(T); fr = Friend("visible", official=True, fresh=False); b = Browser()
    try:
        fr.join(here(w, "test-1412")); fr.open(b); [b.js("await page.locator('#extras-list li', {has: page.locator('strong', {hasText: arg})}).first().locator('input[type=checkbox]').uncheck(); await page.waitForTimeout(1500)", x) for x in ("Detailed Animations", "Enchant Icons")]
        t.eq("both switched off on the friend's page, and set up", fr.add(b)["ends"], [["Minecraft Launcher", "ready"], ["Prism Launcher", "ready"]])
    finally: b.close(); fr.quit()
    t.note("options.txt then", packs()); g = go.Real("test-1412"); time.sleep(20); shot("gh-1412-off")
    t.ok("the real game started with neither of them", lambda v: "vanilla" in v and not any("DetailedAnimations" in y or "nchant" in y for y in v), loaded(g)); t.ok("and with the shader off: its log", lambda v: "Shaders are disabled" in v[0], g.lines("Shaders are"))
    t.unseen("Enchant Icons marked red under Selected: to be read from gh-1412-packs*.png; the test's other sentences: in t1412.py's line"); t.done("ghvisible.py, gh-1412-*.png, game-1412-first-start.txt")


def go_key(k): game_window().set_focus(); pywinauto.keyboard.send_keys(k)


if __name__ == "__main__" and DEMO: demo()
elif __name__ == "__main__":
    j = java(); c = DIR / "prismlauncher.cfg"; c.write_text(c.read_text(encoding="utf-8") + f"Language=en_US\nApplicationTheme=system\nIconTheme=pe_colored\nIgnoreJavaWizard=true\nJavaPath={j.as_posix()}\nAutomaticJavaDownload=false\nAutomaticJavaSwitch=false\nUserAskedAboutAutomaticJavaDownload=true\n", encoding="utf-8")
    for n, f in (("names", names), ("1350", joins(1350, FUN, "creative")), ("1284", joins(1284, "Test 1284", "test-1284", "zoomify")), ("1414", open_game), ("1438", same_page), ("memory", memory), ("1422", multiplayer), ("1412", extras)): part(n, f)
    for x in ("java25", "mesa", "mesa.7z", "prism12"): shutil.rmtree(F / x, ignore_errors=True) if (F / x).is_dir() else (F / x).unlink(missing_ok=True)
    for x in ("assets", "libraries", "meta", "cache"): shutil.rmtree(DIR / x, ignore_errors=True)
