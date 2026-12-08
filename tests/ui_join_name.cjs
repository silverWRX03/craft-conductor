// The friend's page: a second server called "A Minecraft Server" asks for a name, filled in with one that's
// free (see test_ui_join_name.py, #306, #355).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const url = process.argv[2];
  const errors = [];
  const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(url);
  await page.getByText(/You already have a server called “A Minecraft Server” on this computer/).waitFor({ timeout: 20000 });
  assert.equal(await page.getByText(/You already have a server called/).count(), 1, 'one question (#409)');
  assert.equal(await page.locator('input[name=label]').count(), 1, 'one name field (#409)');
  const name = page.getByLabel('Name for this server on this computer');
  assert.equal(await name.inputValue(), 'A Minecraft Server (2)');
  await name.fill("Sam's server");
  await page.getByRole('button', { name: 'Add to my launchers' }).click();
  await page.locator('#results').getByText('ready').first().waitFor({ timeout: 20000 });
  // #410: the page goes by the name the friend gave it, not the server's own
  assert.match(await page.locator('#results').innerText(), /pick “Sam's server” in your launcher/);
  assert.equal(await page.locator('.join-head h1').innerText(), "Sam's server");
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
