// A friend's setup that fails and is tried again (see test_ui_join_again.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const errors = [];
  const page = await browser.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(process.argv[2]);
  const go = page.locator('form button[type=submit]');
  const rows = page.locator('#extras-list > ul > li');
  await rows.nth(1).waitFor({ timeout: 30000 });
  await page.locator('input[name=launcher]').first().check();
  await go.click();
  await page.getByRole('button', { name: 'Continue' }).click({ timeout: 30000 });
  await page.locator('#results .tag.bad').first().waitFor({ timeout: 30000 });
  // What the friend said yes to: the mod is gone from the list, the resource pack is there and off.
  assert.equal(await rows.filter({ hasText: 'Mini Map' }).count(), 0);
  assert.equal(await rows.filter({ hasText: 'Faithful' }).locator('input[type=checkbox]').isChecked(), false);
  await go.click({ timeout: 5000 });   // ("close Minecraft, then update again")
  await page.getByRole('button', { name: "← Servers you've joined" }).click();   // (not now: the setup has begun)
  await page.waitForFunction(() => document.querySelector('#log').textContent && !document.querySelector('#results .tag'), null, { timeout: 5000 });
  await page.locator('#results .tag.ok').first().waitFor({ timeout: 30000 });
  assert.equal(await page.locator('#results .tag.bad').count(), 0);
  assert.equal(await go.isDisabled(), true);   // (it's done)
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
