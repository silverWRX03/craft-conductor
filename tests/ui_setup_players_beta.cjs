// The setup page of an unfinished server: mods with only beta builds, ticked in the mod browser with Show
// beta/alpha builds, keep that choice as friends' mods too, in the check and in what Create my server sends;
// also one moved to players' mods after the test start blamed it (see test_players_early_builds.py, #585).
// Prints the three bodies, as JSON, on its last line.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [];
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
  await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'password', secret: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  const refuse = (route) => route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ error: 'not in this test' }) });
  let check = null, create = null;
  await page.route(/\/api\/hub\/mods\/filecheck/, (route) => {
    if (route.request().method() === 'POST') check = route.request().postDataJSON();
    return refuse(route);
  });
  await page.route(/\/api\/servers\/main\/setup(\?|$)/, (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    create = route.request().postDataJSON();
    return refuse(route);
  });
  let failed = null;  // (the last thing the server did, once there is one: setup that didn't finish)
  await page.route(/\/api\/servers\/main\/status(\?|$)/, async (route) => {
    const r = await route.fetch();
    return route.fulfill({ response: r, json: { ...(await r.json()), last_job: failed } });
  });
  const until = async (what, done) => {
    for (let i = 0; i < 200 && !done(); i++) await page.waitForTimeout(100);
    assert.ok(done(), what);
  };
  const pressCreate = async () => {
    create = null;
    await page.getByRole('button', { name: 'Create my server', exact: true }).click();
    await until('Create my server sent nothing', () => create);
    return create;
  };

  await page.goto(base + '/#s/main/setup');
  await page.locator('.choice', { hasText: 'Lightweight and quick to update' }).click();
  await page.getByRole('button', { name: /Download mods/ }).click();
  const browse = page.locator('.mod-browser');
  await browse.locator('.early-opt input').check();
  for (const name of ['Simple Voice Chat', 'Recipe Viewer', 'Better Advancements']) await browse.getByLabel(`Select ${name}`, { exact: true }).check();
  await browse.getByRole('button', { name: /^Add selected mods/ }).click();
  await page.getByRole('button', { name: 'Add anyway' }).click();  // (they only have beta builds)
  await page.waitForFunction(() => setupState.clientMods.size === 4);
  await until('the mods were not checked together', () => check && check.client_mods.length === 4);
  const checked = check;
  await page.getByLabel(/I accept the/).check();
  const first = await pressCreate();
  // Its test start blames one of them, which wasn't in friends' mods (any more).
  await page.evaluate(() => { setupState.clientMods.delete('voicechat'); setupState.clientMeta.delete('voicechat'); });
  failed = { name: 'set up server', ok: false, finished: Date.now() / 1000,
    message: 'the server stopped: this mod is the problem: Simple Voice Chat (it only runs on the client)' };
  await page.getByRole('button', { name: "Move Simple Voice Chat to players' mods" }).click();
  await page.waitForFunction(() => !setupState.mods.has('voicechat') && setupState.clientMods.has('voicechat'));
  const moved = await pressCreate();
  assert.deepEqual(errors, []);
  await browser.close();
  console.log(JSON.stringify({ check: checked, create: first, moved }));
})().catch((e) => { console.error(e); process.exit(1); });
