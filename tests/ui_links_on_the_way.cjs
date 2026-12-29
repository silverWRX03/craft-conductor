// The Friends page while its links are being made (see test_ui_no_answer.py): it says so, and no longer once they're there
// or can't be had (#833).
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
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); localStorage.setItem('craft-conductor-lang', 'de'); });
  const waits = page.getByText('Einladungslinks für Freunde werden erstellt…');
  const links = page.locator('.invite').first();
  let answer = null;
  await page.route('**/api/servers/alpha/client', async (route) => {
    if (route.request().method() !== 'GET' || !answer) return route.continue();
    await answer;
    return route.continue();
  });

  // A first opening makes them (a server that never had any).
  await page.goto(base + '/#s/alpha/friends');
  await links.waitFor();
  assert.equal(await waits.count(), 0);

  // It takes long: said until they're there.
  let go;
  answer = new Promise((ok) => { go = ok; });
  await page.reload();
  await waits.waitFor();
  assert.equal(await links.count(), 0);
  go();
  await links.waitFor();
  assert.equal(await waits.count(), 0);

  // Sharing hasn't started yet at the first look: the page looks again by itself (#841).
  await page.unroute('**/api/servers/alpha/client');
  let looks = 0;
  await page.route('**/api/servers/alpha/client', async (route) => {
    const r = await route.fetch(), body = await r.json();
    if (looks++ === 0) body.share.running = false;
    return route.fulfill({ response: r, json: body });
  });
  await page.reload();
  await page.getByText('Das Teilen beginnt in ein paar Sekunden.').waitFor();
  await page.getByText('Geteilt auf Port').waitFor();
  assert.equal(looks, 2);

  // It can't be had: why, and nothing that says it's still on its way.
  await page.unroute('**/api/servers/alpha/client');
  await page.route('**/api/servers/alpha/client', async (route) => {
    await new Promise((ok) => setTimeout(ok, 1500));
    return route.abort('internetdisconnected');
  });
  await page.reload();
  await waits.waitFor();
  await page.locator('#toasts .toast.bad').first().waitFor();
  assert.equal(await waits.count(), 0);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
