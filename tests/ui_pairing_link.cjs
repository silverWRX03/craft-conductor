// A pairing link opens the pairing page (see test_ui_pairing_link.py, #356), however it's reached: in a tab
// already on the sign-in page (only the address changes), with a request answered "signed out" meanwhile,
// and with its "=" written %3D.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2];
  const errors = [];
  const context = await browser.newContext({ viewport: { width: 390, height: 760 }, isMobile: true, hasTouch: true });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  const pairing = page.getByText('Pair this phone with your Minecraft server manager?');

  // Signed out, on the sign-in page; then the pairing link in the same tab.
  await page.goto(base + '/');
  await page.locator('#login').waitFor();
  await page.evaluate(() => { location.hash = '#pair=ABCD-EFGH-JKLM'; });
  await pairing.waitFor({ timeout: 10000 });
  assert.equal(await page.locator('#login').isVisible(), false);
  // A request answered "signed out" while it shows doesn't swap it for the sign-in page.
  await page.evaluate(() => api('/api/hub').catch(() => null));
  await page.waitForTimeout(300);
  assert.equal(await pairing.isVisible(), true);
  assert.equal(await page.locator('#login').isVisible(), false);

  // A new tab with the link as some apps pass it on ("=" written %3D).
  const other = await context.newPage();
  other.on('pageerror', (e) => errors.push(e.message));
  await other.goto(base + '/#pair%3DWXYZ-2345-6789');
  await other.getByText('Pair this phone with your Minecraft server manager?').waitFor({ timeout: 10000 });
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
