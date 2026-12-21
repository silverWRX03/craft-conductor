// A request without an answer (see test_ui_no_answer.py): in Spanish, the note says Craft Conductor didn't answer,
// in Spanish (not the browser's "Failed to fetch"); and reloading the page while one is on its way says nothing (#559).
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
  const bellTexts = async () => page.evaluate(() => ((JSON.parse(localStorage.getItem('craft-conductor-bell') || 'null') || {}).items || [])
    .map((i) => i.text));
  const reach = '**/api/servers/alpha/reach';
  // Press a way of letting friends in other than the chosen one: one of the two makes a request.
  const choose = async (seen) => {
    await page.getByRole('button', { name: /Solo amigos en casa/ }).first().click();
    await page.waitForTimeout(800);
    if (!seen.length) await page.getByRole('button', { name: /^playit\.gg/ }).first().click();
    await page.waitForTimeout(800);
    assert.ok(seen.length, 'no request was made');
  };

  // No answer: the connection is gone.
  await page.goto(base + '/#s/alpha/friends');
  await page.getByRole('button', { name: /Solo amigos en casa/ }).first().waitFor();
  const cut = [];
  await page.route(reach, (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    cut.push(1);
    return route.abort('internetdisconnected');
  });
  await choose(cut);
  const note = page.locator('#toasts .toast', { hasText: 'Craft Conductor no respondió' });
  await note.waitFor();
  assert.equal(await note.locator('span').last().innerText(),
    'Craft Conductor no respondió. Comprueba la conexión de este dispositivo y vuelve a intentarlo.');
  assert.equal(await page.locator('#toasts .toast', { hasText: /fetch|NetworkError|Load failed/ }).count(), 0);
  await page.unroute(reach);

  // The page reloaded while a request is on its way: nothing said, now or after.
  const before = (await bellTexts()).length;
  const held = [];
  await page.route(reach, (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    held.push(route);  // (no answer yet)
  });
  await choose(held);
  await page.reload();
  await page.getByRole('button', { name: /Solo amigos en casa/ }).first().waitFor();
  await page.waitForTimeout(1500);
  const after = await bellTexts();
  assert.equal(after.length, before, `the bell got: ${after.slice(0, after.length - before).join(' | ')}`);
  assert.equal(await page.locator('#toasts .toast.bad').count(), 0);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
