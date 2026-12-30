// A server's Manage Mods: a mod that only a players' mod needs is one row, with its version and who needs it, also when its
// site (CurseForge) lists no needed mods for one that isn't installed. It was there twice (#859). See test_mod_management.py.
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
  const answer = (path, change) => page.route((u) => u.pathname === `/api/servers/alpha/${path}`, async (route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), ...change } });
  });
  const zoom = { key: 'curseforge:1', name: 'Zoomify' }, needed = { key: 'curseforge:2', name: 'KotlinLangForge' };
  await answer('mods', { configured: [{ ...zoom, source: 'curseforge', id: '1', required: true, deps: [] }], installed: [], skipped: [
    { ...zoom, client_only: true, reason: "Zoomify only runs on players' computers (Modrinth says so)" },
    { ...needed, client_only: true, reason: 'KotlinLangForge is only needed by Zoomify, which only players run' }] });
  const theirs = (m, more) => ({ project: m.key, name: m.name, source: 'curseforge', side: 'client', ...more });
  await answer('client', { available: true, mods: [], mod_details: [], pack: { manual: [], skipped: [],
    mods: [theirs(zoom, { version: '2.17.2' }), theirs(needed, { version: '2.22.0', needed_by: 'Zoomify' })] } });
  await page.goto(base + '/#s/alpha/mods');
  await page.waitForLoadState('networkidle');
  if (await page.locator('#security').count()) {  // (the default password: not now)
    await page.locator('#security').getByRole('button', { name: 'Not now' }).click();
    await page.locator('#security').waitFor({ state: 'detached' });
  }
  await page.getByRole('button', { name: 'Manage Mods', exact: true }).first().click();
  const rows = page.locator('.mod-manager-drawer .mod-manager-row');
  await rows.first().waitFor();
  const all = await rows.allInnerTexts();
  const its = all.filter((x) => x.trim().startsWith('KotlinLangForge'));
  assert.equal(its.length, 1, `KotlinLangForge is listed once: ${JSON.stringify(all)}`);
  for (const x of ['2.22.0', 'dependency · needed by Zoomify', 'which only players run', 'Players']) assert.ok(its[0].includes(x), `${x}: ${its[0]}`);
  assert.equal(all.filter((x) => x.trim().startsWith('Zoomify')).length, 1, JSON.stringify(all));
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
