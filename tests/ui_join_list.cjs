// What Servers you've joined says about each server, once it's done asking (see test_ui_join_list.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const errors = [];
  const page = await browser.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(process.argv[2]);
  await page.locator('[data-code]').first().waitFor({ timeout: 30000 });
  await page.locator('[data-code]:not(.tag)').first().waitFor({ state: 'detached', timeout: 20000 }).catch(() => {});
  const said = await page.locator('[data-code]').allInnerTexts();
  assert.deepEqual(errors, []);
  console.log(JSON.stringify(said));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
