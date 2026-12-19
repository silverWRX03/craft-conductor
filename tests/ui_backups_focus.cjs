// The Backups page keeps the keyboard focus while the page's status comes every two seconds, and doesn't
// ask for the list of backups again each time (see test_ui_backups_focus.py).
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
  const login = await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H });
  if (login.status() !== 200) {  // (a later run: the first one set the PIN)
    assert.equal((await page.request.post(base + '/api/login', { data: { password: '2468' }, headers: H })).status(), 200);
  } else {
    assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
  }
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });

  let comeNow = () => {};
  if (process.argv[4] === 'slow') {  // (the page's first status comes late, after the list is drawn: #505)
    const late = new Promise((done) => { comeNow = done; });
    let first = true;
    await page.route((url) => url.pathname === '/api/servers/alpha/status', async (route) => {
      if (first) { first = false; await late; }
      await route.continue();
    });
  }
  await page.goto(base + '/#s/alpha/backups');
  const check = page.locator('.backup-table button', { hasText: /^Check$/ }).first();
  await check.waitFor({ timeout: 20000 });
  await check.focus();
  await check.evaluate((b) => { b.dataset.same = '1'; });  // (marks this very node: a rebuilt list has a new one)
  comeNow();
  const asked = [];
  page.on('request', (r) => { if (new URL(r.url()).pathname === '/api/servers/alpha/backups') asked.push(1); });
  await page.waitForTimeout(process.argv[3] === 'running' ? 8500 : 6500);  // (three or more of the page's status updates)
  assert.ok(await check.evaluate((b) => b === document.activeElement), 'the focus left the Check button');
  assert.ok(await page.evaluate(() => document.activeElement && document.activeElement.dataset.same === '1'), 'the focused button was replaced by a new one');
  assert.ok(asked.length <= 1, `the list of backups was asked for ${asked.length} times`);
  const restore = page.locator('.backup-table button', { hasText: /^Restore…$/ }).first();
  assert.equal(await restore.isEnabled(), process.argv[3] === 'stopped', 'Restore… is for a stopped server');
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });

