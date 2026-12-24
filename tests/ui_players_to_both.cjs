// A mod for players set to Both or Server in Manage Mods (see test_one_mod_list.py): friends keep the one set
// to Both all the time (#627); the one set to Server leaves their download.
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
  const friends = async () => Object.fromEntries((await (await page.request.get(base + '/api/servers/alpha/client')).json()).pack.mods
    .map((m) => [m.name, m.side]));
  assert.deepEqual(await friends(), { 'Good Mod': 'both', 'Mini Map': 'client', 'Tool Tips': 'client' });

  // What friends would get after each thing the page sends.
  const seen = [];
  await page.route(/\/api\/servers\/alpha\/(client|mods\/(add|side))$/, async (route) => {
    const r = await route.fetch();
    if (route.request().method() === 'POST') seen.push([route.request().url().split('/alpha/')[1], await friends()]);
    await route.fulfill({ response: r });
  });
  await page.goto(base + '/#s/alpha/mods');
  await page.locator('[data-mod-summary="mods"]').getByRole('button', { name: 'Manage Mods', exact: true }).click({ timeout: 20000 });
  const drawer = page.locator('.mod-manager-drawer');
  await drawer.waitFor();
  const set = async (name, from, to) => {
    const row = drawer.locator('.mod-manager-row').filter({ has: page.locator('.mod-manager-name > strong', { hasText: name }) });
    await row.getByRole('button', { name: `${name}: ${from}` }).click({ timeout: 20000 });
    await page.getByRole('menu', { name: 'Where it goes' }).getByRole('menuitemradio', { name: new RegExp(`^${to}`) }).click();
    await page.locator('#toasts .toast', { hasText: `${name}: ${to}. It's installed with the next update.` }).waitFor({ timeout: 20000 });
    await row.getByRole('button', { name: `${name}: ${to}` }).waitFor({ timeout: 20000 });
    assert.equal(await row.count(), 1, 'one row for it');
  };
  await set('Mini Map', 'Players', 'Both');
  assert.ok(seen.length && seen.every(([, mods]) => 'Mini Map' in mods), JSON.stringify(seen));
  assert.deepEqual(await friends(), { 'Good Mod': 'both', 'Mini Map': 'both', 'Tool Tips': 'client' });
  await set('Tool Tips', 'Players', 'Server');
  assert.deepEqual(await friends(), { 'Good Mod': 'both', 'Mini Map': 'both' });
  assert.deepEqual(errors, []);
  await browser.close();
  console.log('OK');
})().catch((e) => { console.error(e); process.exit(1); });
