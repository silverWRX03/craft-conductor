// What the friend's page says about the servers joined before, and about old files (see test_ui_join_told.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const [url, language, shot] = process.argv.slice(2);
  const errors = [];
  const page = await browser.newPage({ viewport: { width: 390, height: 1000 } });
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript((code) => localStorage.setItem('craft-conductor-lang', code), language);
  await page.goto(url);
  const state = (name) => page.locator('li').filter({ has: page.locator('strong').getByText(name, { exact: true }) }).locator('[data-code]');
  const said = {};
  for (const name of ['Works', 'Expired', 'Replaced', 'Ran out', 'Away']) {
    await state(name).and(page.locator('.tag')).waitFor({ timeout: 30000 });
    said[name] = await state(name).innerText();
  }
  said.wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  if (shot) await page.screenshot({ path: shot + '-list.png', fullPage: true });
  await page.locator('li').filter({ has: page.locator('strong').getByText('Works', { exact: true }) }).locator('button').click();
  await page.locator('form button[type=submit]').click();
  const old = page.locator('#results .notice').filter({ hasText: 'HandMod-1.0.jar' });
  await old.waitFor({ timeout: 30000 });
  said.old = await old.innerText();
  if (shot) await old.screenshot({ path: shot + '-old.png' });
  assert.deepEqual(errors, []);
  console.log(JSON.stringify(said));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
