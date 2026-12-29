// The words of the page's language, or what the sign-in page asks Craft Conductor first, get lost or aren't answered
// (#686, see test_ui_lost_requests.py): one more try, beside a slow one, and the page never waits for them for long.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
const { AsyncLocalStorage } = require('node:async_hooks');
const opened = new AsyncLocalStorage();  // (the browsers of the part that's running: closed when it's over)
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2], errors = [];
  // As from another device, on a server with a PIN and a passkey.
  const signIn = { ...(await (await fetch(base + '/api/auth')).json()), mode: 'pin', passkeys: true, local: false, default: false };
  const words = /\/i18n\/es\.json$/, auth = /\/api\/auth$/;

  // A page in Spanish whose request for `what` goes as `how(n)` says: 'lost', 'never' (answered), else it's answered.
  const visit = async (what, how, { signedIn = false, at = '/', invited = false, server = '' } = {}) => {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
    opened.getStore().push(context);
    if (signedIn) {
      const r = await context.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: { 'X-CRAFT-CONDUCTOR': '1' } });
      assert.equal(r.status(), 200);
    }
    await context.addInitScript(([name, noPrompt]) => {
      localStorage.setItem('craft-conductor-sounds', 'off');
      localStorage.setItem('craft-conductor-lang', 'es');
      if (noPrompt) sessionStorage.setItem('craft-conductor-password-prompt-dismissed', '1');  // (it takes the cursor when it opens)
      if (name) localStorage.setItem('craft-conductor-sign-in-with-username', '1');
    }, [invited, at !== '/']);
    const page = await context.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    const v = { page, asked: 0, app: page.locator('#app'), password: page.locator('#login-password'), said: () => page.locator('body').innerText() };
    for (const url of [words, auth]) {
      await page.route(url, async (route) => {
        if (url === what) v.since = v.since || Date.now();
        const now = url === what ? await how(++v.asked) : '';
        if (now === 'lost') return route.abort('connectionreset');
        if (now === 'never') return undefined;
        if (url === words) return route.continue();
        return route.fulfill({ json: signIn });
      });
    }
    if (server) await page.route(/\/api\/hub(\?|$)/, async (route) => {  // (a server called that)
      const r = await route.fetch(), hub = await r.json();
      for (const s of hub.servers) if (!s.setup_pending) s.name = server;
      return route.fulfill({ response: r, json: hub });
    });
    await page.goto(base + at, { waitUntil: 'commit' });
    v.waysIn = async () => ({ label: await page.locator('#login-label').innerText(), under: await page.locator('#login-passkey button').allInnerTexts() });
    return v;
  };
  // (Each wait here is a long one: on a busy computer a page can need ten seconds only to load.)
  const first = (how) => (n) => (n === 1 ? how : '');
  const after = (seconds) => () => new Promise((ok) => setTimeout(() => ok(''), seconds * 1000));
  // The first request is never answered, the next one once `let_go` is called.
  const held = () => { let let_go; const p = new Promise((ok) => { let_go = () => ok(''); }); return [(n) => (n === 1 ? 'never' : p), let_go]; };
  const asked = async (v, n) => { for (let i = 0; i < 500 && v.asked < n; i++) await v.page.waitForTimeout(50); assert.equal(v.asked, n); };
  const friend = '¿Te han invitado? Inicia sesión con tu nombre de usuario';
  const all = { label: 'PIN', under: ['Entrar con huella o rostro', friend, 'Emparejar con un código'] };

  const parts = {
    async wordsLost() {  // (they're there before anything is drawn)
      const v = await visit(words, first('lost'), { signedIn: true });
      await v.app.waitFor({ timeout: 60000 });
      assert.doesNotMatch(await v.said(), /Your servers/);
      await v.page.getByText('Tus servidores').first().waitFor({ timeout: 60000 });
      assert.equal(v.asked, 2);
    },
    async wordsLate() {  // (what was typed and picked meanwhile stays)
      const [how, let_go] = held();
      const v = await visit(words, how, { signedIn: true, at: '/#s/main/setup' });
      await v.page.getByRole('button', { name: 'Create my server', exact: true }).waitFor({ timeout: 60000 });
      const typed = v.page.locator('#main input[type=text], #main input:not([type])').first();
      await typed.fill('A Minecraft server');
      const fields = () => v.page.evaluate(() => [...document.querySelectorAll('#main input, #main select, #main textarea')].map((x) => [x.type, x.value, !!x.checked]));
      const picked = await v.page.evaluate(() => {
        const s = [...document.querySelectorAll('#main select')].find((x) => x.offsetParent && !x.disabled && x.options.length > 1);
        s.selectedIndex = s.options.length - 1;  // (only the field: what it changes on the page would draw it again)
        return s.value;
      });
      await typed.focus();
      const before = await fields();
      assert.ok(picked && before.some((x) => x[1] === picked) && before.some((x) => x[1] === 'A Minecraft server'));
      await asked(v, 2);
      let_go();
      await v.page.getByRole('button', { name: 'Crear mi servidor', exact: true }).waitFor({ timeout: 60000 });
      assert.deepEqual(await fields(), before);
      assert.equal(await typed.evaluate((x) => x === document.activeElement), true);
      assert.doesNotMatch(await v.said(), /Skip to main content/);
    },
    async wordsLateOnTheSignInPage() {
      const [how, let_go] = held();
      const v = await visit(words, how);
      await v.page.getByText('Pair with a code').waitFor({ timeout: 60000 });
      await v.password.pressSequentially('12');
      await asked(v, 2);
      let_go();
      await v.page.getByText(friend).waitFor({ timeout: 60000 });
      await v.page.keyboard.type('34');
      assert.deepEqual(await v.waysIn(), all);
      assert.equal(await v.password.inputValue(), '1234');
    },
    async wordsSlow() {  // (each answer takes 9 seconds; a server keeps its name, also when that's one of the app's words)
      const v = await visit(words, after(9), { signedIn: true, server: 'Backups' });
      await v.page.locator('[aria-label="Open Backups"]').waitFor({ timeout: 60000 });
      await v.page.getByText('Tus servidores').first().waitFor({ timeout: 60000 });
      await v.page.locator('[aria-label="Abrir Backups"]').waitFor({ timeout: 60000 });
      assert.equal(v.asked, 2);
    },
    async noWordsAtAll() {
      const v = await visit(words, () => 'never', { signedIn: true });
      await v.app.waitFor({ timeout: 60000 });
      await v.page.waitForTimeout(18000);
      assert.match(await v.said(), /Your servers/);
      assert.equal(v.asked, 2);
    },
    async signInLost() {
      const v = await visit(auth, first('lost'));
      await v.page.getByText('Emparejar con un código').waitFor({ timeout: 60000 });
      assert.deepEqual(await v.waysIn(), all);
      assert.notEqual(await v.page.locator('#login-hint').innerText(), '');
      assert.equal(v.asked, 2);
    },
    async signInLate() {  // (someone with a username: the cursor doesn't go there from the password they're typing)
      const [how, let_go] = held();
      const v = await visit(auth, how, { invited: true });
      await v.password.waitFor({ timeout: 60000 });
      await v.password.pressSequentially('12');
      await asked(v, 2);
      let_go();
      await v.page.getByText('Emparejar con un código').waitFor({ timeout: 60000 });
      await v.page.keyboard.type('34');
      assert.equal(await v.password.inputValue(), '1234');
      assert.equal(await v.page.locator('#login-username').isVisible(), true);
      assert.equal(await v.page.locator('#login-username').inputValue(), '');
    },
    async signInSlow() {  // (each answer takes 9 seconds)
      const v = await visit(auth, after(9));
      await v.page.getByText('Emparejar con un código').waitFor({ timeout: 60000 });
      assert.deepEqual(await v.waysIn(), all);
    },
    async signInSlower() {  // (it's there without the answer first)
      const v = await visit(auth, after(22));
      await v.page.getByText(friend).waitFor({ timeout: 60000 });
      assert.deepEqual(await v.waysIn(), { label: 'Contraseña', under: [friend] });
      await v.password.pressSequentially('12');
      await v.page.getByText('Emparejar con un código').waitFor({ timeout: 60000 });
      assert.deepEqual(await v.waysIn(), all);
      await v.page.keyboard.type('34');
      assert.equal(await v.password.inputValue(), '1234');
    },
    async signInSlowerInvited() {  // (the username typed, the cursor in the still empty password)
      const v = await visit(auth, after(22)), name = v.page.locator('#login-username');
      await v.page.getByText(friend).click({ timeout: 60000 });
      await v.page.keyboard.type('riley');
      await v.password.click();
      await v.page.getByText('Emparejar con un código').waitFor({ timeout: 60000 });
      await v.page.keyboard.type('12');
      assert.deepEqual([await name.inputValue(), await v.password.inputValue()], ['riley', '12']);
    },
    async signInSlowerByKeyboard() {  // (on the button that's drawn again: it's still the one that Enter presses)
      const v = await visit(auth, after(22));
      await v.page.getByText(friend).focus({ timeout: 60000 });
      await v.page.getByText('Emparejar con un código').waitFor({ timeout: 60000 });
      await v.page.keyboard.press('Enter');
      await v.page.keyboard.type('riley');
      assert.equal(await v.page.locator('#login-username').inputValue(), 'riley');
    },
    async signInNever() {
      const v = await visit(auth, () => 'never');
      await v.page.getByText(friend).waitFor({ timeout: 60000 });
      const waited = (Date.now() - v.since) / 1000;
      assert.ok(waited > 14 && waited < 22, `the page came ${waited} s after it had asked, not 15`);
      assert.deepEqual(await v.waysIn(), { label: 'Contraseña', under: [friend] });
      assert.ok(v.asked === 2 || v.asked === 3, v.asked);  // (the page looks at the version there too, every 15 seconds)
    },
  };
  // The page's own files get lost while it loads (#811): `lost(url, gap, how)` says which; `how`: "script", "stylesheet" or "fetch";
  // `gap`: the first one was taken away less than `wait` ms ago, or none yet.
  const opening = async (lost, wait = 2000, before = null) => {  // (`before`: how many seconds ago it was opened again already)
    const context = await browser.newContext({ viewport: { width: 390, height: 844 } }), page = await context.newPage();
    opened.getStore().push(context);
    const v = { page, opened: 0, asked: 0, really: [], whole: () => page.getByText(friend).waitFor({ timeout: 60000 }) };
    await context.addInitScript(() => localStorage.setItem('craft-conductor-lang', 'es'));
    if (before) await context.addInitScript((ago) => {
      sessionStorage.getItem('craft-conductor-page-lost') || sessionStorage.setItem('craft-conductor-page-lost', JSON.stringify(ago.map((x) => Date.now() - x * 1000)));
    }, before);
    // (a computer that's very busy can lose a file by itself, and then the page rightly opens once more)
    page.on('requestfailed', (r) => {
      const why = (r.failure() || {}).errorText || '';
      if (['script', 'stylesheet'].includes(r.resourceType()) && !/ABORTED|INTERNET_DISCONNECTED/.test(why)) v.really.push(`${new URL(r.url()).pathname} ${why}`);
    });
    v.openedTimes = (n) => assert.ok(v.opened >= n && v.opened <= n + v.really.length, `opened ${v.opened} times, not ${n} (lost by itself: ${v.really.join(', ') || 'nothing'})`);
    let since = 0;
    await page.route((url) => !url.pathname.startsWith('/api/'), (route) => {
      const url = new URL(route.request().url()).pathname, how = route.request().resourceType();
      if (how === 'document') { v.opened++; return route.continue(); }
      if (how === 'fetch') v.asked++;
      if (!lost(url, !since || Date.now() - since < wait, how)) return route.continue();
      since = since || Date.now();
      return route.abort('internetdisconnected');
    });
    await page.goto(base + '/', { waitUntil: 'commit' });
    return v;
  };
  Object.assign(parts, {
    async everyFileLost() {
      const v = await opening((url, gap) => gap);
      await v.whole();
      v.openedTimes(2);
    },
    async firstScriptLost() {
      const v = await opening((url, gap) => gap && url === '/i18n.js');
      await v.whole();
      v.openedTimes(2);
    },
    async styleLost() {
      const v = await opening((url, gap) => gap && url === '/style.css');
      // (a lost one is in the list too, but its rules can't be read)
      await v.page.waitForFunction(() => {
        const there = (s) => { try { return s.cssRules.length > 0; } catch (_) { return false; } };
        return [...document.styleSheets].filter(there).length === 3;
      }, null, { timeout: 60000 });
      await v.whole();
      v.openedTimes(2);
    },
    async onlyWordsLost() {  // (for longer than one more try: the page doesn't open again for them)
      const v = await opening((url, gap) => gap && url === '/i18n/es.json', 3500);
      await v.whole();
      v.openedTimes(1);
    },
    async neverGetsAScript() {  // (something in the browser keeps it away: three more tries, not for ever)
      const v = await opening((url, gap, how) => url === '/pager.js' && how === 'script');
      for (const from = Date.now(); v.opened < 4 && Date.now() - from < 90000;) await v.page.waitForTimeout(250);  // (a slow computer needs its time for each)
      await v.page.waitForTimeout(4000);
      v.openedTimes(4);
    },
    async lostAgainAndAgain() {  // (three times within the minute: again once the minute is over, not never)
      const v = await opening((url, gap) => gap && url === '/app.js', 2000, [300, 55, 40, 20]);
      await v.page.waitForTimeout(3500);
      v.openedTimes(1);
      await v.whole();
      v.openedTimes(2);
    },
    async tenTimesInAnHour() {
      const v = await opening((url) => url === '/app.js', 2000, [3000, 2800, 2600, 2400, 2200, 2000, 1800, 1600, 1400, 1200]);
      await v.page.waitForTimeout(6000);
      assert.deepEqual([v.opened, v.asked], [1, 0]);
    },
    async nothingLost() {
      const v = await opening(() => false);
      await v.whole();
      v.openedTimes(1);
    },
  });
  // Six at a time: every page opens six connections, and Craft Conductor takes 64 (web.py): with all two dozen at once it
  // turned some away, and after three such openings in a minute a page rightly waits for the minute to be over.
  const only = process.env.CRAFT_UI_PART, failed = [];
  const waiting = Object.entries(parts).filter(([name]) => !only || only.split(',').includes(name));
  await Promise.all(Array.from({ length: Number(process.env.CRAFT_UI_AT_ONCE) || 6 }, async () => {
    for (let next; (next = waiting.shift());) {
      const mine = [];
      await opened.run(mine, next[1]).catch((e) => failed.push(`${next[0]}: ${e.message}`));
      await Promise.all(mine.map((context) => context.close()));
    }
  }));
  await browser.close();
  assert.deepEqual(failed, []);
  assert.deepEqual(errors, []);
})().catch((e) => { console.error(e); process.exit(1); });
