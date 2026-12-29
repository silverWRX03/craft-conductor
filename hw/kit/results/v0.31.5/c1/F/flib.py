"""Tester F: devices (Edge profiles with real push), people, pairing, remote access for a moment. On top of friendlib.py (tester E's kit)."""
import socket, urllib.error, urllib.request
import friendlib
from friendlib import *  # noqa: F401,F403
from friendlib import Browser as _Browser, Test as _Test

BASE_URL = f"http://localhost:{PORT}"   # (notifications need localhost, not 127.0.0.1)
SHARE = kit.T[T][2]
PROFILES = OUT / "profiles"; PROFILES.mkdir(exist_ok=True)
KEEP = BASE / "keep-practice.json" if not REAL else BASE / "keep-real.json"   # what the scripts remember between them (test passwords stay in the home)
SECRETS = HOME / "test-people.json"     # the invited people's own passwords, made here


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try: s.connect(("192.0.2.1", 9)); return s.getsockname()[0]
    finally: s.close()


def scrub(text):
    """No addresses, codes, links or passwords in what's written."""
    for ip in {lan_ip()}: text = text.replace(ip, "<this PC's address>")
    text = re.sub(r"#(pair|invite)=[\w-]+", r"#\1=<code>", text)
    text = re.sub(r"(/join/|craft-conductor://[^\s\"']*?/)[\w-]{16,64}", r"\1<code>", text)
    text = re.sub(r"\bccj1?[-_.][\w.-]{12,}", "<invite>", text)
    text = re.sub(r"\b[A-Z2-9]{4}-[A-Z2-9]{4}-[A-Z2-9]{4}\b", "<code>", text)
    for f in (HOME / "test-panel-password.txt", SECRETS):
        with contextlib.suppress(OSError, ValueError):
            for s in ([f.read_text(encoding="utf-8").strip()] if f.suffix == ".txt" else json.loads(f.read_text(encoding="utf-8")).values()):
                if s: text = text.replace(s, "<password>")
    return text


class Test(_Test):
    def ok(self, what, cond, seen=""): return super().ok(what, cond, json.loads(scrub(json.dumps(seen, default=str))) if not isinstance(seen, str) else scrub(seen))
    def note(self, what, seen): super().note(what, json.loads(scrub(json.dumps(seen, default=str))))


# ------------------------------------------------------------------ the devices
class Devices(_Browser):
    """Edge profiles as phones and computers. d.open('phone1', phone=True); d.js(code, arg, 'phone1')"""
    def fresh(self, name):
        p = PROFILES / name
        end = time.time() + 20
        while p.exists():
            shutil.rmtree(p, ignore_errors=True)
            if time.time() > end: raise RuntimeError(f"profile {name} is still in use")
            time.sleep(0.3)

    def open(self, name, phone=False, fresh=False, origin=BASE_URL, **more):
        if fresh: self.fresh(name)
        self.js("return S.open(...arg)", [name, str(PROFILES / name), {"phone": phone, "origin": origin, **more}], None)
        self.js("await page.addInitScript(() => { try { localStorage.setItem('craft-conductor-sounds', 'off'); } catch (_) {} })", None, name)

    def plain(self, name, phone=False, **more): self.js("return S.plain(...arg)", [name, {"phone": phone, **more}], None)
    def shut(self, name): self.js("await S.shut(arg)", name, None)
    def goto(self, name, where="", base=BASE_URL):
        # (a new #... alone doesn't load a page again)
        self.js("await page.goto('about:blank'); await page.goto(arg, {timeout: 60000}); await page.waitForLoadState('load')", f"{base}/{where}", name)

    def folders(self, name):  # (a new home's first question, once)
        self.js("const f = page.getByRole('button', {name: 'Use these folders'}); if (await f.count()) { await f.click(); await f.waitFor({state: 'detached'}); }", None, name)

    # signing in, as a person does it
    def signin(self, name, password, username=""):
        self.js("await page.locator('#login').waitFor({state: 'visible'}); await page.locator('#login-passkey .link-btn').waitFor()", None, name)
        self.js("""const row = page.locator('#login-user-row'), named = !(await row.evaluate((e) => e.classList.contains('hidden')));
            if (named !== !!arg[1]) await page.locator('#login-passkey .link-btn').click();
            if (arg[1]) await page.locator('#login-username').fill(arg[1]);
            await page.locator('#login-password').fill(arg[0]); await page.locator('#login-password').press('Enter');
            await page.locator('#app').waitFor({state: 'visible'});""", [password, username], name)

    def state(self, name, wait_s=20):
        """'login' (the sign-in page), 'app' (signed in) or 'pairing', once one of them shows."""
        return self.js("""for (let i = 0; i < arg * 5; i++) { for (const [id, what] of [['#pairing', 'pairing'], ['#login', 'login'], ['#app', 'app']]) if (await page.locator(id).isVisible()) return what; await page.waitForTimeout(200); } return 'nothing';""", wait_s, name)

    def signout(self, name):
        self.js("await page.locator('#logout').click(); await page.locator('#login').waitFor({state: 'visible'})", None, name)

    # Craft Conductor settings
    def settings(self, name, section=""):
        """Opens Craft Conductor settings (a fresh page), and one of its sections (the owner's have buttons, an invited person's are all shown)."""
        self.goto(name, "#craft-conductor"); self.js("await page.locator('h1.view-title').waitFor()", None, name); self.folders(name)
        if section: self.js("const b = page.getByRole('button', {name: arg, exact: true}).first(); if (await b.count() && await b.getAttribute('aria-pressed') !== 'true') await b.click()", section, name)

    NOTIFY = "Sounds & notifications"
    CARD = "page.locator('.card', {has: page.getByRole('heading', {name: /^Notifications( when the tab is closed)?$/})}).filter({has: page.locator('text=/Notifications are on for this device|Turn on notifications here/')}).last()"

    def notes_card(self, name):
        """The notifications card's words, once it has loaded (settings must be open)."""
        self.js(f"await {self.CARD}.waitFor()", None, name); return self.js(f"return {self.CARD}.innerText()", None, name)

    def is_on(self, name, settle=1.5):
        time.sleep(settle); t = self.notes_card(name); return "Notifications are on for this device" in t

    def turn_on(self, name):
        """Press Turn on notifications here until they're on. The browser's own push service sometimes refuses a new address for a moment: what the page says then is kept in .refused, and it's pressed again."""
        for nth in range(3):
            r = self.js(f"""const on = page.getByText('✓ Notifications are on for this device.').first(), said = new Set(); await page.evaluate(() => document.querySelectorAll('#toasts .toast').forEach((x) => x.remove()));
                await {self.CARD}.getByRole('button', {{name: 'Turn on notifications here'}}).click(); const t0 = Date.now();
                while (Date.now() - t0 < 60000) {{ if (await on.isVisible()) return {{on: true, said: [...said]}}; for (const x of await page.locator('#toasts .toast').allInnerTexts()) said.add(x); if ([...said].some((x) => !x.includes('Notifications are on for this device')) && Date.now() - t0 > 6000) break; await page.waitForTimeout(150); }}
                return {{on: false, said: [...said], s: Math.round((Date.now() - t0) / 1000)}}""", None, name)
            if r["on"]: self.settle(name); return
            self.refused.append([name, r["s"], r["said"]]); say(f"  notifications didn't come on for {name} after {r['s']} s; the page said: {r['said']}"); time.sleep(5)
        raise RuntimeError(f"notifications don't come on for {name}: {self.refused}")
    refused: list = []

    def turn_off(self, name):
        self.js(f"await {self.CARD}.getByRole('button', {{name: 'Turn off'}}).click(); await {self.CARD}.getByRole('button', {{name: 'Turn on notifications here'}}).waitFor()", None, name); self.settle(name)

    def send_test(self, name):
        """Press Send a test; what the page says then."""
        self.js("await page.evaluate(() => document.querySelectorAll('#toasts .toast').forEach((x) => x.remove()))", None, name)
        self.js(f"await {self.CARD}.getByRole('button', {{name: 'Send a test'}}).click()", None, name)
        return self.toast(name)

    def toast(self, name, wait_s=40):
        return self.js("await page.locator('#toasts .toast').first().waitFor({timeout: arg * 1000}); return (await page.locator('#toasts .toast').allInnerTexts()).map((x) => x.replace(/^[^\\p{L}\\d]+/u, '')).join(' | ')", wait_s, name)

    def settle(self, name): self.js("await page.waitForLoadState('networkidle').catch(() => null)", None, name)

    def choices(self, name):
        """What's ticked under Notify this device about: {label: true/false}."""
        self.js(f"await {self.CARD}.locator('fieldset.choices label').first().waitFor()", None, name)
        return self.js(f"return Object.fromEntries(await {self.CARD}.locator('fieldset.choices label').evaluateAll((x) => x.map((l) => [l.innerText.trim(), l.querySelector('input').checked])))", None, name)

    def choose(self, name, keep):
        """Untick (or tick) boxes one by one, as a person does, until just ``keep`` (labels) are ticked."""
        for label, on in self.choices(name).items():
            if on != (label in keep):
                self.js(f"""const said = page.waitForResponse((r) => r.url().endsWith('/api/hub/phone/prefs') && r.request().postData().includes('kinds'));
                    await {self.CARD}.locator('fieldset.choices label', {{hasText: arg}}).locator('input').click(); await said""", label, name)
        return self.choices(name)

    # what the device got
    def clear(self, *names):
        for n in names: self.js("await page.evaluate(async () => { const r = await navigator.serviceWorker.getRegistration(); if (r) (await r.getNotifications()).forEach((x) => x.close()); })", None, n)

    def got(self, name):
        """The notifications showing on this device: [[title, words]]."""
        return self.js("return page.evaluate(async () => { const r = await navigator.serviceWorker.getRegistration(); return r ? (await r.getNotifications()).map((x) => [x.title, x.body]) : []; })", None, name)

    def wait_for(self, name, words, wait_s=25):
        end = time.time() + wait_s
        while time.time() < end:
            g = [x for x in self.got(name) if words.lower() in (x[0] + " " + x[1]).lower()]
            if g: return g
            time.sleep(0.5)
        return []

    # the lists on the owner's pages
    def phone_app_list(self, name):
        """Connections, Phone app: the names under Devices with notifications on."""
        self.settings(name, "Connections")
        return self.js("""const c = page.locator('.card', {has: page.getByRole('heading', {name: 'Phone app', exact: true})}); await c.getByText('Secure address (HTTPS)').waitFor();
            return c.locator('ul.list li').evaluateAll((x) => x.map((e) => e.querySelector('.grow').innerText))""", None, name)


# ------------------------------------------------------------------ people and phones
def keep(**more):
    d = json.loads(KEEP.read_text(encoding="utf-8")) if KEEP.exists() else {}
    if more: d.update(more); KEEP.write_text(json.dumps(d, indent=1), encoding="utf-8")
    return d


def password(): return (HOME / "test-panel-password.txt").read_text(encoding="utf-8").strip()
def set_password(new): (HOME / "test-panel-password.txt").write_text(new, encoding="utf-8"); (HOME / "_session.txt").unlink(missing_ok=True)


def secret(who):
    import secrets as s
    d = json.loads(SECRETS.read_text(encoding="utf-8")) if SECRETS.exists() else {}
    if who not in d: d[who] = "Pp-" + s.token_urlsafe(12) + "!a"; SECRETS.write_text(json.dumps(d), encoding="utf-8")
    return d[who]


def netstat():
    r = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, creationflags=NW).stdout
    return sorted({x.split()[1] for x in r.splitlines() if "LISTENING" in x and x.split()[1].endswith(f":{PORT}")})


@contextlib.contextmanager
def network(w, why):
    """Access from phones and other computers: on only inside this, off again right after (the panel's own long password is set first)."""
    log = BASE / "network-times.txt"; say_ = lambda t: open(log, "a", encoding="utf-8").write(f"{time.strftime('%m-%d %H:%M:%S')} {t}\n")
    if not re.fullmatch(r".{16,}", password()): raise RuntimeError("no long password")
    r = w.get("/api/hub/remote")
    if not r["strong"]: raise RuntimeError("the panel says its password isn't strong")
    w.post("/api/hub/network", {"enabled": True}); w.post("/api/hub/network/apply")
    say_(f"on ({why}); listening: {netstat()}")
    try: yield w.get("/api/hub/remote")
    finally:
        end = time.time() + 60
        while True:
            with contextlib.suppress(Exception):
                kit.session(T).post("/api/hub/network", {"enabled": False}); kit.session(T).post("/api/hub/network/apply")
            if netstat() == [f"127.0.0.1:{PORT}"]: break
            if time.time() > end: say_("STILL ON"); raise RuntimeError(f"remote access is still on: {netstat()}")
            time.sleep(1)
        say_(f"off; listening: {netstat()}"); say("  remote access is off again:", netstat())


def lan_host(remote): return next(a["host"] for a in remote["addresses"] if a["host"] == lan_ip())


def invite_person(w, remote, name, username, grants):
    """An invited person, signed up through their real invite link's page? No: made ready here (the API), unless the test is about it."""
    for p in w.get("/api/hub/users")["people"]:
        if p["name"] == name: w.post("/api/hub/users/remove", {"id": p["id"]})
    r = w.post("/api/hub/users/invite", {"name": name, "grants": grants, "host": lan_host(remote)})
    m.Web().post("/api/invite/accept", {"token": r["url"].split("#invite=")[1], "username": username, "password": secret(username)})
    return next(p["id"] for p in w.get("/api/hub/users")["people"] if p["name"] == name)


def caps(w, preset): return next(p["caps"] for p in w.get("/api/hub/users")["catalog"]["presets"] if p["name"] == preset)


def pair_page(d, owner, phone, person, phone_name):
    """On the owner's page: Remote access & phones, Show a pairing QR code for <person>; the phone opens that link and presses Pair this phone.
    (The code's own address is this PC's on the network; the phone uses the same panel at localhost, where notifications work.)"""
    d.settings(owner, "Connections")
    code = d.js("""await page.getByRole('button', {name: /Remote access & phones/}).first().click(); const r = page.locator('#remote'); await r.getByRole('button', {name: 'Show a pairing QR code'}).waitFor();
        await r.getByLabel('Address the phone uses').selectOption(arg[0]); await r.getByLabel('Whose phone').selectOption({label: arg[1]});
        await r.getByRole('button', {name: 'Show a pairing QR code'}).click(); return r.locator('code.pair-code').innerText()""", [lan_ip(), person], owner)
    d.goto(phone, "#pair=" + code)
    return d.js("""const p = page.locator('#pairing'); await p.getByLabel('Name for this phone').fill(arg); await p.getByRole('button', {name: 'Pair this phone'}).click();
        await p.getByText('Paired ✓').waitFor(); const said = await p.innerText(); await p.getByRole('button', {name: /^Continue/}).click(); await page.locator('#app').waitFor({state: 'visible'}); return said""", phone_name, phone)


def paired(w): return [[x["name"], x.get("user_id")] for x in w.get("/api/hub/remote")["devices"]]


def push_list(w): return [[x["name"], x["who"]] for x in w.get("/api/hub/phone")["devices"]]


# ------------------------------------------------------------------ the friends' side
ASKED = [0.0]


def ask_to_join(sid, name):
    """A friend asks to be let in, with the invite's code, as the friend's program sends it (one each 10 seconds from an address). Requests still waiting are ignored first (a second one of the same name says nothing)."""
    import base64, ssl
    w = kit.session(T); link = invite(w, sid); c = link.split("#")[1].split("/")[0].removeprefix("craft-conductor-"); secret_ = base64.urlsafe_b64decode(c + "=" * (-len(c) % 4)).decode().split("|")[2]
    for x in w.get("/api/join-requests", sid=sid)["requests"]: w.post("/api/join-requests/answer", {"name": x["name"], "allow": False}, sid=sid)
    ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE  # (its certificate is its own: the real program checks the fingerprint)
    time.sleep(max(0, 11 - (time.time() - ASKED[0])))
    r = urllib.request.Request(f"https://127.0.0.1:{SHARE}/join/{secret_}/request", data=json.dumps({"name": name}).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx)).open(r, timeout=15) as x: a = json.load(x)
    ASKED[0] = time.time(); say(f"  {name} asks to join: {a}")
    if a.get("result") != "asked": raise RuntimeError(f"the request wasn't taken: {a}")


def invite_code(sid): return invite(kit.session(T), sid, code=True)


def no_devices(w):
    """No notifications left on for devices of an earlier (or stopped) run."""
    for x in w.get("/api/hub/phone")["devices"]: w.post("/api/hub/phone/remove", {"id": x["id"]})


def applog(n=4000):
    """Craft Conductor's own log file."""
    f = HOME / ".craft-conductor" / "craft-conductor.log"
    return f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""


# ------------------------------------------------------------------ the command window, and starting the panel without signing in
def command(*args):
    """craft-conductor <args> with this home, its output read through a pipe. Never web-password --set or --pin: on Windows they crash, and the
    program then shows a message box on the owner's screen (12-28, 13:12)."""
    if "--set" in args or "--pin" in args: raise RuntimeError("opens a window on this PC")
    r = subprocess.run([str(EXE), *args], env=kit.env(T), cwd=str(HOME), capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=NW, timeout=120)
    return {"exit": r.returncode, "said": (r.stdout + r.stderr).strip()}


def window(line, wait_s=14):
    """A command typed in a command window (cmd.exe, in a console nobody sees): what the window shows under it. Only commands that ask nothing."""
    if not re.fullmatch(r"--version|web-password( --reset)?|notice|uninstall", line): raise RuntimeError(f"not in a window on this PC: {line}")
    out = OUT / "window.json"; out.unlink(missing_ok=True)
    subprocess.run([sys.executable, str(TOOLS / "typed.py"), str(out), json.dumps([[2, "cls"], [1, rf".\{EXE.name} {line}"], [wait_s, "rem end"]]), "window"], env=kit.env(T), cwd=str(EXE.parent), creationflags=NW, timeout=150)
    s = json.loads(out.read_text(encoding="utf-8")); out.unlink(); s = s[2].split(line, 1)[-1].strip(); return re.sub(r"\n?>\s*$", "", s).strip()


def start_panel(wait_s=90):
    """As kit.up, but it doesn't sign in (after web-password --reset the kept password isn't the panel's any more)."""
    if kit.pid(T) and kit.alive(kit.pid(T)): raise RuntimeError("it runs already")
    with open(BASE / "panel.out", "ab") as f:
        p = subprocess.Popen([str(EXE), "start", "--no-browser", "--web-port", str(PORT)], env=kit.env(T), stdout=f, stderr=f, stdin=subprocess.DEVNULL, creationflags=NW | 0x200)
    (BASE / "panel.pid").write_text(str(p.pid)); end = time.time() + wait_s
    while True:
        try: return m.Web().get("/api/auth")
        except OSError:
            if time.time() > end or p.poll() is not None: raise RuntimeError("the panel didn't come up")
            time.sleep(1)


def stop_panel(w):
    p = kit.pid(T); w.post("/api/hub/quit"); end = time.time() + 120
    while kit.alive(p):
        if time.time() > end: raise RuntimeError("the panel still runs")
        time.sleep(1)
    (HOME / "_session.txt").unlink(missing_ok=True); say("  the panel is closed")


def choose_password(d, name, new):
    """The page's own window for a password (it comes by itself while the password is PASSWORD); the kept password goes with it."""
    d.js("""const s = page.locator('#security'); await s.waitFor(); await s.locator('input[type=password]').first().fill(arg); await s.locator('input[type=password]').nth(1).fill(arg);
        await s.getByRole('button', {name: 'Save', exact: true}).click(); await s.waitFor({state: 'detached'})""", new, name); set_password(new)


def new_password():
    import secrets as s
    return "Test-" + s.token_urlsafe(12) + "!a"


def own_password_again():
    """After web-password --reset (or a script that stopped in between): the panel gets a long password again, whatever it has now."""
    with contextlib.suppress(Exception):
        w = kit.session(T)
        if w.get("/api/hub/remote")["strong"]: return True
    w = m.Web("PASSWORD"); new = new_password(); w.post("/api/auth/change", {"mode": "password", "secret": new}); set_password(new); return kit.session(T).get("/api/hub/remote")["strong"]
