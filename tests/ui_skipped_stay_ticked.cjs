// Add selected mods when the site stops answering half-way (#835, see test_ui_phone_mod_browser.py): the message names each
// skipped mod, those the site gave no answer for stay ticked in the open mod browser, and Add takes them later.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const base = process.argv[2];
  const context = await browser.newContext({ viewport: { width: 1440, height: 950 }, reducedMotion: 'reduce' });
  await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); localStorage.setItem('craft-conductor-lang', 'en'); });
  const page = await context.newPage(), errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);

  const site = "couldn't reach api.modrinth.com; check your internet connection and try again";
  const answers = [
    { ok: true, added: ['Mod 1'], players: [], skipped: [
      { name: 'Mod 2', reason: `couldn't check Mod 2's required mods: ${site}`, later: true },
      ...['Mod 3', 'Mod 4', 'Mod 5'].map((name) => ({ name, reason: site, later: true })),
      { name: 'Mod 6', reason: 'Mod 6 has no Fabric build for Minecraft 1.21.1' }] },
    { ok: true, added: ['Mod 2', 'Mod 3', 'Mod 4', 'Mod 5'], players: [], skipped: [] },
    { ok: true, added: [], players: [], skipped: [{ name: 'Mod 7', reason: 'Mod 7 has no Fabric build for Minecraft 1.21.1' }] }];
  const asked = [];
  await page.route('**/api/servers/alpha/mods/add-many', (route) => {
    asked.push(route.request().postDataJSON().mods.map((m) => m.name));
    return route.fulfill({ json: answers[asked.length - 1] });
  });
  await page.goto(base + '/#s/alpha/mods');
  const browse = page.locator('.browse.mod-browser');
  const row = (n) => browse.locator('.browse-results .result').filter({ has: page.locator('.name', { hasText: new RegExp(`^\\s*Mod ${n}\\b`) }) });
  const open = async () => {
    await page.getByRole('button', { name: /Download mods/ }).first().click();
    await browse.locator('.browse-results .result').nth(9).waitFor({ timeout: 20000 });
  };
  const add = browse.getByRole('button', { name: 'Add selected mods' });
  await open();
  for (const n of [2, 3, 4, 5, 6, 1]) await row(n).locator('input[type=checkbox]').click();
  await row(1).locator('.name').click();  // (its page is open beside the list)
  await browse.getByRole('button', { name: '✓ Selected' }).waitFor({ timeout: 20000 });
  await add.click();
  const said = (await page.locator('#toasts .toast.bad').innerText()).replace(/\s+/g, ' ');
  assert.ok(said.includes(`Added 1 mod(s); skipped Mod 2 (couldn't check Mod 2's required mods: ${site}), Mod 3, Mod 4, Mod 5 (${site}), Mod 6`), said);

  // Still open, with those the site gave no answer for ticked; the one that can't go in isn't, and the added one has gone.
  await row(1).waitFor({ state: 'detached' });
  for (const [n, on] of [[2, true], [3, true], [4, true], [5, true], [6, false]]) assert.equal(await row(n).locator('input[type=checkbox]').isChecked(), on, `Mod ${n}`);
  assert.match(await browse.locator('.browse-footer').innerText(), /4 selected/);
  await browse.getByRole('button', { name: 'Select', exact: true }).waitFor();

  // The connection is back: Add takes the rest, and the browser closes.
  await add.click();
  await browse.waitFor({ state: 'detached' });
  assert.deepEqual([...asked[1]].sort(), ['Mod 2', 'Mod 3', 'Mod 4', 'Mod 5']);

  // Nothing worth trying again: it closes, as always.
  await open();
  await row(7).locator('input[type=checkbox]').click();
  await add.click();
  await browse.waitFor({ state: 'detached' });
  assert.equal(asked.length, 3);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
