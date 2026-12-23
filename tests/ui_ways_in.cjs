// "Allow access from phones and other computers" off, while Tailscale still lets devices in (#569; see
// test_ui_ways_in.py): said under the switch, with the button that stops it.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const [, , base, password] = process.argv;
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const post = async (path, data) => assert.equal((await context.request.post(base + path, { data, headers: H })).status(), 200, path);
  await post('/api/login', { password: 'PASSWORD' });
  await post('/api/auth/change', { mode: 'password', secret: password });
  await post('/api/hub/network', { enabled: true });
  await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); localStorage.setItem('craft-conductor-lang', 'es'); });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(base + '/');
  await page.waitForFunction(() => typeof openRemoteAccess === 'function' && document.documentElement.lang === 'es');
  await page.evaluate(() => openRemoteAccess());
  const box = page.locator('#remote');
  const allow = box.getByLabel('Permitir acceso desde teléfonos y otros ordenadores', { exact: true });
  const still = box.getByText('Los teléfonos y otros ordenadores aún pueden entrar por Tailscale: tiene su propio interruptor.', { exact: false });
  await allow.waitFor();
  assert.equal(await allow.isChecked(), true);
  assert.equal(await still.count(), 0);  // (while it's on, there's nothing to warn about)
  await allow.uncheck();
  await still.waitFor({ timeout: 10000 });
  if (process.env.CRAFT_UI_SHOT) { await still.scrollIntoViewIfNeeded(); await page.screenshot({ path: process.env.CRAFT_UI_SHOT }); }
  assert.equal(await box.locator('.notice', { hasText: 'Cloudflare: tiene' }).count(), 0);
  await box.locator('.notice', { hasText: 'aún pueden entrar por Tailscale' }).getByRole('button', { name: 'Dejar de usar Tailscale para esto' }).click();
  await still.waitFor({ state: 'detached', timeout: 10000 });
  assert.equal(await allow.isChecked(), false);
  assert.deepEqual(errors, []);
  await browser.close();
  console.log('ok');
})().catch((e) => { console.error(e); process.exit(1); });
