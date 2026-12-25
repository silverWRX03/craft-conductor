// A server whose setup failed, opened again at its Setup page (see test_ui_setup_again.py, #613). argv: the
// control panel, the server's id, what to do there ("nothing", "back" to a usual setting, "whitelist" off, "pack": made
// with a modpack, "pack late": and only what comes after the install fails, or "world": both tries in one visit, with the world .zip in argv[5]). Create my server goes through to the server.
// Prints what the form showed, what was sent and the answers, as JSON, on its last line.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const [base, sid, what, zip] = process.argv.slice(2);
  const errors = [], sent = [], answers = [];
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
  await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  const page = await context.newPage();
  page.setDefaultTimeout(60000);
  page.on('pageerror', (e) => errors.push(e.message));
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: { 'X-CRAFT-CONDUCTOR': '1' } })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'password', secret: 'Owner-Strong-Pass-1' }, headers: { 'X-CRAFT-CONDUCTOR': '1' } })).status(), 200);
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'Owner-Strong-Pass-1' }, headers: { 'X-CRAFT-CONDUCTOR': '1' } })).status(), 200);
  await page.route((url) => url.pathname === `/api/servers/${sid}/setup`, async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    sent.push(route.request().postDataJSON());
    const r = await route.fetch();
    answers.push(r.status());
    return route.fulfill({ response: r });
  });
  const create = async () => {
    const n = answers.length;
    await page.getByRole('button', { name: 'Create my server', exact: true }).click();
    for (let i = 0; i < 100 && answers.length === n; i++) {
      const anyway = page.getByRole('button', { name: 'Create anyway' });
      if (await anyway.count()) await anyway.click().catch(() => {});
      await page.waitForTimeout(100);
    }
    assert.equal(answers.length, n + 1, 'Create my server sent nothing: ' + (await page.locator('body').innerText()).slice(-800));
    assert.equal(answers[n], 200, 'refused: ' + (await page.locator('#toasts').innerText().catch(() => '')));
  };
  await page.goto(`${base}/#s/${sid}/setup`);
  const name = page.getByLabel('Server name (shown in the server list)');
  await name.waitFor();
  const world = page.locator('.notice', { hasText: 'Minecraft upgrades an older world' }).locator('strong').first();
  let shown = null;
  if (what === 'whitelist') {
    // The question comes at every try: "Keep it on" makes nothing and puts it back on, the other makes the server.
    const answer = async (button) => {
      await page.evaluate(() => { setupState.properties['white-list'] = 'false'; });
      await page.getByRole('button', { name: 'Create my server', exact: true }).click();
      const asked = page.getByRole('alertdialog').filter({ hasText: 'Make the server with the whitelist off?' });
      await asked.waitFor();
      assert.match(await asked.innerText(), /anyone who finds it can join/);
      await asked.getByRole('button', { name: button, exact: true }).click();
    };
    await answer('Keep it on');
    await page.waitForFunction(() => setupState.properties['white-list'] === 'true' && !setupState.creating);
    const kept = await page.evaluate(() => setupState.properties['white-list']);
    await answer('Make it with the whitelist off');
    await page.getByText('Creating your server…').waitFor();
    assert.deepEqual(errors, []);
    await browser.close();
    console.log(JSON.stringify({ kept, sent, answers }));
    return;
  }
  if (what === 'world') {
    await page.getByRole('button', { name: /^Import a world/ }).click();
    await page.locator('#pick-world input[type=file]').setInputFiles(zip);
    await world.waitFor();
    await page.getByLabel(/I accept the/).check();
    await page.evaluate(() => { setupState.port = 25599; });  // (another server here has the usual one)
    await create();
    await page.getByText("Setup didn't finish: ").waitFor();
  } else if (!what.startsWith('pack')) {
    await page.waitForFunction(() => [...setupState.clientMods.values()].includes('Player Mod') && [...setupState.mods.values()].every((m) => m.name !== 'betamod'));
    const value = (label) => page.locator('label', { hasText: new RegExp(`^${label}`) }).locator('input, select').inputValue();
    await page.locator('details.advanced summary').click();
    shown = { name: await name.inputValue(), players: await value('Max players'), difficulty: await value('Difficulty'), gamemode: await value('Game mode'),
      port: await page.evaluate(() => setupState.port), eula: await page.getByLabel(/I accept the/).isChecked() };
    if (what === 'back') await page.evaluate(() => { Object.assign(setupState.properties, { pvp: 'true', 'view-distance': '10' }); });
  }
  const chosen = await world.count() ? await world.innerText() : null;
  await create();
  if (what.startsWith('pack')) {   // (its own server settings are said once it's made, with the way to them)
    const told = page.getByRole('alertdialog').filter({ hasText: 'The modpack has its own server settings' });
    await told.waitFor();
    if (what === 'pack late') {
      await page.locator('#toasts').getByText("the backups can't be read").first().waitFor();
      assert.ok(page.url().endsWith('/dashboard'), page.url());
    }
    assert.ok(!page.url().endsWith('/setup'), page.url());
    shown = await told.locator('li').allInnerTexts();
    await told.getByRole('button', { name: 'Server settings', exact: true }).click();
    await page.getByRole('heading', { name: 'Server settings', exact: true }).waitFor();
    assert.equal(await told.count(), 0);
  }
  assert.deepEqual(errors, []);
  await browser.close();
  console.log(JSON.stringify({ shown, world: chosen, sent, answers }));
})().catch((e) => { console.error(e); process.exit(1); });
