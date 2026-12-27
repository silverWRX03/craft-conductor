// "Not kept there" goes by this server's own copies in the cloud (see test_own_copies.py). argv: the page's address.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    const base = process.argv[2], H = { 'X-CRAFT-CONDUCTOR': '1' };
    assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
    assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
    await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
    await page.goto(base + '/#s/alpha/backups');
    const row = (label) => page.locator('.backup-table').first().locator('tr', { hasText: '-' + label + '.tar.gz' });
    await row('v3').getByText(/^In /).waitFor({ timeout: 20000 });
    const said = {};
    for (const label of ['v1', 'v2', 'v3']) said[label] = await row(label).innerText();
    assert.match(said.v1, /Not kept there/);
    assert.doesNotMatch(said.v1, /Copy now/);
    assert.match(said.v2, /In /);
    // The other computer's is in the cloud's list, with Download.
    const theirs = page.locator('tr', { hasText: '20260101-000000-theirs.tar.gz' });
    await theirs.getByRole('button', { name: 'Download' }).waitFor({ timeout: 10000 });
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
