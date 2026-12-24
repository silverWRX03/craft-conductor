// "Remove <library>" on the Dashboard, in a real browser (see test_ui_remove_library.py): the mods that need it are named
// and nothing goes until the question is answered with yes (#622).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const [base, lang, question, remove, no, shots] = process.argv.slice(2);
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
    const picked = async () => (await (await page.request.get(base + '/api/servers/alpha/mods')).json()).configured.map((m) => m.id).sort().join();
    const before = await picked();
    const button = page.locator('.problem .btn.primary').last();
    const asked = page.getByText(question, { exact: true });
    await button.click();
    await asked.waitFor();
    if (shots) await page.screenshot({ path: `${shots}/remove-library-${lang}.png` });
    await page.getByRole('button', { name: no, exact: true }).click();
    await asked.waitFor({ state: 'detached' });
    assert.equal(await picked(), before);
    await button.click();
    await asked.waitFor();
    await page.getByRole('button', { name: remove, exact: true }).click();
    await page.locator('.problem .ok-text').waitFor();
    assert.equal(await picked(), 'extra');  // (both mods that need it are gone with it; the third stays)
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
