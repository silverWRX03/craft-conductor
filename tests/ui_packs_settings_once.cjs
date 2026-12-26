// What a modpack set differently is said once (see test_ui_packs_settings_once.py, #658). argv: the control panel, the server's id
// (its first try failed), the owner's password, the file that lets the setup go on, "left" (the setup page is left while it runs) or
// "open in a tab" (it stays open in a tab nobody looks at), and an invited person's cookie. Prints the message's lines, as JSON.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
const fs = require('node:fs');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const [base, sid, password, go, what, invited] = process.argv.slice(2);
  const errors = [];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const device = async () => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
    await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });
    return context;
  };
  const signIn = async (context) => assert.equal((await context.request.post(base + '/api/login', { data: { password }, headers: H })).status(), 200);
  const open = async (context) => {
    const page = await context.newPage();
    page.setDefaultTimeout(60000);
    page.on('pageerror', (e) => errors.push(e.message));
    page.asked = 0;  // (how often it asked for the setup page's answer, which has the message)
    page.on('request', (r) => { if (r.method() === 'GET' && new URL(r.url()).pathname === `/api/servers/${sid}/setup`) page.asked += 1; });
    return page;
  };
  const told = (page) => page.getByRole('alertdialog').filter({ hasText: 'The modpack has its own server settings' });
  const looked = async (page) => {  // (two of its rounds of asking how the server is)
    for (let i = 0; i < 2; i++) await page.waitForResponse((r) => new URL(r.url()).pathname === `/api/servers/${sid}/status`);
    await page.waitForTimeout(300);
  };
  const dashboard = async (page) => { await page.goto(`${base}/#s/${sid}/dashboard`); await looked(page); };
  const done = async (page) => {
    for (let i = 0; i < 600; i++) {
      const s = (await (await page.request.get(base + '/api/hub', { headers: H })).json()).servers.find((x) => x.id === sid);
      if (!s.setup_pending && !s.job) return;
      await page.waitForTimeout(100);
    }
    assert.fail("the setup didn't end");
  };

  const pc = await device();
  await signIn(pc);
  const page = await open(pc);
  await page.goto(`${base}/#s/${sid}/setup`);
  await page.getByRole('button', { name: 'Create my server', exact: true }).click();
  await page.getByText('Creating your server…').waitFor();
  let shown;
  if (what === 'left') {
    await page.getByRole('link', { name: '← All servers' }).click();
    await page.getByText('Your servers', { exact: true }).first().waitFor();
    fs.writeFileSync(go, '');
    await done(page);
    await page.waitForTimeout(2500);
    assert.equal(await told(page).count(), 0);  // (the server isn't open yet)
    // Someone signed in here meanwhile who may not see its settings: nothing's said, and it isn't used up.
    const mine = await pc.cookies();
    await pc.clearCookies();
    const [name, value] = invited.split(/=(.*)/s);
    await pc.addCookies([{ name, value, url: base }]);
    const theirs = await open(pc);
    await dashboard(theirs);
    assert.equal(await theirs.evaluate(() => hubInfo.role), 'user');
    assert.deepEqual([await told(theirs).count(), theirs.asked], [0, 0]);
    await theirs.close();
    await pc.clearCookies();
    await pc.addCookies(mine);
    page.asked = 0;
    await page.goto(`${base}/#s/${sid}/dashboard`);
    await told(page).waitFor();
    shown = await told(page).locator('li').allInnerTexts();
    await told(page).getByRole('button', { name: 'Got it', exact: true }).click();
    await looked(page);
    assert.deepEqual([await told(page).count(), page.asked], [0, 1]);
  } else {
    // (as a tab in the background is: its page asks for nothing until it's looked at again)
    const hide = (hidden) => page.evaluate((x) => { Object.defineProperty(document, 'hidden', { value: x, configurable: true }); document.dispatchEvent(new Event('visibilitychange')); }, hidden);
    await hide(true);
    fs.writeFileSync(go, '');
    const other = await open(pc);
    await other.goto(`${base}/#servers`);
    await done(other);
    await other.goto(`${base}/#s/${sid}/dashboard`);
    await told(other).waitFor();
    shown = await told(other).locator('li').allInnerTexts();
    assert.ok(page.url().endsWith('/setup'), page.url());
    await hide(false);
    await page.waitForFunction(() => location.hash.endsWith('/dashboard'));
    await looked(page);
    assert.equal(await told(page).count(), 0);
    await other.close();
  }
  // Never again: at the next opening, with the page loaded again, from the setup page's address; nor on another device.
  await page.getByRole('link', { name: '← All servers' }).click();
  await dashboard(page);
  await page.reload();
  await looked(page);
  await page.goto(`${base}/#s/${sid}/setup`);
  await page.waitForFunction(() => location.hash.endsWith('/dashboard'));
  await looked(page);
  assert.equal(await told(page).count(), 0);
  const phone = await device();
  await signIn(phone);
  const there = await open(phone);
  await dashboard(there);
  assert.deepEqual([await told(there).count(), there.asked], [0, 0]);
  assert.deepEqual(errors, []);
  await browser.close();
  console.log(JSON.stringify(shown));
})().catch((e) => { console.error(e); process.exit(1); });
