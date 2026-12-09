// Signed out from a server's page, the sign-in page's own requests (fingerprint or face sign-in, pairing a
// phone, an invite) go to Craft Conductor itself, not to that server (see test_ui_signed_out_requests.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const login = await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H });
  if (login.status() !== 200) {  // (a later run: the first one set the PIN)
    assert.equal((await page.request.post(base + '/api/login', { data: { password: '2468' }, headers: H })).status(), 200);
  } else {
    assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
  }
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });

  await page.goto(base + '/#s/alpha/dashboard');
  await page.locator('#server-title').getByText('Alpha').waitFor({ timeout: 20000 });
  await page.locator('#logout').click();
  await page.locator('#login').waitFor();

  const asked = [];
  page.on('request', (r) => { const p = new URL(r.url()).pathname; if (p.startsWith('/api/')) asked.push(p); });
  for (const path of ['/api/passkey/options', '/api/pair', '/api/invite']) {
    await page.evaluate((p) => api(p, { method: 'POST', body: {} }).catch(() => null), path);
  }
  assert.deepEqual(asked.filter((p) => p.startsWith('/api/servers/')), []);
  assert.ok(asked.includes('/api/passkey/options') && asked.includes('/api/pair') && asked.includes('/api/invite'), asked.join(' '));
  assert.equal(await page.locator('#login').isVisible(), true);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
