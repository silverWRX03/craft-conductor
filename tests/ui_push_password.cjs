// A new password, and the notifications of the browser it was changed in (see test_ui_push_password.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const [base, p256dh, auth, pairing] = process.argv.slice(2);
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [];
  let owner = 'Owner-Strong-Pass-1', n = 1;
  // A browser of its own, with a stand-in for its push service. `address`: the subscription it has (null: none).
  const open = async (address, permission, signIn) => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await context.addInitScript(({ address, permission, p256dh, auth }) => {
      localStorage.setItem('craft-conductor-sounds', 'off');
      window.asked = 0; window.made = 0;
      Object.defineProperty(Notification, 'permission', { get: () => permission });
      Notification.requestPermission = async () => { window.asked++; return permission; };
      const of = (endpoint) => ({ endpoint, options: { applicationServerKey: null },
        toJSON: () => ({ endpoint, keys: { p256dh, auth } }), unsubscribe: async () => { sub = null; return true; } });
      let sub = address ? of(address) : null;
      const reg = { pushManager: { getSubscription: async () => sub, subscribe: async () => { window.made++; return (sub = of('https://fcm.googleapis.com/fcm/send/made')); } } };
      navigator.serviceWorker.getRegistration = async () => reg;
      navigator.serviceWorker.register = async () => reg;
      Object.defineProperty(navigator.serviceWorker, 'ready', { get: () => Promise.resolve(reg) });
    }, { address, permission, p256dh, auth });
    const page = await context.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    page.handed = 0;
    page.on('request', (r) => { if (r.url().endsWith('/api/hub/phone/subscribe')) page.handed++; });
    const r = await page.request.post(base + signIn[0], { data: signIn[1], headers: H });
    assert.equal(r.status(), 200, await r.text());
    await page.goto(base + '/#craft-conductor');
    await page.locator('#app').waitFor({ state: 'visible' });
    await page.evaluate(() => pushSync());
    await page.evaluate(() => { window.sameLoad = true; });
    return page;
  };
  const post = (page, path, data) => page.request.post(base + path, { data, headers: H });
  const isOn = async (page, address) => {
    const r = await post(page, '/api/hub/phone/prefs', { endpoint: address });
    return r.status() === 200 && (await r.json()).yours;
  };
  const comesOn = async (page, address, what) => {
    const deadline = Date.now() + 15000;
    while (!(await isOn(page, address))) {
      assert.ok(Date.now() < deadline, what);
      await page.waitForTimeout(200);
    }
    assert.equal(await page.evaluate(() => window.sameLoad), true, 'without a reload');
    assert.equal(await page.evaluate(() => window.asked), 0, 'without asking for permission');
  };
  const signedIn = () => ['/api/login', { password: owner }];
  // Sign-in & security → Change.
  const change = async (page) => {
    owner = `Owner-Strong-Pass-${++n}`;
    await page.evaluate(() => { showSecurity(); });
    const box = page.locator('#security');
    await box.locator('input[type=password]').nth(0).fill(owner);
    await box.locator('input[type=password]').nth(1).fill(owner);
    await box.getByRole('button', { name: 'Save', exact: true }).click();
    await box.waitFor({ state: 'detached' });
    await page.waitForTimeout(1500);
  };
  const A = 'https://fcm.googleapis.com/fcm/send/';

  // On here: on again after the change, by itself.
  let page = await open(A + 'on', 'granted', signedIn());
  assert.ok(await isOn(page, A + 'on'));
  await change(page);
  await comesOn(page, A + 'on', 'on again after a new password');
  console.log('owner: on again');

  // Removed in the list of devices, or turned off here: it stays off.
  const { devices } = await (await page.request.get(base + '/api/hub/phone', { headers: H })).json();
  assert.equal((await post(page, '/api/hub/phone/remove', { id: devices[0].id })).status(), 200);
  await change(page);
  assert.equal(await isOn(page, A + 'on'), false, 'removed: it stays off');
  await page.context().close();
  page = await open(A + 'off', 'granted', signedIn());
  await page.getByRole('button', { name: 'Sounds & notifications', exact: true }).click();
  await page.getByRole('button', { name: /^Turn off/ }).first().click();
  await page.waitForTimeout(500);
  assert.equal(await isOn(page, A + 'off'), false);
  let before = page.handed;
  await change(page);
  assert.equal(await isOn(page, A + 'off'), false, 'turned off: it stays off');
  assert.deepEqual([page.handed - before, await page.evaluate(() => window.made + window.asked)], [0, 0]);
  await page.context().close();
  console.log('switched off: stays off');

  // Never on here: nothing is asked, made or handed in (allowed for this site or not).
  for (const permission of ['default', 'granted', 'denied']) {
    page = await open(null, permission, signedIn());
    await change(page);
    assert.deepEqual([page.handed, await page.evaluate(() => window.made + window.asked)], [0, 0], permission);
    await page.context().close();
  }
  console.log('never on: nothing');

  // Remote access & phones → Set password (from a PIN).
  page = await open(A + 'remote', 'granted', signedIn());
  assert.equal((await post(page, '/api/auth/change', { mode: 'pin', secret: '2468' })).status(), 200);
  await page.evaluate(() => openRemoteAccess());
  owner = `Owner-Strong-Pass-${++n}`;
  await page.locator('#remote').getByLabel('New password').first().fill(owner);
  await page.locator('#remote').getByLabel('Repeat it').first().fill(owner);
  assert.equal(await isOn(page, A + 'remote'), false);
  await page.locator('#remote').getByRole('button', { name: 'Set password', exact: true }).click();
  await comesOn(page, A + 'remote', 'on again after Set password');
  await page.context().close();
  console.log('remote access: on again');

  // Someone invited changes their own.
  page = await open(A + 'sam', 'granted', ['/api/login', { username: 'sam', password: 'Sam-Strong-Pass-4' }]);
  assert.ok(await isOn(page, A + 'sam'));
  await page.getByLabel('Current password').fill('Sam-Strong-Pass-4');
  await page.getByLabel('New password').fill('Sam-Strong-Pass-5');
  await page.getByLabel('Repeat it').fill('Sam-Strong-Pass-5');
  const changed = page.waitForResponse((r) => r.url().endsWith('/api/account/password'));
  await page.getByRole('button', { name: 'Change password', exact: true }).click();
  assert.equal((await changed).status(), 200);
  await comesOn(page, A + 'sam', 'on again for someone invited');
  await page.context().close();
  console.log('someone invited: on again');

  // A phone that's still paired turns itself on again when it's opened.
  page = await open(A + 'phone', 'granted', ['/api/pair', { code: pairing, name: 'Phone' }]);
  assert.ok(await isOn(page, A + 'phone'));
  assert.equal((await post(page, '/api/hub/phone/unsubscribe', { endpoint: A + 'phone', signing_out: true })).status(), 200);
  assert.equal(await isOn(page, A + 'phone'), false);
  await page.reload();
  await page.evaluate(() => { window.sameLoad = true; });
  await comesOn(page, A + 'phone', 'on again when the phone is opened');
  console.log('paired phone: on again when opened');
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
