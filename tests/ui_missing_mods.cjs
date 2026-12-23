// The Dashboard's box when mods are missing, in a real browser (see test_ui_missing_mods.py): every missing mod is
// named, one button adds them all, and Start gets the server going; when one can't be had, the box says why the
// start installed nothing (#582).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const [base, which, shots] = process.argv.slice(2);
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const page = await browser.newPage({ viewport: which === 'left' ? { width: 390, height: 844 } : { width: 1440, height: 1000 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const shot = async (name) => { if (shots) await page.screenshot({ path: `${shots}/${which}-${name}.png` }); };
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
  await page.goto(base + '/#s/alpha/dashboard');
  const start = page.locator('#btn-start');
  const ready = () => page.waitForFunction(() => { const b = document.querySelector('#btn-start'); return b && !b.disabled; }, null, { timeout: 30000 });
  const box = page.locator('.problem');
  await ready();
  await start.click();
  await box.waitFor();
  if (which === 'all') {
    await box.getByText("Needed mods aren't installed: balm, shogi").waitFor();
    await shot('1-missing');
    await box.getByRole('button', { name: 'Add balm, shogi', exact: true }).click();
    await box.getByText("Added Balm, Shogi: they're installed with the next update check or start").waitFor();
    await shot('2-added');
    await box.getByRole('button', { name: 'Start the server' }).click();
    for (let i = 0; i < 150; i++) {
      if ((await (await page.request.get(base + '/api/servers/alpha/status')).json()).state === 'running') break;
      await page.waitForTimeout(200);
    }
    await box.waitFor({ state: 'detached' });
    await shot('3-running');
  } else {
    await box.getByRole('button', { name: 'Add balm, nowhere', exact: true }).click();
    await box.getByText("A mod needs nowhere, which isn't installed").waitFor();  // (only what's left is offered)
    await box.getByRole('button', { name: 'Add nowhere', exact: true }).waitFor();
    await ready();
    await start.click();
    await box.getByText('Nothing was installed or updated before this start:').waitFor();
    assert.match(await box.innerText(), /Waystones 1\.0 needs nowhere/);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'no sideways scrolling');
    await box.scrollIntoViewIfNeeded();
    await shot('why');
  }
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
