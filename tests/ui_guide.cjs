// The first-time guide in a browser (see test_guide_browser in test_guide.py): New server one section
// at a time, a ready-made setup going straight to World, Back and Edit, Show all options; then the
// Friends page's three hints, Got it on each ending the guide.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
const path = require('node:path');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2];
  const shots = process.env.CRAFT_UI_SHOTS || '';
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [];
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, reducedMotion: 'reduce', locale: 'en-US' });
  await context.addInitScript(() => {
    localStorage.setItem('craft-conductor-sounds', 'off');
    localStorage.setItem('craft-conductor-phone-banner-plain', String(Date.now() + 1e9));
  });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  const post = async (url, data) => assert.equal((await page.request.post(base + url, { data, headers: H })).status(), 200, url);
  await post('/api/login', { password: 'PASSWORD' });
  await post('/api/auth/change', { mode: 'password', secret: 'Owner-Strong-Pass-1' });
  await post('/api/login', { password: 'Owner-Strong-Pass-1' });
  await post('/api/hub/guide', { action: 'start' });

  // New server: Quick start first, the sections after it greyed.
  await page.goto(base + '/#new');
  const bar = page.getByRole('group', { name: 'First-time guide' });
  await bar.waitFor({ timeout: 20000 });
  assert.match(await bar.innerText(), /First-time guide/);
  assert.equal(await page.getByRole('tab', { name: 'Custom setup' }).count(), 0, 'no tabs: one thing at a time');
  await page.locator('.guide-later', { hasText: '1. Server type' }).waitFor();
  if (shots) await page.screenshot({ path: path.join(shots, 'guide-quick.png') });

  // A ready-made setup: straight to World.
  await page.locator('button.choice', { hasText: 'Vanilla Minecraft with friends' }).click();
  await page.locator('.guide-open', { hasText: 'World' }).waitFor();
  assert.match(await bar.innerText(), /Step 3 of 4/);
  assert.match(await page.locator('.guide-done', { hasText: 'Quick start' }).innerText(), /Vanilla Minecraft with friends/);
  assert.match(await page.locator('.guide-done', { hasText: '1. Server type' }).innerText(), /Vanilla/);
  await page.locator('.guide-later', { hasText: '4. Settings' }).waitFor();

  // Back, then Edit on Server type; Next walks on.
  await page.getByRole('button', { name: 'Back', exact: true }).click();
  await page.locator('.guide-open', { hasText: '2. Minecraft version' }).waitFor();
  await page.getByRole('button', { name: 'Edit: 1. Server type' }).click();
  await page.locator('.guide-open', { hasText: '1. Server type' }).waitFor();
  assert.match(await bar.innerText(), /Step 1 of 4/);
  for (const next of ['2. Minecraft version', 'World', '4. Settings']) {
    await page.getByRole('button', { name: 'Next →' }).click();
    await page.locator('.guide-open', { hasText: next }).waitFor();
  }
  await page.getByRole('textbox', { name: /Your Minecraft name/ }).waitFor();  // (so a first server's owner can join it)
  await page.getByRole('checkbox', { name: /EULA/ }).waitFor();
  await page.getByRole('button', { name: 'Create my server', exact: true }).waitFor();
  assert.equal(await page.getByRole('button', { name: 'Next →' }).count(), 0, 'the last step creates');
  if (shots) await page.screenshot({ path: path.join(shots, 'guide-last.png'), fullPage: true });

  // Show all options: the whole form, as everyone else sees it, and the guide is off. A refresh already
  // on its way (its answer still says the guide is on) doesn't bring it back when it lands afterwards.
  const hubCall = /\/api\/hub(\?|$)/;
  await page.route(hubCall, async (route) => {
    const answer = await route.fetch();
    await new Promise((r) => setTimeout(r, 1500));
    await route.fulfill({ response: answer }).catch(() => null);  // (unless the hold was lifted meanwhile)
  });
  page.evaluate(() => { refreshStatus(); }).catch(() => null);
  await page.waitForTimeout(300);  // (asked, with the guide still on)
  await page.getByRole('button', { name: 'Show all options' }).click();
  await page.getByRole('tab', { name: 'Custom setup' }).waitFor();
  await page.waitForTimeout(2000);  // (the late answer has landed)
  assert.equal(await page.evaluate(() => guideOn()), false, "a late answer from before doesn't turn the guide back on");
  await page.unroute(hubCall);
  assert.equal(await bar.count(), 0);
  assert.equal((await (await page.request.get(base + '/api/hub/guide', { headers: H })).json()).active, false);

  // The setup tabs (#397): each controls the panel the form is in, and pressing one leaves focus on it.
  const focused = () => page.evaluate(() => document.activeElement && document.activeElement.textContent);
  const custom = page.getByRole('tab', { name: 'Custom setup' });
  assert.equal(await custom.getAttribute('aria-controls'), 'setup-panel');
  await custom.click();
  await page.waitForFunction(() => document.querySelector('#setup-tab-custom[aria-selected="true"]'));
  assert.equal(await focused(), 'Custom setup');
  assert.equal(await page.locator('#setup-panel[role=tabpanel]').getAttribute('aria-labelledby'), 'setup-tab-custom');
  await page.getByRole('tab', { name: 'Quick start' }).focus();
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.querySelector('#setup-tab-quick[aria-selected="true"]'));
  assert.equal(await focused(), 'Quick start');
  assert.equal(await page.getByRole('tabpanel', { name: 'Quick start' }).count(), 1);

  // The Start colour (#392): Start and Create my server only; not Send, a dialog's answer, a selected tab or card.
  const colours = await page.evaluate(() => {
    const bg = (e) => getComputedStyle(e).backgroundColor;
    const made = (cls) => { const b = document.createElement('button'); b.className = cls; document.body.append(b); const c = bg(b); b.remove(); return c; };
    return { start: bg(document.getElementById('btn-start')), create: made('btn primary big cta'), send: made('btn cc-send-btn'),
      answer: made('btn small primary'), tab: bg(document.querySelector('.setup-tab[aria-selected="true"]')),
      card: (() => { const c = document.createElement('button'); c.className = 'choice selected'; document.getElementById('main').append(c); const v = bg(c); c.remove(); return v; })() };
  });
  assert.equal(colours.create, colours.start);
  for (const other of ['send', 'answer', 'tab', 'card']) assert.notEqual(colours[other], colours.start, `${other} has the Start colour`);

  // The guided server made: the Friends page's hints, Got it on each.
  await post('/api/hub/guide', { action: 'start' });
  await post('/api/hub/guide', { action: 'made' });
  await post('/api/servers/alpha/reach', { way: 'playit' });
  await post('/api/servers/alpha/client', { enabled: true });
  // (the page itself didn't press anything here: it hears of the guide when it asks next, every 2 seconds)
  await page.waitForFunction(() => hubInfo && hubInfo.guide && hubInfo.guide.made, null, { timeout: 20000 });
  await page.goto(base + '/#s/alpha/friends');
  const network = page.locator('.guide-hint', { hasText: 'Works on any network' });
  const invite = page.locator('.guide-hint', { hasText: 'Send to friends' });
  const help = page.locator('.guide-hint', { hasText: 'Help for this page' });
  await network.waitFor({ timeout: 20000 });
  await invite.waitFor({ timeout: 20000 });
  await help.waitFor({ timeout: 20000 });
  if (shots) await page.screenshot({ path: path.join(shots, 'guide-friends.png'), fullPage: true });
  await network.getByRole('button', { name: 'Got it' }).click();
  await network.waitFor({ state: 'detached' });
  await invite.getByRole('button', { name: 'Got it' }).click();
  await invite.waitFor({ state: 'detached' });
  await help.getByRole('button', { name: 'Got it' }).click();
  await help.waitFor({ state: 'detached' });
  await page.waitForTimeout(500);
  const g = await (await page.request.get(base + '/api/hub/guide', { headers: H })).json();
  assert.deepEqual([g.active, g.hints], [false, ['help', 'invite', 'network']]);
  assert.deepEqual(errors, []);
  await browser.close();
  console.log('OK');
})().catch((e) => { console.error(e); process.exit(1); });
