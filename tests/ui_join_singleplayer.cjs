// The friend's page for a single-player game: a game, not a server (see test_ui_join_singleplayer.py, #400).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const errors = [];
  const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(process.argv[2]);
  await page.getByRole('heading', { name: 'Which launchers should have this game?' }).waitFor({ timeout: 20000 });
  assert.equal(await page.getByText('Which launchers should have this server?').count(), 0);
  const box = page.locator('input[name=launcher]').first();
  if (!(await box.isChecked())) await box.check();
  await page.getByRole('button', { name: 'Add to my launchers' }).click();
  await page.locator('#results').getByText('ready').first().waitFor({ timeout: 20000 });
  const done = await page.locator('#results').innerText();
  assert.match(done, /pick “Sky Islands” in your launcher and press Play\. When its mods update, Check for updates/);
  assert.doesNotMatch(done, /joins the server|Servers you've joined|Multiplayer/);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
