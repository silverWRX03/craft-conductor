// A mod with the name of one that's on the server from the other site: asked about, each time (#717): the mod
// browser's Add selected mods, and a friends' mod put on the server too. See test_curseforge_mods.py.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const [base] = process.argv.slice(2);
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  await page.goto(base + '/#s/alpha/mods');
  await page.waitForLoadState('networkidle');
  if (await page.locator('#security').count()) {  // (the default password: not now)
    await page.locator('#security').getByRole('button', { name: 'Not now' }).click();
    await page.locator('#security').waitFor({ state: 'detached' });
  }
  const box = page.locator('.toast-dialog', { hasText: 'Add it anyway?' });
  const answer = async (start, button) => {
    const done = page.evaluate(start);
    await box.waitFor();
    assert.match(await box.innerText(), /Backpacks is on this server already, from Modrinth\. If this is the same mod, the server won't start with both\./);
    await box.getByRole('button', { name: button }).click();
    await box.waitFor({ state: 'detached' });
    return done;
  };
  const many = async () => {
    const mods = [{ source: 'curseforge', id: '700', name: 'Backpacks' }];
    return addManyEarly('alpha', mods, await api('/api/servers/alpha/mods/add-many', { method: 'POST', body: { mods } }));
  };
  const one = () => addServerMod({ source: 'curseforge', id: '700' });
  assert.equal(await answer(one, 'Cancel'), null);
  assert.deepEqual((await answer(many, 'Cancel')).added, []);
  assert.deepEqual((await answer(many, 'Add anyway')).added, ['Backpacks']);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
