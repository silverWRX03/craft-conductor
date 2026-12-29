// The Backups page while the cloud doesn't answer (see test_ui_cloud_list_after_copy.py, #843).
// argv: the page's address and the backup's name. Prints "looking", then waits for a line on stdin.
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
  let lists = 0;
  page.on('request', (r) => { if (r.url().includes('/api/backups/cloud?list') || r.url().includes('/backups/cloud?list')) lists++; });
  await page.goto(base + '/#s/alpha/backups');
  const row = page.locator('.backup-table').first().locator('tbody tr').filter({ hasText: name });
  const inCloud = page.locator('.card', { has: page.locator('h3', { hasText: /^In / }) });
  await row.waitFor({ timeout: 30000 });
  await row.getByText('Looking…').waitFor();
  await row.getByRole('button', { name: 'Restore…' }).waitFor();
  await inCloud.getByText('Looking…').waitFor();
  // The page's status comes every few seconds: the cloud isn't asked again meanwhile.
  await page.waitForTimeout(6000);
  assert.equal(lists, 1);
  console.log('looking');
  const rl = readline.createInterface({ input: process.stdin });
  await new Promise((done) => rl.once('line', done));
  rl.close();
  // It's given up: why, with Try again, and the backup can be copied by hand.
  await inCloud.getByText("the cloud didn't answer in time").waitFor({ timeout: 30000 });
  await row.getByRole('button', { name: 'Copy now' }).waitFor();
  assert.equal(await page.getByText('Looking…').count(), 0);
  await inCloud.getByRole('button', { name: 'Try again' }).click();
  await page.waitForTimeout(1000);
  assert.equal(lists, 2);
  await inCloud.getByRole('button', { name: 'Try again' }).waitFor();
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
