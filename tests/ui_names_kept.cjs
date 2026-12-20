// A server called "A Minecraft server" keeps its name in Spanish, on every page; the closing-tab note is Spanish (see test_ui_names_kept.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); localStorage.setItem('craft-conductor-lang', 'es'); });
  await page.goto(base + '/#servers');
  const card = page.locator('.server-card').first();
  await card.locator('.server-name').waitFor();
  assert.equal(await card.locator('.server-name').innerText(), 'A Minecraft server', 'the card translated the name');

  // The closing-tab note: no English left in it (#510).
  const note = page.locator('.notice', { hasText: 'Cerrar esta pestaña' });
  await note.waitFor();
  assert.doesNotMatch(await note.innerText(), /Your servers|Open Craft Conductor|Open this page|come back/, 'English in the closing-tab note');

  // The delete window: the box's hint is the name to type, as it is (#509).
  await card.locator('[data-act="delete"]').click();
  const box = page.locator('#delete-server');
  await box.getByText('Eliminar todo', { exact: true }).first().click();
  await box.getByText('Escribe A Minecraft server para confirmar').waitFor();
  assert.equal(await box.locator('input').getAttribute('placeholder'), 'A Minecraft server', 'the name box hint was translated');
  assert.doesNotMatch(await box.innerText(), /Un servidor de Minecraft/);
  await page.keyboard.press('Escape');

  // Every page: the server's own pages (the top of the page, the side menu, the tab's title) and the others (#553).
  const views = ['', '/dashboard', '/friends', '/players', '/mods', '/updates', '/schedule', '/backups', '/java', '/settings'];
  for (const hash of [...views.map((v) => '#s/alpha' + v), '#servers', '#craft-conductor', '#help', '#new']) {
    await page.goto(base + '/' + hash);
    await page.locator('#main').filter({ hasText: /\S/ }).waitFor();
    await page.waitForTimeout(800);  // (the status, the menu and the page's parts filled in)
    if (hash.startsWith('#s/')) {
      assert.equal(await page.locator('#server-title .server-name-main').innerText(), 'A Minecraft server', `the top of ${hash}`);
      assert.equal(await page.locator('#nav .nav-server').first().innerText(), 'A Minecraft server', `the side menu on ${hash}`);
    }
    assert.doesNotMatch(await page.locator('body').innerText(), /Un servidor de Minecraft/, hash);
    assert.doesNotMatch(await page.title(), /Un servidor de Minecraft/, `the tab's title on ${hash}`);
  }
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
