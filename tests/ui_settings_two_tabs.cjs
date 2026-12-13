// A server's Settings saved from two tabs: each save changes only what was changed in its tab (#490).
// Tab 2 changes Memory and saves; tab 1, opened before that, changes Check every and saves. Both stay.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [];
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
  await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  const one = await context.newPage();
  one.on('pageerror', (e) => errors.push(e.message));
  assert.equal((await one.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await one.request.post(base + '/api/auth/change', { data: { mode: 'password', secret: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  assert.equal((await one.request.post(base + '/api/login', { data: { password: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  // (the test's other server has alpha's port 25565: a port of its own, so a whole form can be saved)
  assert.equal((await one.request.post(base + '/api/servers/alpha/settings', { data: { port: 25570 }, headers: H })).status(), 200);
  const open = async (page) => {
    await page.goto(base + '/#s/alpha/settings');
    await page.getByLabel('Memory (e.g. 6G)', { exact: true }).waitFor({ timeout: 20000 });
  };
  const save = async (page) => {
    const done = page.waitForResponse((r) => new URL(r.url()).pathname.endsWith('/settings') && r.request().method() === 'POST');
    await page.getByRole('button', { name: 'Save settings', exact: true }).click();
    assert.equal((await done).status(), 200);
    await page.waitForTimeout(500);
  };
  await open(one);
  const memory = await one.getByLabel('Memory (e.g. 6G)', { exact: true }).inputValue();
  const newMemory = memory === '3G' ? '5G' : '3G';
  const two = await context.newPage();
  two.on('pageerror', (e) => errors.push(e.message));
  await open(two);
  await two.getByLabel('Memory (e.g. 6G)', { exact: true }).fill(newMemory);
  await save(two);
  await one.getByLabel('Check every (e.g. 6h, 30m)', { exact: true }).fill('7h');
  await save(one);
  await open(two);
  await two.reload();
  await two.getByLabel('Memory (e.g. 6G)', { exact: true }).waitFor({ timeout: 20000 });
  const after = { memory: await two.getByLabel('Memory (e.g. 6G)', { exact: true }).inputValue(),
    check: await two.getByLabel('Check every (e.g. 6h, 30m)', { exact: true }).inputValue() };
  assert.deepEqual(after, { memory: newMemory, check: '7h' });
  assert.deepEqual(errors, []);
  await browser.close();
  console.log('ok');
})().catch((e) => { console.error(e); process.exit(1); });
