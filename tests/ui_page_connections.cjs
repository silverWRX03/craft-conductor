// The Servers page in a browser with nothing kept from before (see test_web_keepalive.py): prints how many
// requests it made, so the test can compare them with the connections the control panel took.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const [base] = process.argv.slice(2);
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('requestfailed', (r) => errors.push(`${r.url()}: ${r.failure() && r.failure().errorText}`));
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  let requests = 0;
  page.on('request', () => { requests++; });
  await page.goto(base + '/#servers', { waitUntil: 'networkidle' });
  await page.locator('.card', { hasText: 'Alpha' }).first().waitFor();
  assert.deepEqual(errors, []);
  await browser.close();
  console.log(requests);
})().catch((e) => { console.error(e); process.exit(1); });
