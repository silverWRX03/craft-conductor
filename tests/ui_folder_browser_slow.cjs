// The folder browser with a slow answer (see test_ui_locations.py), as on a phone far away, #451:
// typing in the box while the first folder is still on its way, and New folder… pressed while
// another folder is being opened. Every folder listing here comes 1.5 seconds late.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const [base, elsewhere] = process.argv.slice(2);
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  await page.goto(base + '/#craft-conductor');
  await page.waitForLoadState('networkidle');
  if (await page.locator('#security').count()) {  // (the default password: not now)
    await page.locator('#security').getByRole('button', { name: 'Not now' }).click();
    await page.locator('#security').waitFor({ state: 'detached' });
  }
  await page.getByRole('button', { name: 'Folders', exact: true }).click();
  const card = page.locator('.card', { hasText: 'Where files are kept' });
  await card.waitFor();
  // (only the listings: making a folder answers at once)
  await page.route((url) => url.pathname === '/api/hub/folders', async (route) => {
    await new Promise((done) => setTimeout(done, 1500));
    await route.continue();
  });
  const row = card.locator('.place-row').filter({ has: page.locator('strong', { hasText: /^Exports$/ }) });
  const chooser = page.locator('#folder-browser');
  const box = chooser.locator('input');
  const newFolder = chooser.getByRole('button', { name: 'New folder…' });
  const use = chooser.getByRole('button', { name: 'Use this folder' });

  // In the box, about to type, when the first folder comes: what's typed replaces it.
  await row.getByRole('button', { name: 'Change…' }).click();
  await chooser.waitFor();
  await box.click();
  assert.equal(await box.inputValue(), '');
  await chooser.locator('.folder-row').first().waitFor();  // (the first folder came)
  await page.keyboard.type(elsewhere);
  assert.equal(await box.inputValue(), elsewhere, 'what was typed went on after the folder shown');

  // Opened: until it's there, New folder… and Use this folder wait (they'd act on the folder listed before).
  await chooser.getByRole('button', { name: 'Open', exact: true }).click();
  assert.ok(await newFolder.isDisabled(), 'New folder… could be pressed while another folder was opening');
  assert.ok(await use.isDisabled(), 'Use this folder could be pressed while another folder was opening');
  await newFolder.click({ timeout: 10000 });  // (as soon as it can be)
  await page.locator('.toast-dialog input').fill('Made here');
  await page.locator('.toast-dialog').getByRole('button', { name: 'Make it' }).click();
  await page.waitForFunction(() => document.querySelector('#folder-browser input').value.endsWith('Made here'));
  await chooser.getByRole('button', { name: 'Cancel' }).click();
  await chooser.waitFor({ state: 'detached' });

  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
