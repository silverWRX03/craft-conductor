// The Home page says why a server's start (or another job) failed (see test_ui_home_failures.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const [base, who] = process.argv.slice(2);
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const phone = who === 'phone';
  const page = await browser.newPage({ viewport: phone ? { width: 375, height: 812 } : { width: 1440, height: 1000 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  if (phone) {   // (invited, for Alpha only)
    await page.goto(base + '/');
    await page.getByRole('button', { name: 'Invited? Sign in with your username' }).click();
    await page.locator('#login-username').fill('sam');
    await page.locator('#login-password').fill('Sam-Strong-Pass-4');
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  } else {
    assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
    assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
    await page.goto(base + '/#servers');
  }
  // (someone invited for this server only isn't told the other one's name)
  const why = `port 25565 is already used by ${phone ? 'another server here' : 'Beta'}, which is running; stop it first, or give this server another port in its Settings`;
  const start = page.getByRole('button', { name: 'Start Alpha', exact: true });
  const told = page.locator('.toast.bad');
  const looks = async (n = 2) => { for (let i = 0; i < n; i++) await page.waitForResponse((r) => /\/api\/hub(\?|$)/.test(r.url())); };
  const tellsOnce = async (text) => {   // (once: not again at the next looks; the owner's has where the details are under it)
    await told.filter({ hasText: text }).waitFor({ timeout: 15000 });
    const seen = await told.allInnerTexts();
    await looks();
    assert.deepEqual(await told.allInnerTexts(), seen);
    assert.deepEqual(seen.map((x) => x.replace(/^⚠\s*/, '').split('\n')[0]), [text]);
    const box = await told.boundingBox(), size = page.viewportSize();
    assert.ok(box.x >= 0 && box.x + box.width <= size.width, JSON.stringify(box));
    await told.click();
    assert.equal(await told.count(), 0);
  };
  const failsElsewhere = async () => {   // (not from the card: another person, the Schedule...)
    assert.equal((await page.request.post(base + '/api/servers/alpha/server/start', { data: {}, headers: H })).status(), 200);
  };
  await start.waitFor();
  await looks();
  assert.equal(await told.count(), 0);   // (what failed before the page was opened)
  await start.click();
  await tellsOnce(`Alpha: Starting: ${why}`);
  // The server's own page doesn't say it again
  await page.getByRole('link', { name: 'Open Alpha', exact: true }).click();
  await page.locator('#server-title').filter({ hasText: 'Alpha' }).waitFor();
  await looks();
  assert.equal(await told.count(), 0);
  // ...and says the next one itself, once: not Home too afterwards
  await failsElsewhere();
  await tellsOnce(`Starting: ${why}`);
  await page.goto(base + '/#servers');
  await start.waitFor();
  await looks();
  assert.equal(await told.count(), 0);
  // Started from the card, and another page open when it fails
  await start.click();
  await page.goto(base + '/#help');
  await tellsOnce('Alpha: Starting: the server stopped while starting');
  if (!phone) {
    // What nobody asked for here, while another page was open: over before Home is opened
    await page.goto(base + '/#s/main/dashboard');
    await looks(1);
    await failsElsewhere();
    await looks();
    await page.goto(base + '/#servers');
    await start.waitFor();
    await looks();
    assert.equal(await told.count(), 0);
  }
  // ...and while Home is open: said there
  await page.goto(base + '/#servers');
  await start.waitFor();
  await looks(1);
  await failsElsewhere();
  await tellsOnce(`Alpha: Starting: ${why}`);
  // One that goes well says nothing more than before
  await start.click();
  await page.getByText('Starting Alpha…').waitFor();
  await looks();
  assert.equal(await told.count(), 0);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
