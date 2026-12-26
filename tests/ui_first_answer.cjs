// The page's first question to Craft Conductor gets lost (#678; see test_ui_first_answer.py): it's asked again until there's
// an answer, two at once at most, and the page opens by itself. When it takes longer, the page says so, in its language.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2], errors = [];
  const said = 'Craft Conductor no respondió. Comprueba la conexión de este dispositivo y vuelve a intentarlo.';

  let signingIn = Promise.resolve();  // (one after another: more than five at once are refused, as a guard against guessing)
  // A page whose first question goes as `answer(n)` says: true, it's passed on; else it's lost. Each in a browser of its own.
  const visit = async (answer, { signedIn = true } = {}) => {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const signIn = () => (signingIn = signingIn.then(() => context.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: { 'X-CRAFT-CONDUCTOR': '1' } })));
    if (signedIn) assert.equal((await signIn()).status(), 200);
    await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); localStorage.setItem('craft-conductor-lang', 'es'); });
    const page = await context.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    const seen = { page, asked: [], atOnce: 0, now: 0 };
    await page.route(/\/api\/hub(\?|$)/, async (route) => {
      if (await page.locator('#app').isVisible()) return route.continue();  // (open: from here on it's the page's usual asking)
      seen.asked.push(Date.now());
      seen.atOnce = Math.max(seen.atOnce, ++seen.now);
      const how = await answer(seen.asked.length);
      seen.now--;
      return how === true ? route.continue() : how ? route.fulfill(how) : route.abort('connectionreset');
    });
    await page.goto(base + '/');
    // What comes after the answer, counted.
    await page.evaluate(() => {
      window.ran = { registerWorker: 0, route: 0, pushSync: 0, setupBell: 0 };
      for (const name of Object.keys(window.ran)) { const real = window[name]; window[name] = (...a) => { window.ran[name]++; return real(...a); }; }
    });
    seen.ran = () => page.evaluate(() => window.ran);
    seen.shows = (what) => page.locator(what).isVisible();
    seen.card = page.locator('#pairing');
    return seen;
  };
  const opened = { registerWorker: 1, route: 1, pushSync: 1 };
  const spaced = (v) => v.asked.slice(1).every((at, i) => at - v.asked[i] >= 2500);
  const hold = () => { let let_go; const p = new Promise((ok) => { let_go = ok; }); return [p, let_go]; };

  const parts = {
    async lostOnce() {
      const v = await visit((n) => n > 1);
      await v.page.locator('#app').waitFor({ timeout: 20000 });
      assert.equal(await v.card.count(), 0);
      assert.equal(v.asked.length, 2);
      await v.page.waitForTimeout(4000);
      const { setupBell, ...ran } = await v.ran();
      assert.deepEqual(ran, opened);
    },
    async lostForLonger() {
      const v = await visit((n) => n > 4);
      await v.card.waitFor({ timeout: 25000 });
      assert.equal(await v.card.locator('p').innerText(), said);
      await v.page.locator('#app').waitFor({ timeout: 25000 });
      assert.equal(await v.card.count(), 0);
      assert.equal(await v.shows('#login'), false);
      assert.ok(spaced(v) && v.atOnce === 1, JSON.stringify(v.asked));
      const { setupBell, ...ran } = await v.ran();
      assert.deepEqual(ran, opened);
    },
    async neverAnswered() {  // (no error either, #567)
      const [never] = hold();
      const v = await visit(() => never);
      await v.card.waitFor({ timeout: 25000 });
      assert.equal(await v.card.locator('p').innerText(), said);
      await v.page.waitForTimeout(12000);
      assert.equal(v.asked.length, 2);
    },
    async oneNeverAnswered() {  // (and everything else is)
      const [never] = hold();
      const v = await visit((n) => n > 1 || never);
      await v.page.locator('#app').waitFor({ timeout: 20000 });
      assert.equal(await v.card.count(), 0);
      await v.page.waitForTimeout(9000);
      assert.equal(v.asked.length, 2);
      const { setupBell, ...ran } = await v.ran();
      assert.deepEqual(ran, opened);
    },
    async slowAnswers() {  // (each takes 9 seconds: the first one's opens the page)
      const v = await visit(() => new Promise((ok) => setTimeout(() => ok(true), 9000)));
      await v.card.waitFor({ timeout: 25000 });
      await v.page.locator('#app').waitFor({ timeout: 25000 });
      assert.ok(Date.now() - v.asked[0] < 15000, 'the first answer was not the one');
      assert.equal(await v.card.count(), 0);
      await v.page.waitForTimeout(9000);
      assert.equal(v.asked.length, 2);
      const { setupBell, ...ran } = await v.ran();
      assert.deepEqual(ran, opened);
    },
    async refused() {  // (it answers, but not with the page's: its own words)
      const v = await visit(() => ({ status: 500, contentType: 'application/json', body: '{"error": "the server didn\'t say why"}' }));
      await v.card.waitFor({ timeout: 25000 });
      assert.match(await v.card.locator('p').innerText(), /the server didn't say why/);
    },
    async signedOut() {
      const v = await visit((n) => n > 1, { signedIn: false });
      await v.page.locator('#login').waitFor({ timeout: 20000 });
      await v.page.waitForTimeout(7000);
      assert.equal(v.asked.length, 2, 'asked again while signed out');
      assert.equal(await v.card.count(), 0);
      assert.equal(await v.shows('#login'), true);
      // Signing in, with the first question after it never answered: twice Sign in, one page, and the second one opens it.
      const from = v.asked.length;
      const [never] = hold();
      await v.page.unroute(/\/api\/hub(\?|$)/);
      let asked = 0;
      await v.page.route(/\/api\/hub(\?|$)/, async (route) => {
        if (await v.page.locator('#app').isVisible()) return route.continue();
        if (++asked === 1) await never;
        return route.continue();
      });
      const before = await v.ran();
      for (let i = 0; i < 2; i++) {
        await v.page.locator('#login-password').fill('PASSWORD');
        const done = v.page.waitForResponse((r) => r.url().endsWith('/api/login'));
        await v.page.locator('#login-form button[type=submit]').click();
        assert.equal((await done).status(), 200);
        await v.page.waitForTimeout(500);
      }
      await v.page.locator('#app').waitFor({ timeout: 5000 });
      await v.page.waitForTimeout(4000);
      const after = await v.ran();
      assert.equal(asked, 2);
      assert.equal(after.registerWorker - before.registerWorker, 1);
      assert.equal(after.pushSync - before.pushSync, 1);
      assert.equal(after.route - before.route, 1);
      assert.equal(from, 2);
    },
    async linkMeanwhile() {  // (a pairing link opened in the same tab: a late answer leaves its page alone)
      const [late, let_go] = hold();
      const v = await visit(() => late.then(() => true));
      for (let i = 0; i < 400 && !v.asked.length; i++) await v.page.waitForTimeout(50);  // (its question is on its way)
      await v.page.evaluate(() => { location.hash = '#pair=ABCD-EFGH-JKLM'; });
      const pairing = v.page.getByRole('button', { name: 'Vincular este teléfono' });
      await pairing.waitFor({ timeout: 20000 });
      let_go();
      await v.page.waitForTimeout(4000);
      assert.equal(await pairing.isVisible(), true);
      assert.equal(await v.shows('#app'), false);
      assert.equal(v.asked.length, 1);
    },
    async linkOverTheMessage() {
      const v = await visit(() => false);
      await v.card.waitFor({ timeout: 25000 });
      await v.page.evaluate(() => { location.hash = '#pair=ABCD-EFGH-JKLM'; });
      const pairing = v.page.getByRole('button', { name: 'Vincular este teléfono' });
      await pairing.waitFor({ timeout: 10000 });
      const asked = v.asked.length;
      await v.page.waitForTimeout(7000);
      assert.equal(await pairing.isVisible(), true);
      assert.equal(await v.card.count(), 1);
      assert.ok(v.asked.length <= asked + 1, 'it goes on asking behind the page');
    },
  };
  const only = process.env.CRAFT_UI_PART;  // (one part by itself, to look into it)
  await Promise.all(Object.entries(parts).filter(([name]) => !only || name === only).map(([name, part]) => part().catch((e) => {
    e.message = `${name}: ${e.message}`;
    throw e;
  })));
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
