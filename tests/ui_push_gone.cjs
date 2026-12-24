// A dead push address is made again (see test_ui_push_gone.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
let browser;
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const [base, scenario, dead, fresh, p256dh, auth] = process.argv.slice(2);
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [], handedIn = [];
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  // The browser's push service, as a stand-in: it keeps handing out the dead subscription until that's dropped.
  await context.addInitScript(({ scenario, dead, fresh, p256dh, auth }) => {
    localStorage.setItem('craft-conductor-sounds', 'off');
    let permission = scenario === 'press-turn-on' ? 'default' : 'granted', made = 0, current = null;
    Object.defineProperty(Notification, 'permission', { get: () => permission });
    Notification.requestPermission = async () => (permission = 'granted');
    const sub = (endpoint) => ({ endpoint, options: { applicationServerKey: null }, toJSON: () => ({ endpoint, keys: { p256dh, auth } }),
      unsubscribe: async () => { if (scenario !== 'never-lets-go') current = null; return true; } });
    const kept = scenario === 'answer-lost' ? 'test-push-address' : null;  // (as a browser has it after a reload)
    current = sub((kept && localStorage.getItem(kept)) || dead);
    const reg = { pushManager: { getSubscription: async () => current,
      subscribe: async () => { current = current || sub(`${fresh}${++made}`); if (kept) localStorage.setItem(kept, current.endpoint); return current; } } };
    navigator.serviceWorker.getRegistration = async () => reg;
    navigator.serviceWorker.register = async () => reg;
    Object.defineProperty(navigator.serviceWorker, 'ready', { get: () => Promise.resolve(reg) });
  }, { scenario, dead, fresh, p256dh, auth });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('request', (r) => { if (r.url().endsWith('/api/hub/phone/subscribe')) handedIn.push(JSON.parse(r.postData()).endpoint); });

  if (scenario === 'answer-lost') {  // (the new address arrives, its answer doesn't)
    await page.route('**/api/hub/phone/subscribe', async (route) => {
      if (JSON.parse(route.request().postData()).endpoint === dead) return route.continue();
      await route.fetch();
      return route.abort();
    });
  }
  if (scenario === 'invited') {
    assert.equal((await page.request.post(base + '/api/login', { data: { username: 'sam', password: 'Sam-Strong-Pass-4' }, headers: H })).status(), 200);
  } else {
    assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
    assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'password', secret: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  }
  await page.goto(base + '/#craft-conductor');
  if (scenario !== 'invited') await page.getByRole('button', { name: 'Sounds & notifications', exact: true }).click();
  const on = page.getByText('✓ Notifications are on for this device.');
  const turnOn = page.getByRole('button', { name: 'Turn on notifications here', exact: true });
  const said = (text) => page.locator('#toasts .toast', { hasText: text });
  if (scenario === 'removed') {  // (it stays off however often the page opens, until someone turns it on: #605)
    await turnOn.waitFor({ timeout: 20000 });
    await page.reload();
    await page.getByRole('button', { name: 'Sounds & notifications', exact: true }).click();
    await turnOn.waitFor({ timeout: 20000 });
    assert.equal(await on.count(), 0);
  }
  if (scenario === 'answer-lost') {
    const was = () => page.evaluate(() => localStorage.getItem('craft-conductor-push-was'));
    for (let i = 0; i < 200 && handedIn.length < 2; i++) await page.waitForTimeout(100);
    assert.deepEqual(handedIn, [dead, `${fresh}1`]);
    assert.equal(JSON.parse(await was()).endpoint, dead);
    await page.reload();
    await page.getByRole('button', { name: 'Sounds & notifications', exact: true }).click();
    await on.waitFor({ timeout: 20000 });
    assert.equal(await was(), null);
    assert.equal(handedIn.length, 2);
  }
  if (scenario === 'off-and-on') {  // (another address, the same choices: #606)
    await page.getByRole('button', { name: 'Turn off', exact: true }).click();
    await said('Notifications are off for this device').waitFor({ timeout: 20000 });
  }
  if (scenario === 'press-turn-on' || scenario === 'removed' || scenario === 'off-and-on') {
    await turnOn.click();
    await said('Notifications are on for this device').waitFor({ timeout: 20000 });
  }
  if (scenario === 'never-lets-go') {
    // By itself when the page opens, then with a press: handed in twice each time, never more, and it's said.
    await turnOn.waitFor({ timeout: 20000 });
    assert.deepEqual(handedIn.splice(0), [dead, dead]);
    await turnOn.click();
    await said('push address that has stopped working').waitFor({ timeout: 20000 });
    await page.waitForTimeout(500);
    assert.deepEqual(handedIn, [dead, dead]);
    await turnOn.waitFor({ timeout: 20000 });
  } else {
    await on.waitFor({ timeout: 20000 });
    if (scenario === 'background') {  // (a notification finds the address dead while the page is open)
      const r = await page.evaluate(async (endpoint) => (await (await fetch('/api/hub/phone/test', { method: 'POST',
        headers: { 'X-CRAFT-CONDUCTOR': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ endpoint }) })).json()), dead);
      assert.equal(r.ok, false);
    }
    if (scenario === 'page-load' || scenario === 'invited') assert.deepEqual(handedIn, [dead, `${fresh}1`]);  // (no press)
    await page.getByRole('button', { name: 'Send a test', exact: true }).click();
    await said(/^.?Sent: it should appear in a moment/).waitFor({ timeout: 20000 });
    assert.equal(await page.locator('#toasts .toast.bad').count(), 0);
    await on.waitFor({ timeout: 20000 });
    if (scenario !== 'press-turn-on') {  // (its choices, for the new address)
      const crash = page.getByLabel('A server crashed, stopped unexpectedly or wouldn\'t start');
      assert.equal(await crash.isChecked(), true);
      assert.equal(await page.getByLabel('The server keeps lagging').isChecked(), false);
      await crash.click();
      const prefs = () => page.evaluate(async (endpoint) => (await (await fetch('/api/hub/phone/prefs', { method: 'POST',
        headers: { 'X-CRAFT-CONDUCTOR': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ endpoint }) })).json()), scenario === 'removed' ? dead : `${fresh}1`);
      const saved = async (kinds) => {
        const end = Date.now() + 20000;
        while (String((await prefs()).kinds) !== String(kinds) && Date.now() < end) await page.waitForTimeout(100);
        assert.deepEqual((await prefs()).kinds, kinds);
      };
      await saved(['status']);
      await crash.click();
      await saved(['crash', 'status']);
      assert.equal((await prefs()).yours, true);
    }
  }
  assert.deepEqual(errors, []);
  await browser.close();
})().catch(async (e) => { console.error(e); if (browser) await browser.close().catch(() => null); process.exit(1); });
