// The friend's page: each of its files is lost once while it opens; it opens itself again, whole (see test_ui_join_lost.py, #818).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const url = process.argv[2];
  const files = ['i18n.js', 'rich.js', 'pager.js', 'join.js', 'style.css'];
  await Promise.all(files.map(async (file) => {
    const page = await (await browser.newContext()).newPage(), errors = [];
    let lost = 0, opened = 0;
    page.on('console', (m) => { if (/Content Security Policy/.test(m.text())) errors.push(m.text()); });
    page.on('request', (r) => { if (r.isNavigationRequest()) opened += 1; });
    await page.route((u) => u.pathname.endsWith('/' + file), (route) => (lost++ ? route.continue() : route.abort('connectionreset')));
    await page.goto(url);
    await page.locator('.join-head h1').getByText('Friends').waitFor({ timeout: 20000 });
    await page.waitForFunction((n) => performance.getEntriesByType('navigation')[0].type === 'reload' && document.styleSheets.length >= n, 3, { timeout: 20000 });
    assert.equal(opened, 2, `${file}: opened again once`);
    assert.deepEqual(errors, []);
  }));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
