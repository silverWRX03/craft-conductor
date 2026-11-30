// A failed setup opened again (see test_ui_setup_reopened.py, #359): its own mod file and its name are
// on the form, and taking the file off sends it as one to take out of the server (not to add again).
// Prints what Create my server sent, as JSON, on its last line.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [];
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
  await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'password', secret: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  let sent = null;  // (Create my server: what it asks for, answered here instead of setting the server up)
  await page.route(/\/api\/servers\/main\/setup(\?|$)/, (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    sent = route.request().postDataJSON();
    return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ error: 'not in this test' }) });
  });

  await page.goto(base + '/#s/main/setup');
  const name = page.getByLabel('Server name (shown in the server list)');
  await name.waitFor({ timeout: 20000 });
  assert.equal(await name.inputValue(), 'Weekend Survival');
  await page.getByRole('button', { name: /Manage Mods/ }).first().click();
  const row = page.locator('.mod-manager-row', { hasText: 'my-own-mod-1.0.jar' });
  await row.waitFor();
  await row.getByRole('button', { name: /Remove/ }).first().click();
  await row.waitFor({ state: 'detached' });
  await page.keyboard.press('Escape');
  await page.getByLabel(/I accept the/).check();
  await page.getByRole('button', { name: 'Create my server' }).click();
  for (let i = 0; i < 100 && !sent; i++) await page.waitForTimeout(100);
  assert.ok(sent, 'Create my server sent nothing');
  assert.deepEqual(errors, []);
  await browser.close();
  console.log(JSON.stringify({ remove_local: sent.remove_local, local_mods: sent.local_mods, motd: sent.motd }));
})().catch((e) => { console.error(e); process.exit(1); });
