"""1228: the invite page friends open (the published page, silverwrx03.github.io/craft-conductor/join/, with a real invite of mine after the #, which a browser never sends)."""
import hashlib
from flib import *
t = Test(1228); d = Devices(); sid = "test-1410"; PAGE = "https://silverwrx03.github.io/craft-conductor/join/"; LINK = HOME / "test-invite.txt"  # (kept in the home: the page needs no panel)
def fresh_link():
    invite_code(sid); LINK.write_text(next(v for v in kit.session(T).get("/api/client", sid=sid)["links"].values() if isinstance(v, str) and v.startswith(PAGE)), encoding="utf-8")
if kit.pid(T) and kit.alive(kit.pid(T)): fresh_link()
if "--link" in sys.argv: sys.exit()
link = LINK.read_text(encoding="utf-8").strip(); code = link.split("#")[1].split("/")[0]
ACCENT = {"dark": ["rgb(11, 14, 17)", "rgb(21, 27, 34)", "rgb(238, 243, 247)", "rgb(92, 231, 247)"], "light": ["rgb(237, 242, 245)", "rgb(255, 255, 255)", "rgb(19, 34, 44)", "rgb(0, 83, 100)"]}  # craft-conductor-modern.css, high contrast (its default)
LOOK = """await page.evaluate(() => document.fonts.ready); return page.evaluate(() => { const c = (s) => getComputedStyle(document.querySelector(s)), b = document.body; return {
    colours: [getComputedStyle(b).backgroundColor, c('.card').backgroundColor, getComputedStyle(b).color, getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()],
    round: [c('.card').borderRadius, c('.btn').borderRadius], font: getComputedStyle(b).fontFamily.split(',')[0].replace(/"/g, ''), loaded: [...document.fonts].some((f) => f.family.includes('Roboto') && f.status === 'loaded') }; })"""
SIZES = """return page.evaluate(() => { const see = (e) => e.getClientRects().length > 0, box = (e) => { const r = e.getBoundingClientRect(); return [e.innerText.trim().slice(0, 40) || e.tagName, Math.round(r.width), Math.round(r.height)]; };
    return { low: [...document.querySelectorAll('a.btn, button, select, summary')].filter(see).map(box).filter((b) => b[1] < 43.9 || b[2] < 43.9), links: [...document.querySelectorAll('a:not(.btn)')].filter(see).map(box),
        side: document.documentElement.scrollWidth - document.documentElement.clientWidth, out: [...document.querySelectorAll('main *')].filter((e) => see(e) && (e.getBoundingClientRect().right > innerWidth + 1 || e.getBoundingClientRect().left < -1)).map((e) => e.tagName + ' ' + (e.innerText || '').slice(0, 30)) }; })"""
def source(src, f):
    """This version's own file: from the source here, or (on GitHub's computers) from the version's tag in the repository, or main before it's there."""
    if (src / "site/join" / f).exists(): return (src / "site/join" / f).read_bytes().replace(b"\r\n", b"\n")
    for at in ("v0.31.5", "main"):
        with contextlib.suppress(urllib.error.HTTPError): return urllib.request.urlopen(f"https://raw.githubusercontent.com/silverWRX03/craft-conductor/{at}/site/join/{f}", timeout=30).read()
    raise RuntimeError("no source for " + f)
try:
    src = SRC_ROOT if "SRC_ROOT" in globals() else Path(r"E:\craft-conductor\wt-rel0315"); same = {}
    for f in ("index.html", "join.js", "join.css", "i18n.js", "i18n-reviewed.js"):
        live = urllib.request.urlopen(PAGE + f, timeout=30).read(); same[f] = hashlib.sha256(live).hexdigest() == hashlib.sha256(source(src, f)).hexdigest()
    t.eq("the published page's files are the ones of this version's source", same, dict.fromkeys(same, True))
    # What 'Open in Craft Conductor' does: Windows gets the very link the button leads to (checked below), and the program has to open for this invite. Only on GitHub's throwaway computers:
    # it goes through the link handler in the registry. (Left out: the browser's own question whether to open it.)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        fr = Friend("t1228")
        try:
            fr.join(); fr.quit(); n = len(fr.opened("browser.exe")); time.sleep(2); t.eq("the friend's program was opened once by itself and closed again; still running", bool(fr.url()), False)
            subprocess.run([sys.executable, "-c", "import os, sys; os.startfile(sys.argv[1])", f"craft-conductor://join/{code}"], env=fr.env, cwd=fr.dir / "cwd", creationflags=NW, timeout=60, check=True); end = time.time() + 60
            while time.time() < end and not (fr.url() and len(fr.opened("browser.exe")) > n): time.sleep(0.3)
            t.eq("Windows given the link of 'Open in Craft Conductor': the program opened its page in the browser (times)", len(fr.opened("browser.exe")) - n, 1)
            d.plain("main"); fr.open(d); t.ok("and that page is for the server of this invite", lambda v: "Test 1410" in v, d.js("return page.locator('.join-head h1').first().innerText()", None, "main")); d.shut("main")
        finally:
            fr.quit(); subprocess.run(["cmd", "/c", "rmdir", "/s", "/q", str(fr.user)], creationflags=NW, capture_output=True); t.note("the friend's user folder, with the cache Windows made in it, is cleared (the upload can't read it)", not fr.user.exists())
    else: t.unseen("that 'Open in Craft Conductor' opens the program (not tried on the owner's PC; seen on GitHub's computers)")
    for dev, o in {"a computer": {}, "a phone": {"phone": True}, "a small phone (320 wide)": {"phone": True, "viewport": {"width": 320, "height": 640}}}.items():
        n = "t1228-" + re.sub(r"\W+", "-", dev); d.plain(n, colorScheme="dark", permissions=["clipboard-read", "clipboard-write"], **o)
        d.js("page.on('request', (r) => (S.asked ||= []).push(r.url())); await page.goto(arg); await page.locator('h1').waitFor()", link, n)
        t.eq(f"on {dev}: the page's title", d.js("return page.locator('h1').first().innerText()", None, n), "You're invited to play on Test 1410")
        for theme in ("dark", "light", "dark"):   # the device changes while the page is open
            d.js("await page.emulateMedia({colorScheme: arg})", theme, n); time.sleep(0.4); v = d.js(LOOK, None, n)
            hexa = lambda c: "rgb(%d, %d, %d)" % tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) if c.startswith("#") else c
            t.eq(f"on {dev}, set to {theme} (page not loaded again): colours of the app's Modern look", [hexa(c) for c in v["colours"]], ACCENT[theme])
            t.ok(f"on {dev}, {theme}: rounded, and in the app's font", lambda x: x["font"] == "Roboto" and x["loaded"] and all(float(r.split("px")[0]) >= 10 for r in x["round"]), {k: v[k] for k in ("font", "loaded", "round")})
            d.shot(f"1228-{n[6:]}-{theme}", n, True)
        buttons = d.js("return page.locator('a.btn:visible, button:visible, summary:visible').allInnerTexts()", None, n); t.note(f"buttons on {dev}", buttons)
        # the download
        if dev == "a computer":
            got = d.js("""const down = page.waitForEvent('download', {timeout: 60000}); await page.locator('a.btn.big').click(); const x = await down; const r = [x.url(), x.suggestedFilename()]; await x.cancel(); return r""", None, n)
            t.ok("Download starts the friend's program of the newest release (stopped at once, nothing kept)", lambda v: v[1] == "craft-conductor-join-windows-x64.exe" and "github" in v[0], [re.sub(r"\?.*", "", got[0]), got[1]])
            nxt = d.js("await page.locator('#next').waitFor({state: 'visible'}); return page.locator('#next').innerText()", None, n)
            t.ok("then it says what to do next", lambda v: "Next: open Craft Conductor" in v and "finds your invite by itself" in v, nxt); t.eq("the invite was copied with the download", d.js("return page.evaluate(() => navigator.clipboard.readText())", None, n) == code, True)
        else: t.ok(f"on {dev} it says to open the link on the computer", lambda v: "Open this link on the computer you play Minecraft on" in v, d.js("return page.locator('main').innerText()", None, n)[:400])
        # every other download link leads to a file that's there
        if dev == "a computer":
            links = d.js("return page.locator('.card a[href*=\"/releases/latest/download/\"]').evaluateAll((x) => x.map((e) => e.href))", None, n); there = {}
            for u in links:
                with urllib.request.urlopen(urllib.request.Request(u, method="HEAD"), timeout=60) as r: there[u.rsplit("/", 1)[1]] = r.status == 200 and int(r.headers["Content-Length"]) > 5_000_000
            t.eq("the four downloads are there", there, {k: True for k in ("craft-conductor-join-windows-x64.exe", "craft-conductor-join-macos-arm64", "craft-conductor-join-linux-x64", "craft-conductor-join-linux-arm64")})
        # Open in Craft Conductor (its link isn't followed: that would open the program on this PC)
        d.js("await page.evaluate(() => { navigator.clipboard.writeText('x'); document.addEventListener('click', (e) => { const a = e.target.closest('a[href^=\"craft-conductor:\"]'); if (a) { e.preventDefault(); window.opened = a.href; } }); }); await page.getByText('Open in Craft Conductor').click()", None, n)
        t.eq(f"on {dev}, 'Open in Craft Conductor' leads to craft-conductor://join/ with this invite", d.js("return page.evaluate(() => window.opened)", None, n) == f"craft-conductor://join/{code}", True)
        t.ok("and says what happens", lambda v: "Opening Craft Conductor" in v and "Nothing happened?" in v, d.js("return page.locator('.notice[role=status]').innerText()", None, n))
        t.eq("and copied the invite too", d.js("return page.evaluate(() => navigator.clipboard.readText())", None, n) == code, True)
        d.js("await page.evaluate(() => navigator.clipboard.writeText('x')); await page.getByRole('button', {name: 'Copy the invite'}).click()", None, n)
        t.eq(f"on {dev}, 'Copy the invite' says", d.js("return page.locator('.toast').innerText()", None, n), "Invite copied: open Craft Conductor"); t.eq("and the invite is in the clipboard", d.js("return page.evaluate(() => navigator.clipboard.readText())", None, n) == code, True)
        d.js("await page.getByText('For power users').click()", None, n)
        t.eq(f"on {dev}, 'For power users' shows the command and the invite", d.js("return [await page.locator('details p').innerText(), await page.locator('details input.code').inputValue() === arg]", code, n), ["Run craft-conductor join with this invite code, or paste it into Craft Conductor:", True])
        s = d.js(SIZES, None, n); t.eq(f"on {dev}, everything open: buttons lower or narrower than 44 pixels", s["low"], []); t.eq(f"on {dev}: pixels it scrolls sideways, and what sticks out", [s["side"], s["out"]], [0, []]); t.note(f"plain links in the text on {dev} (width, height)", s["links"])
        d.js("await page.locator('input.code').evaluateAll((x) => x.forEach((e) => { e.value = 'craft-conductor-(hidden in this picture)'; }))", None, n); d.shot(f"1228-{n[6:]}-open", n, True)  # (no invite in the pictures)
        # another language
        for lang, words, way in (("es", "Te invitan a jugar", "ltr"), ("ar", "", "rtl"), ("de", "Du bist", "ltr")):
            d.js("await Promise.all([page.waitForEvent('load'), page.locator('.language select').selectOption(arg)]); await page.locator('h1').waitFor()", lang, n)
            v = d.js("return page.evaluate(() => [document.documentElement.lang, document.documentElement.dir, document.querySelector('h1').innerText, document.querySelector('.language select').value])", None, n); s = d.js(SIZES, None, n)
            t.ok(f"on {dev}, {lang} picked: the page is in it", lambda x: x[0] == x[3] == lang and x[1] == way and "Test 1410" in x[2] and "invited" not in x[2] and words.lower() in x[2].lower(), v); t.eq(f"and nothing low, nothing sideways in {lang}", [s["low"], s["side"], s["out"]], [[], 0, []])
        left = d.js("return page.evaluate(() => { const en = ['Open in Craft Conductor', 'Copy the invite', 'For power users', 'Already have Craft Conductor?']; return en.filter((x) => document.body.innerText.includes(x)); })", None, n); t.eq(f"on {dev}, English buttons left on the German page", left, [])
        d.shot(f"1228-{n[6:]}-de", n, True)
    asked = [u for u in d.js("return S.asked", None, None)]; t.eq("the invite was in no address the browser asked for", [u for u in asked if code in u.split("#")[0]], []); t.eq("errors on the page", d.js("return S.errors", None, None), [])
    t.done()
finally: d.close()
