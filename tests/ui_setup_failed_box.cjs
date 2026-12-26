// The box that says why a setup didn't finish, on the setup page (see test_ui_setup_failed_box.py). argv: the control panel, and
// "both" (the mod that stopped it is in the modpack and was picked too, #682), "opened again" (the pack's list comes in after
// the box, #683) or "a choice" (something else on the page is changed, then a new try). Prints what Create my server sent, as JSON, or null.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const [base, what] = process.argv.slice(2);
  const H = { 'X-CRAFT-CONDUCTOR': '1' }, errors = [];
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
  await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  page.on('pageerror', (e) => errors.push(e.message));
  const post = async (url, data) => assert.equal((await page.request.post(base + url, { data, headers: H })).status(), 200, url);
  await post('/api/login', { password: 'PASSWORD' });
  await post('/api/auth/change', { mode: 'password', secret: 'Owner-Strong-Pass-1' });
  await post('/api/login', { password: 'Owner-Strong-Pass-1' });
  const json = (route, status, body) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
  let listed;  // (the pack's list: held back until it's let in)
  const list = new Promise((ok) => { listed = ok; });
  if (what === 'a choice') listed();
  const mod = (id, slug, name) => ({ name, slug, path: `mods/${slug}.jar`, source: 'modrinth', project_id: id, included_on_server: true });
  await page.route(/\/api\/hub\/modpack\/preview/, async (route) => {
    await list;
    return json(route, 200, { mods: [mod('SVCP', 'voicechat', 'Simple Voice Chat'), mod('KEEPMODA', 'keep', 'Keep Mod')], count: 2 });
  });
  await page.route(/\/api\/hub\/mods\/filecheck/, (route) => json(route, 409, { error: 'not in this test' }));
  let created = null;
  await page.route(/\/api\/servers\/main\/setup(\?|$)/, (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    created = route.request().postDataJSON();
    if (what !== 'a choice') return json(route, 409, { error: 'not in this test' });
    trying = true;
    return json(route, 200, { ok: true });
  });
  let failed = null, trying = false;
  const fails = () => { failed = { name: 'set up server', ok: false, finished: Date.now() / 1000, message: 'server did not finish starting. '
    + 'Simple Voice Chat stopped the server:\n[main/ERROR]: Failed to start the minecraft server\njava.lang.NoClassDefFoundError: net/minecraft/client/gui/screens/Screen' }; };
  await page.route(/\/api\/servers\/main\/status(\?|$)/, async (route) => {
    const r = await route.fetch();
    return route.fulfill({ response: r, json: { ...(await r.json()), last_job: failed, ...(trying ? { job: { name: 'set up server', started: Date.now() / 1000 } } : {}) } });
  });
  const box = page.locator('.notice.bad', { hasText: "Setup didn't finish:" });
  const move = page.getByRole('button', { name: "Move Simple Voice Chat to players' mods" });

  if (what === 'both') {
    // Picked before the pack's list is in, as when it's picked before the pack (after that the mod browser leaves it out).
    await page.goto(base + '/#s/main/setup');
    await page.waitForFunction(() => setupState.modpack && setupState.modpack.loading);
    await page.getByRole('button', { name: /Download mods/ }).click();
    const browse = page.locator('.mod-browser');
    await browse.getByLabel('Select Simple Voice Chat', { exact: true }).check();
    await browse.getByRole('button', { name: /^Add selected mods/ }).click();
    await page.waitForFunction(() => setupState.mods.has('voicechat') && setupState.mods.has('voice-lib'));
    listed();
    await page.waitForFunction(() => Array.isArray(setupState.modpack.mods));
    fails();
    await move.click();
    await page.getByText("✓ Simple Voice Chat goes in players' mods instead of on the server.").waitFor();
    await page.getByLabel(/I accept the/).check();
    await page.getByRole('button', { name: 'Create my server', exact: true }).click();
    for (let i = 0; i < 100 && !created; i++) await page.waitForTimeout(100);
    assert.ok(created, 'Create my server sent nothing');
  } else if (what === 'opened again') {
    fails();
    await page.goto(base + '/#s/main/setup');
    await box.waitFor();
    listed();
    await page.waitForFunction(() => setupState.modpack && Array.isArray(setupState.modpack.mods));
    await page.waitForTimeout(3000);
    assert.equal(await box.count(), 1, 'the box went by itself');
    // Moved, then put back under Manage Mods: it's on the server again, so the box doesn't say that it isn't.
    await move.click();
    const moved = page.getByText("✓ Simple Voice Chat goes in players' mods instead of on the server.");
    await moved.waitFor();
    await page.getByRole('button', { name: 'Manage Mods', exact: true }).first().click();
    await page.locator('.mod-manager-body').getByRole('button', { name: 'Restore', exact: true }).first().click();
    await move.waitFor({ state: 'attached' });
    assert.equal(await moved.count(), 0);
    // Taken off there instead: there's nothing left to press. Undo: there is.
    await page.locator('.mod-manager-body').getByRole('button', { name: 'Remove', exact: true }).first().click();
    await move.waitFor({ state: 'detached' });
    assert.equal(await box.count(), 1);
    await page.locator('.toast', { hasText: 'Removed Simple Voice Chat.' }).getByRole('button', { name: 'Undo' }).click();
    await move.waitFor({ state: 'attached' });
  } else {
    await page.goto(base + '/#s/main/setup');
    await page.waitForFunction(() => setupState.modpack && Array.isArray(setupState.modpack.mods));
    fails();
    await move.waitFor();
    await page.locator('button.choice', { hasText: 'Flat' }).click();
    await page.waitForTimeout(500);
    assert.equal(await page.evaluate(() => setupState.properties['level-type']).then((x) => /flat/.test(x)), true);
    assert.equal(await box.count(), 1, 'the box went with another choice');
    await move.waitFor();
    // Not beside the next try; and when that one fails, it says why that one did.
    await page.getByLabel(/I accept the/).check();
    await page.getByRole('button', { name: 'Create my server', exact: true }).click();
    await page.getByText('Creating your server…').waitFor();
    assert.equal(await box.count(), 0, 'the box stayed beside the next try');
    failed = { name: 'set up server', ok: false, finished: Date.now() / 1000 + 1, message: 'the disk is full' };
    trying = false;
    await box.filter({ hasText: 'the disk is full' }).waitFor();
    assert.equal(await box.count(), 1);
    assert.equal(await move.count(), 0);
  }
  assert.deepEqual(errors, []);
  await browser.close();
  console.log(JSON.stringify(created));
})().catch((e) => { console.error(e); process.exit(1); });
