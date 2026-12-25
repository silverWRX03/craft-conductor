// A mod the person decides about, on the Dashboard (see test_ui_players_only.py): why the server stopped, how it is
// meanwhile, and what each button does, all there before one is pressed (#620).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const [base, lang, kind, move, said, shots] = process.argv.slice(2);
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  try {
    const page = await browser.newPage({ viewport: lang === 'en' ? { width: 1440, height: 1000 } : { width: 390, height: 844 } });
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    const H = { 'X-CRAFT-CONDUCTOR': '1' };
    assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
    assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
    await page.addInitScript((l) => { localStorage.setItem('craft-conductor-sounds', 'off'); localStorage.setItem('craft-conductor-lang', l); }, lang);
    await page.goto(base + '/#s/alpha/dashboard');
    const card = page.locator('.problem');
    await card.waitFor();
    const text = await card.innerText();
    for (const x of JSON.parse(said)) assert.ok(text.includes(x), `${x} isn't in: ${text}`);
    assert.ok(!text.includes('NoClassDefFoundError'), text);  // (what Minecraft said: folded, for who wants it)
    assert.equal(await card.locator('.btn.primary').count(), 2);
    assert.ok(await card.evaluate((el) => el.scrollWidth <= el.clientWidth + 1), 'wider than the page');
    if (shots) await card.screenshot({ path: `${shots}/players-only-${kind}-${lang}.png` });
    await card.getByRole('button', { name: move, exact: true }).click();
    await card.locator('.ok-text').waitFor();
    const after = await card.innerText();
    assert.ok(!after.includes(JSON.parse(said)[0]) && !after.includes(JSON.parse(said)[2]), after);  // (chosen)
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
