// A failed modpack setup opened again (see test_ui_setup_reopened_pack.py, #395, #396): the pack mod removed
// by hand stays removed, and the page throws no script error. Prints what Create my server sent, as JSON.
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
  const mod = (pid, name, file) => ({ name, path: `mods/${file}`, source: 'modrinth', project_id: pid, included_on_server: true });
  await page.route(/\/api\/hub\/modpack\/preview/, (route) => route.fulfill({ status: 200, contentType: 'application/json',
    body: JSON.stringify({ mods: [mod('KEEPMODA', 'Keep Mod', 'keep-1.0.jar'), mod('CUTMODAA', 'Cut Mod', 'cut-1.0.jar')], count: 2 }) }));
  let sent = null;
  await page.route(/\/api\/servers\/main\/setup(\?|$)/, (route) => {
    // (the form's choices come after the failed setup's message, as on a slow computer: #396)
    if (route.request().method() !== 'POST') return new Promise((r) => setTimeout(r, 2500)).then(() => route.continue());
    sent = route.request().postDataJSON();
    return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ error: 'not in this test' }) });
  });
  await page.goto(base + '/#s/main/setup');
  await page.getByText(/1 manually removed/).first().waitFor({ timeout: 20000 });
  await page.getByLabel(/I accept the/).check();
  await page.getByRole('button', { name: 'Create my server' }).click();
  for (let i = 0; i < 100 && !sent; i++) await page.waitForTimeout(100);
  assert.ok(sent, 'Create my server sent nothing');
  assert.deepEqual(errors, []);
  await browser.close();
  console.log(JSON.stringify({ modpack_version: sent.modpack_version, modpack_exclude: sent.modpack_exclude }));
})().catch((e) => { console.error(e); process.exit(1); });
