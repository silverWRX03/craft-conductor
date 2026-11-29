// The Server icon card and the Discord webhook help link (see test_ui_server_icon.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2], picture = process.argv[3];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [];
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
  await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'password', secret: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);

  // Settings: the webhook help link, and the icon card (a wide picture becomes 64 × 64).
  await page.goto(base + '/#s/alpha/settings');
  const help = page.getByRole('link', { name: /How to make a webhook/ });
  await help.waitFor();
  assert.match(await help.getAttribute('href'), /^https:\/\/support\.discord\.com\//);
  assert.equal(await help.getAttribute('target'), '_blank');
  assert.match(await help.getAttribute('rel'), /noopener/);
  const iconCard = page.locator('.card', { has: page.getByRole('heading', { name: 'Server icon' }) });
  await iconCard.waitFor();
  assert.match(await iconCard.innerText(), /Minecraft's own picture/);
  await iconCard.locator('input[type=file]').setInputFiles(picture);
  // (when Minecraft shows it: in the message, and behind the card's ⓘ)
  await page.locator('#toasts .toast', { hasText: 'Server icon saved. Minecraft shows it from the next restart.' }).waitFor();
  await iconCard.locator('img.server-icon').waitFor();
  await page.goto(base + '/#servers');
  await page.locator('.server-card img.server-icon').first().waitFor();

  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
