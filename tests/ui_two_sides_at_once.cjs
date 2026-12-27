// Two mods set to Players in Manage Mods right after each other (see test_one_mod_list.py): the page shows both, also when
// an older answer comes in last.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [];
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, reducedMotion: 'reduce', locale: 'en-US' });
  await context.addInitScript(() => {
    localStorage.setItem('craft-conductor-sounds', 'off');
    localStorage.setItem('craft-conductor-phone-banner-plain', String(Date.now() + 1e9));
  });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'password', secret: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  // The page's look after the first change answers late, after its look that followed the second one (#746).
  let looks = 0;
  await page.route(/\/api\/servers\/alpha\/client$/, async (route) => {
    const first = looks === 1;
    const r = await route.fetch();
    if (first) await new Promise((done) => setTimeout(done, 3000));
    await route.fulfill({ response: r }).catch(() => {});
    if (first) looks = 99;
  });
  await page.goto(base + '/#s/alpha/mods');
  await page.locator('[data-mod-summary="mods"]').getByRole('button', { name: 'Manage Mods', exact: true }).click({ timeout: 20000 });
  const drawer = page.locator('.mod-manager-drawer');
  await drawer.waitFor();
  const pick = async (name) => {
    await drawer.getByRole('button', { name: `${name}: Both` }).click({ timeout: 20000 });
    const looked = page.waitForRequest(/\/api\/servers\/alpha\/client$/);
    looks++;
    await page.getByRole('menu', { name: 'Where it goes' }).getByRole('menuitemradio', { name: /^Players/ }).click();
    await looked;
  };
  await pick('Good Mod');
  await page.waitForTimeout(500);  // (that look has its answer, and it's on its way)
  await pick('Some Mod');
  for (let i = 0; looks !== 99 && i < 200; i++) await page.waitForTimeout(100);
  await page.waitForTimeout(500);
  for (const name of ['Good Mod', 'Some Mod']) await drawer.getByRole('button', { name: `${name}: Players` }).waitFor({ timeout: 5000 });
  assert.deepEqual(errors, []);
  await browser.close();
  console.log('OK');
})().catch((e) => { console.error(e); process.exit(1); });
