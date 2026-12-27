// New server: Quick start and Custom setup, back and forth (see test_ui_quick_start_tab.py, #788). The mod sites'
// answers are made up here.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const [base, how] = process.argv.slice(2);
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
  if (how === 'guide') assert.equal((await page.request.post(base + '/api/hub/guide', { data: { action: 'start' }, headers: H })).status(), 200);
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  await page.route(/\/api\/hub\/setup\/newest/, (route) => route.fulfill({ json: { minecraft: '1.21.1' } }));
  await page.route(/\/api\/hub\/mods\/requires/, (route) => {
    const id = new URL(route.request().url()).searchParams.get('id');
    route.fulfill({ json: { project: { id: id.toUpperCase(), slug: id, name: id, source: 'modrinth', environment: 'server' },
      minecraft: '1.21.1', loader: 'fabric', compatible: true, reason: '', chain: [], checked: [], suggestions: [], builds: [],
      datapack: false, deps: [], companions: [], channel: 'release' } });
  });
  const tab = (name) => page.getByRole('tab', { name });
  const cards = page.locator('#main .choices.presets');
  const type = page.locator('#main .choices:not(.presets) .choice');
  const on = (name) => page.waitForFunction((n) => { const el = document.querySelector('.setup-tab[aria-selected="true"]'); return el && el.innerText === n; }, name);
  const picked = () => page.evaluate(() => [setupState.loader, [...setupState.mods.keys()].join(), setupState.motd]);

  await page.goto(base + '/#new');
  const all = page.getByRole('button', { name: 'Show all options' });
  await all.or(tab('Quick start')).first().waitFor();
  if (how === 'guide') {
    // The first-time guide: a card, then Custom setup after all, then the whole form: that's on Custom setup.
    await page.getByRole('button', { name: /^Vanilla Minecraft with friends/ }).click();
    await page.waitForFunction(() => setupState.guideAt === 'world');
    await page.locator('.guide-done', { hasText: 'Quick start' }).getByRole('button').click();
    await page.getByRole('button', { name: /^Custom setup/ }).click();
    await all.click();
    await on('Custom setup');
    assert.equal(await cards.count(), 0);
    assert.ok(await type.count());
  } else {
    if (await all.count()) await all.click();
    await tab('Custom setup').click();
    await type.filter({ hasText: 'Fabric' }).first().click();
    await page.evaluate(() => setupAddMod('lithium', 'Lithium'));
    await page.evaluate(() => { setupState.motd = 'Castle'; });
    const before = await picked();
    assert.deepEqual(before, ['fabric', 'lithium', 'Castle']);

    await tab('Quick start').click();
    await cards.waitFor();
    await on('Quick start');
    assert.equal(await cards.locator('[aria-pressed="true"]').count(), 0, 'no card is the one picked');
    assert.equal(await page.getByRole('button', { name: 'Create my server' }).count(), 0, 'nothing to create from here yet');
    await page.evaluate(() => { location.hash = '#servers'; });
    await cards.waitFor({ state: 'detached' });
    await page.evaluate(() => { location.hash = '#new'; });
    await cards.waitFor();  // (left and come back)

    // What was picked is still there, until a card is pressed.
    await tab('Custom setup').click();
    await page.locator('#main .choice.selected', { hasText: 'Fabric' }).waitFor();
    assert.deepEqual(await picked(), before);
    await tab('Quick start').click();
    await cards.getByRole('button', { name: /^Vanilla Minecraft with friends/ }).click();
    await cards.locator('[aria-pressed="true"]').waitFor();
    await on('Quick start');
    await page.getByText('Finish setup').first().waitFor();
    assert.deepEqual((await picked()).slice(0, 2), ['vanilla', '']);
  }
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
