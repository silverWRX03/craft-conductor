// A mod file of your own that crashed the running server (see test_ui_players_only.py): both buttons say that the server
// has to be stopped first, and no longer once it is (#830).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const [base, lang, first, shots] = process.argv.slice(2);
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
    const rows = page.locator('.problem .row.mt-s:has(span.grow)');
    await rows.first().waitFor();
    const said = await rows.allInnerTexts();
    assert.equal(said.length, 2);
    assert.ok(said[0].includes(`${first} It goes.`) && said[1].includes(`${first} It stays.`), said.join(' | '));
    if (shots) await page.locator('.problem').screenshot({ path: `${shots}/own-file-in-use-${lang}.png` });
    assert.equal((await page.request.post(base + '/api/servers/alpha/server/stop', { data: {}, headers: H })).status(), 200);
    await page.waitForFunction((x) => !document.querySelector('.problem').innerText.includes(x), first);
    assert.ok((await rows.first().innerText()).includes('It goes.'));
    await rows.first().getByRole('button').click();
    await page.locator('.problem .ok-text').waitFor();
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
