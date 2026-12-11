// Removing a pack mod on the setup page checks the pack again, with it left out (#471). argv[3]: the pack's
// source (modrinth or curseforge). Prints the /api/hub/mods/filecheck body that went out after the removal.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2];
  const source = process.argv[3] || 'modrinth';
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [];
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
  await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'password', secret: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  const mod = (pid, name, file) => ({ name, path: `mods/${file}`, source, project_id: pid, included_on_server: true });
  await page.route(/\/api\/hub\/modpack\/preview/, (route) => route.fulfill({ status: 200, contentType: 'application/json',
    body: JSON.stringify({ mods: [mod('KEEPMODA', 'Keep Mod', 'keep-1.0.jar'), mod('CUTMODAA', 'Cut Mod', 'cut-1.0.jar')], count: 2 }) }));
  const checks = [];
  await page.route(/\/api\/hub\/mods\/filecheck/, (route) => {
    if (route.request().method() === 'POST') checks.push(route.request().postDataJSON());
    return route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ error: 'not in this test' }) });
  });
  await page.goto(base + '/#s/main/setup');
  await page.getByRole('button', { name: 'Manage Mods', exact: true }).first().waitFor({ timeout: 20000 });
  await page.waitForTimeout(1500);
  const before = checks.length;
  await page.getByRole('button', { name: 'Manage Mods', exact: true }).first().click();
  await page.waitForTimeout(1500);
  await page.locator('.modal, [role=dialog]').getByRole('button', { name: 'Remove', exact: true }).nth(1).click({ timeout: 5000 });  // (the second row: Cut Mod)
  for (let i = 0; i < 80 && !checks.slice(before).some((b) => (b.modpack_exclude || []).includes('mods/cut-1.0.jar')); i++) await page.waitForTimeout(100);
  const after = checks.slice(before).find((b) => (b.modpack_exclude || []).includes('mods/cut-1.0.jar'));
  assert.ok(after, 'no new check went out with the removed pack mod: ' + JSON.stringify(checks));
  // Undo puts it back: checked again without the exclusion.
  const n = checks.length;
  await page.locator('.toast', { hasText: 'Undo' }).getByRole('button', { name: 'Undo' }).click();
  for (let i = 0; i < 80 && checks.length === n; i++) await page.waitForTimeout(100);
  assert.ok(checks.length > n && !(checks[checks.length - 1].modpack_exclude || []).length, 'Undo did not check again');
  assert.deepEqual(errors, []);
  await browser.close();
  console.log(JSON.stringify({ modpack_exclude: after.modpack_exclude }));
})().catch((e) => { console.error(e); process.exit(1); });


