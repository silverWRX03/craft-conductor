// On a phone, Sounds & notifications → Notifications is where push notifications are turned on (see
// test_ui_notifications_place.py, #332): the owner looked there and found only the browser-tab switch.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [];
  const context = await browser.newContext({ viewport: { width: 390, height: 760 }, isMobile: true, hasTouch: true, reducedMotion: 'reduce' });
  await context.addInitScript(() => {
    localStorage.setItem('craft-conductor-sounds', 'off');
    localStorage.setItem('craft-conductor-phone-banner-plain', String(Date.now() + 1e9));
  });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'password', secret: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  await page.goto(base + '/#craft-conductor');
  await page.getByRole('button', { name: 'Sounds & notifications', exact: true }).click();
  const card = page.locator('.card', { has: page.getByRole('heading', { name: 'Notifications', exact: true }) });
  await card.getByText(/even when Craft Conductor is closed/).waitFor({ timeout: 20000 });
  assert.equal(await card.getByRole('button', { name: 'Turn on notifications here' }).count(), 1);
  assert.equal(await page.getByText('Notify me in this browser').count(), 0);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
