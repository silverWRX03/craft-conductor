// The owner on a phone while setup waits for a mod downloaded by hand (see test_ui_hand_downloads_phone.py,
// #361). The page is told it's on another device (as over Tailscale): what's downloaded is saved on the phone.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [];
  const context = await browser.newContext({ viewport: { width: 390, height: 760 }, isMobile: true, hasTouch: true, reducedMotion: 'reduce' });
  await context.addInitScript(() => {
    localStorage.setItem('craft-conductor-sounds', 'off');
    localStorage.setItem('craft-conductor-phone-banner-plain', String(Date.now() + 1e9));
  });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  await page.route(/\/api\/hub(\?|$)/, async (route) => {  // (another device: not this computer)
    const r = await route.fetch();
    return route.fulfill({ response: r, json: { ...(await r.json()), local: false } });
  });
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'password', secret: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);

  await page.goto(base + '/#s/main/setup');
  const drop = page.getByRole('button', { name: /Drag mods that were downloaded here/ });
  await drop.waitFor({ timeout: 20000 });
  const panel = page.locator('.mod-manager-drawer');
  await panel.getByText('Player Animation Library').first().waitFor();
  await panel.getByText(/Downloads are saved on this device/).waitFor();
  const text = await panel.innerText();
  // Only what applies on the phone: nothing about the computer's Downloads folder, or choosing a folder there.
  assert.doesNotMatch(text, /in your Downloads folder|Not found in your Downloads folder|looks for them by itself/, text);
  assert.equal(await panel.getByRole('button', { name: 'Choose the folder…' }).count(), 0);
  assert.doesNotMatch(text, /Load downloaded mods/);  // (no such button in this panel)
  // The exact file: its download, not its page.
  assert.match(await panel.getByRole('link', { name: /Download/ }).first().getAttribute('href'), /\/download\/1$/);
  // Room for the list: the box to drop the files on is one line.
  const box = await drop.boundingBox();
  assert.ok(box.height < 90, `the drop box is ${Math.round(box.height)} px high`);
  const row = await panel.locator('.mod-manager-row').first().boundingBox();
  assert.ok(row.y + row.height <= 760, 'the mod is on the screen');
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
