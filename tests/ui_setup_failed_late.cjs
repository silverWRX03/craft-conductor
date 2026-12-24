// Three servers made in the browser (see test_ui_setup_failed_late.py, #623): one that works, and two whose setup
// fails though everything is installed, the second with phones to be let in once it's made. Those say only what went
// wrong, on the server's Dashboard: not that it's ready, no invite, no Remote access window.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [], applied = [];
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce', locale: 'en-US' });
  await context.addInitScript(() => {
    localStorage.setItem('craft-conductor-sounds', 'off');
    window.said = [];  // (each message as it comes: they go by themselves)
    addEventListener('DOMContentLoaded', () => new MutationObserver((all) => all.forEach((m) => m.addedNodes.forEach((n) => {
      if (n.classList && n.classList.contains('toast')) window.said.push((n.classList.contains('bad') ? 'bad: ' : 'ok: ') + n.innerText);
    }))).observe(document.body, { childList: true, subtree: true }));
  });
  const page = await context.newPage();
  page.setDefaultTimeout(60000);
  page.on('pageerror', (e) => errors.push(e.message));
  const post = async (url, data) => assert.equal((await page.request.post(base + url, { data, headers: H })).status(), 200, url);
  await post('/api/login', { password: 'PASSWORD' });
  await post('/api/auth/change', { mode: 'password', secret: 'Owner-Strong-Pass-1' });
  await post('/api/login', { password: 'Owner-Strong-Pass-1' });
  await page.route('**/api/hub/network/apply', (route) => {  // (never really: the panel stays as it is)
    applied.push(route.request().method());
    return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
  });

  const make = async (motd, phones) => {
    await page.goto(base + '/#new');
    await page.getByRole('tab', { name: 'Custom setup' }).click();
    await page.locator('button.choice', { hasText: 'Lightweight and quick to update' }).click();  // (the rest of the form comes after this)
    await page.waitForFunction(() => typeof setupState.rerender === 'function');
    await page.evaluate(([name, remote]) => {
      Object.assign(setupState, { loader: 'fabric', minecraft: '1.21.1', motd: name, reach: 'home', remoteAfterCreate: remote });
      setupState.rerender();
      window.said = [];
    }, [motd, phones]);
    await page.getByLabel(/I accept the/).check();
    await page.getByRole('button', { name: 'Create my server', exact: true }).click();
    await page.waitForFunction(() => /^#s\/[^/]+\/setup$/.test(location.hash));
    await page.waitForFunction(() => /^#s\/[^/]+\/(?!setup$)/.test(location.hash));
    await page.waitForTimeout(2500);  // (one more look at the server: nothing else comes)
    return page.evaluate(() => ({ hash: location.hash, said: window.said, followup: sessionStorage.getItem(SETUP_FOLLOWUP_KEY),
      phones: [...document.querySelectorAll('button')].filter((b) => ['Continue to Friends', 'Finish setup'].includes(b.innerText)).length }));
  };

  const works = await make('Works', false);
  assert.equal(works.hash, '#s/works/friends');
  assert.ok(works.said.some((x) => x.includes("Your server is ready. Here's your friends' invite.")), JSON.stringify(works));

  for (const [motd, phones] of [['Late friends', false], ['Late phones', true]]) {
    const late = await make(motd, phones);
    const about = JSON.stringify(late);
    assert.equal(late.hash, `#s/${motd.toLowerCase().replace(' ', '-')}/dashboard`, about);
    assert.equal(late.said.length, 1, about);
    assert.match(late.said[0], /^bad: [^]*the backups can't be read/, about);
    assert.equal(late.phones, 0, about);
    assert.equal(late.followup, null, about);
  }
  assert.deepEqual(applied, []);
  assert.deepEqual(errors, []);
  await browser.close();
  console.log('OK');
})().catch((e) => { console.error(e); process.exit(1); });
