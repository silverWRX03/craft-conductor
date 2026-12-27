// What the friend's page says to do once it's set up (see test_ui_join_next.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const errors = [];
  const page = await browser.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(process.argv[2]);
  await page.locator('form button[type=submit]').click({ timeout: 30000 });
  const next = page.locator('#results .notice', { hasText: 'Next:' });
  await next.waitFor({ timeout: 30000 });
  const said = await next.innerText();
  assert.deepEqual(errors, []);
  console.log(JSON.stringify(said));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
