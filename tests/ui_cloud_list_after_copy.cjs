// A copy that finishes shows in the cloud list without a reload (see test_ui_cloud_list_after_copy.py).
// argv: the page's address and the backup's name. Prints "uploading", then waits for a line on stdin.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
const readline = require('node:readline');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const [base, name] = process.argv.slice(2);
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  await page.goto(base + '/#s/alpha/backups');
  await page.locator('.backup-table').first().getByText('Uploading 45%').waitFor({ timeout: 20000 });
  const inCloud = page.locator('.card', { has: page.locator('h3', { hasText: /^In / }) });
  await inCloud.getByText('No copies there yet.').waitFor({ timeout: 20000 });
  console.log('uploading');
  const rl = readline.createInterface({ input: process.stdin });
  await new Promise((done) => rl.once('line', done));
  rl.close();
  // The page's status comes every few seconds: within a few of them the list has the copy, no reload.
  await inCloud.getByText(name).waitFor({ timeout: 20000 }).catch(async (e) => { console.error('card:', await inCloud.innerText()); throw e; });
  assert.match(await inCloud.innerText(), /1 copy/);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
