// Which memory the friend's page starts with (see test_ui_join_memory.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const errors = [];
  const page = await browser.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(process.argv[2]);
  const memory = page.locator('select[name=memory]');
  await memory.waitFor({ timeout: 30000 });
  const said = { starts: await memory.inputValue(), suggested: await memory.locator('option', { hasText: 'suggested' }).innerText() };
  await page.locator('form button[type=submit]').click();
  await page.locator('#results .tag').waitFor({ timeout: 30000 });
  assert.deepEqual(errors, []);
  console.log(JSON.stringify(said));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
