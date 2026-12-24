// One mod list (see test_one_mod_list.py): Manage Mods lists the server's mods and the players' together,
// each with its side (Server / Players / Both); the tag's menu changes it; the filter shows one side.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
const path = require('node:path');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2];
  const shots = process.env.CRAFT_UI_SHOTS || '';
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

  await page.goto(base + '/#s/alpha/mods');
  const summary = page.locator('[data-mod-summary="mods"]');
  await summary.waitFor({ timeout: 20000 });
  await page.waitForFunction(() => /1 Both/.test(document.querySelector('[data-mod-summary="mods"]').innerText) &&
    /1 Players/.test(document.querySelector('[data-mod-summary="mods"]').innerText), null, { timeout: 30000 });
  if (shots) await page.screenshot({ path: path.join(shots, 'one-list-mods.png') });
  await summary.getByRole('button', { name: 'Manage Mods', exact: true }).click();
  const drawer = page.locator('.mod-manager-drawer');
  await drawer.waitFor();
  const row = (name) => drawer.locator('.mod-manager-row').filter({ has: page.locator('.mod-manager-name > strong', { hasText: name }) });
  const good = row('Good Mod');
  await good.getByRole('button', { name: 'Good Mod: Both' }).waitFor();
  await row('Mini Map').getByRole('button', { name: 'Mini Map: Players' }).waitFor();

  // The filter: Players shows only the players' mod.
  const filter = drawer.getByRole('group', { name: 'Show' });
  await filter.getByRole('button', { name: /^Players/ }).click();
  assert.equal(await drawer.locator('.mod-manager-row').count(), 1);
  await row('Mini Map').waitFor();
  await filter.getByRole('button', { name: /^All/ }).click();

  // The tag's menu: Server keeps Good Mod out of friends' download.
  await good.getByRole('button', { name: 'Good Mod: Both' }).click();
  const menu = page.getByRole('menu', { name: 'Where it goes' });
  await menu.waitFor();
  assert.equal(await menu.getByRole('menuitemradio', { checked: true }).innerText().then((t) => t.split('\n')[0]), 'Both');
  if (shots) await page.screenshot({ path: path.join(shots, 'one-list-manage.png') });
  await menu.getByRole('menuitemradio', { name: /^Server/ }).click();
  await page.locator('#toasts .toast', { hasText: 'stays on the server only' }).waitFor();
  await good.getByRole('button', { name: 'Good Mod: Server' }).waitFor();
  await page.keyboard.press('Escape');
  await drawer.waitFor({ state: 'detached' });

  // The Friends page: no separate players' list, a link to this one.
  // (one left out for another reason, and one whose update was undone: #594)
  await page.route('**/api/servers/alpha/client', async (route) => {
    const r = await route.fetch(), d = await r.json();
    if (d.pack) d.pack.skipped = [{ name: 'Gone Mod', reason: 'x' }, { name: 'New <b>Mod</b>', reason: 'x', undone: true }];
    await route.fulfill({ response: r, json: d });
  });
  await page.goto(base + '/#s/alpha/friends');
  await page.getByRole('link', { name: 'Edit on Mods page →' }).waitFor({ timeout: 20000 });
  assert.equal(await page.getByText('Mods for players', { exact: true }).count(), 0);
  // A mod friends have to download by hand: which one, and where it is.
  const byHand = page.getByRole('link', { name: 'hubmod (github.com)', exact: true });
  await byHand.waitFor();
  assert.equal(await byHand.getAttribute('href'), 'https://github.com/someone/hubmod/releases/download/1/hubmod.jar');
  await page.getByText('because the update they came with was undone: New <b>Mod</b>. They get them').waitFor();
  await page.getByText('1 mod(s) are currently left out.').waitFor();
  if (shots) await page.screenshot({ path: path.join(shots, 'one-list-friends.png'), fullPage: true });

  // A phone: the same list fits.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(base + '/#s/alpha/mods');
  await page.locator('[data-mod-summary="mods"]').getByRole('button', { name: 'Manage Mods', exact: true }).click();
  await drawer.waitFor();
  await row('Mini Map').waitFor();
  if (shots) await page.screenshot({ path: path.join(shots, 'one-list-phone.png') });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'no sideways scroll');
  assert.deepEqual(errors, []);
  await browser.close();
  console.log('OK');
})().catch((e) => { console.error(e); process.exit(1); });
