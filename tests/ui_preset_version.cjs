// A quick start whose mods lag the newest Minecraft starts on the newest one they all support (see
// test_ui_preset_version.py, #465). The mod sites' answers are made up here.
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
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });

  // Newest release 26.4. Lithium has a build for it; FerriteCore and Krypton only up to 26.3.
  const builds = { lithium: ['26.4', '26.3', '26.2'], 'ferrite-core': ['26.3', '26.2'], krypton: ['26.3', '26.2', '26.1'] };
  const asked = [];
  await page.route(/\/api\/hub\/setup\/newest/, (route) => route.fulfill({ json: { minecraft: '26.4' } }));
  await page.route(/\/api\/hub\/mods\/requires/, (route) => {
    const q = new URL(route.request().url()).searchParams;
    const id = q.get('id'), v = q.get('version');
    asked.push(`${id}@${v}`);
    const has = (builds[id] || []).includes(v);
    route.fulfill({ json: {
      project: { id: id.toUpperCase(), slug: id, name: id, source: 'modrinth', environment: 'server' },
      minecraft: v, loader: 'fabric', compatible: has, reason: has ? '' : `${id} has no fabric build for ${v}`,
      chain: has ? [] : [id], checked: has ? [] : ['Modrinth'],
      suggestions: has ? [] : (builds[id] || []).filter((x) => x !== v).slice(0, 3),
      builds: [], datapack: false, deps: [], companions: [], channel: 'release' } });
  });

  await page.goto(base + '/#new');
  const quick = page.getByRole('tab', { name: 'Quick start' });
  if (await quick.count()) await quick.click();
  await page.getByRole('button', { name: /Smooth survival/ }).first().click();
  await page.waitForFunction(() => setupState.presetName === 'Smooth survival' && setupState.minecraft !== 'latest'
    && setupState.mods.size === 3 && [...setupState.mods.values()].every((m) => !m.bad && m.where === 'fabric 26.3'), null, { timeout: 20000 })
    .catch(async (e) => { console.error(JSON.stringify(await page.evaluate(() => ({ m: setupState.minecraft, mods: [...setupState.mods].map(([k, x]) => [k, x.bad, x.where]) }))), asked); throw e; });
  const st = await page.evaluate(() => ({ minecraft: setupState.minecraft, follow: setupState.followNewest,
    bad: [...setupState.mods.values()].filter((m) => m.bad).map((m) => m.name) }));
  assert.equal(st.minecraft, '26.3', 'the newest Minecraft all three mods have a build for');
  assert.equal(st.follow, '26.3');
  assert.deepEqual(st.bad, [], 'every mod checked again on 26.3 and fine');
  for (const id of ['lithium', 'ferrite-core', 'krypton']) assert.ok(asked.includes(`${id}@26.3`), `${id} checked on 26.3: ${asked}`);

  // The version step says why, and picking another version by hand is the person's choice from then on.
  await page.getByRole('button', { name: /Customize version, mods or world/ }).click();
  await page.locator('#setup-version').waitFor({ timeout: 20000 });
  await page.getByText('The newest Minecraft all of these mods support.', { exact: false }).first().waitFor({ timeout: 10000 });
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
