// New server's Quick start cards, pressed while another one is still loading (see test_ui_last_card.py): <base>
// The mod sites' answers are made up here, and come when they're let go. Prints what the form holds after each case.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const [base] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch({ headless: true, channel: process.platform === 'win32' ? 'msedge' : undefined });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  await context.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H });
  const changed = await context.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H });
  if (changed.status() !== 200) throw new Error(`can't sign in: ${changed.status()}`);
  const out = {};

  const form = async (name, act) => {
    const page = await context.newPage();
    let hold = true;
    const waiting = [];
    const answer = (route, json) => { const go = () => route.fulfill({ json }).catch(() => {}); if (hold) waiting.push([route.request().url(), go]); else go(); };
    const f = { page,
      card: (label) => page.locator('.presets .choice', { hasText: label }).click(),
      asked: async (part) => { while (!waiting.some(([url]) => url.includes(part))) await page.waitForTimeout(50); },
      let: (part) => { for (const w of waiting.splice(0)) if (w[0].includes(part)) w[1](); else waiting.push(w); },
      letAll: () => { hold = false; for (const [, go] of waiting.splice(0)) go(); },
      free: () => { hold = false; },
      mods: () => page.evaluate(() => [...setupState.mods.keys()].sort()) };
    await page.route(/\/api\/hub\/setup$/, async (route) => { const r = await route.fetch(); await route.fulfill({ response: r, json: { ...await r.json(), memory_gb: 3 } }); });  // (not this computer's)
    await page.route(/\/api\/hub\/setup\/newest/, (route) => answer(route, { minecraft: '26.3' }));
    await page.route(/\/api\/hub\/mods\/requires/, (route) => {
      const q = new URL(route.request().url()).searchParams, id = q.get('id');
      answer(route, { project: { id: id.toUpperCase(), slug: id, name: id, source: 'modrinth', environment: 'server' }, minecraft: q.get('version'),
        loader: q.get('loader'), compatible: true, reason: '', chain: [], checked: [], suggestions: [], builds: [], datapack: false, deps: [], companions: [], channel: 'release' });
    });
    await page.route(/\/api\/hub\/browse\/search/, (route) => route.fulfill({ json: { hidden: 0, early_hidden: 0, next: null, results: [
      { source: 'modrinth', id: 'PACK', slug: 'big-pack', name: 'Big Pack', summary: '', icon: '', author: '', downloads: 1, follows: 0, updated: '', categories: [], versions: [], kind: 'modpack', environment: '', url: 'https://modrinth.com/modpack/big-pack' }] } }));
    await page.route(/\/api\/hub\/browse\/project/, (route) => route.fulfill({ json: { source: 'modrinth', id: 'PACK', slug: 'big-pack', name: 'Big Pack', summary: '', icon: '',
      body: '', body_format: 'markdown', downloads: 1, follows: 0, updated: '', license: '', categories: [], gallery: [], links: {}, url: 'https://modrinth.com/modpack/big-pack',
      versions: [{ id: 'V1', name: '1.0', minecraft: ['26.3'], loaders: ['fabric'], date: '' }] } }));
    await page.route(/\/api\/hub\/modpack\/preview/, (route) => route.fulfill({ json: { minecraft: '26.3', loader: 'fabric', mods: [], count: 0 } }));
    await page.goto(base + '/#new');
    await page.locator('.presets .choice').first().waitFor();
    await page.evaluate(() => { window.said = []; const real = toast; toast = (text, ...more) => { said.push(text); return real(text, ...more); }; });
    const extra = await act(f) || {};
    f.letAll();
    await page.waitForTimeout(700);
    out[name] = { ...await page.evaluate(() => ({ card: setupState.presetName, loader: setupState.loader, minecraft: setupState.minecraft, memory: setupState.memory_gb,
      mods: [...setupState.mods.keys()].sort(), said })), ...extra };
    await page.close();
  };

  await form('mods, then mods', async (f) => {
    await f.card('New lands to explore');
    f.let('newest'); await f.asked('terralith');
    await f.card('Smooth survival');
    f.free();  // (the second card is done before the first one's answer comes)
    await f.page.waitForTimeout(700);
  });
  await form('the newest Minecraft, then mods', async (f) => { await f.card('New lands to explore'); await f.asked('newest'); await f.card('Smooth survival'); });
  await form('mods, then none', async (f) => { await f.card('New lands to explore'); f.let('newest'); await f.asked('terralith'); await f.card('Vanilla'); });
  await form('the same card twice', async (f) => { await f.card('Smooth survival'); f.let('newest'); await f.asked('lithium'); await f.card('Smooth survival'); });
  await form('by hand', async (f) => {
    await f.card('Smooth survival'); await f.asked('newest');
    out['at once'] = await f.mods();
    // (as the form's own version list and Manage Mods do it)
    await f.page.evaluate(() => { setupState.minecraft = '26.2'; setupState.mods.delete('krypton'); setupAddMod('mine', 'mine'); });
  });
  await form('another type by hand', async (f) => {
    await f.card('Smooth survival'); f.let('newest'); await f.asked('lithium');
    await f.page.getByRole('tab', { name: 'Custom setup' }).click();
    await f.page.locator('.choice', { hasText: 'Vanilla' }).first().click();
  });
  await form('the page left', async (f) => {
    await f.card('Smooth survival'); f.let('newest'); await f.asked('lithium');
    await f.page.evaluate(() => { location.hash = '#servers'; });
    const leave = f.page.getByRole('alertdialog').getByRole('button').first();
    await leave.waitFor({ timeout: 1500 }).then(async () => { throw new Error('asked: ' + await f.page.getByRole('alertdialog').innerText()); }, () => {});
    f.letAll();
    await f.page.waitForTimeout(500);
    await f.page.evaluate(() => { location.hash = '#new'; });
    await f.page.locator('.setup-tabs').waitFor();
  });
  await form('a modpack', async (f) => {
    await f.card('Smooth survival'); f.let('newest'); await f.asked('lithium');
    await f.card('A modpack');
    await f.page.locator('.browse-results .result').first().click();
    await f.page.getByRole('button', { name: 'Use this modpack' }).click();
    await f.page.locator('.browse-results').waitFor({ state: 'detached' });
    const pack = await f.page.evaluate(() => setupState.modpack.name);
    await f.page.evaluate(() => { said.splice(0, said.findIndex((x) => x.startsWith('Modpack loaded'))); });
    return { pack };
  });
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
