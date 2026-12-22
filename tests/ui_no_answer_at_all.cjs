// Requests that get no answer and no error either, as on a phone in airplane mode with Tailscale on (#567; see
// test_ui_no_answer.py): the page says so by itself, and works again once the connection is back. An answer that is
// only slow, from a Craft Conductor that does answer other things, is waited for. And a cloud sign-in whose time ran
// out is said, in the page's language (#565).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const errors = [];
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const json = (route, body) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  assert.equal((await context.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await context.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
  await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); localStorage.setItem('craft-conductor-lang', 'es'); });
  const open = async (hash) => {
    const page = await context.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    await page.goto(base + hash);
    return page;
  };
  const note = (page) => page.locator('#toasts .toast', { hasText: 'Craft Conductor no respondió' });
  const check = (page) => page.getByRole('button', { name: 'Comprobar ahora' }).first();
  const updates = '**/api/servers/alpha/updates/check';

  const unreachable = async () => {
    const page = await open('/#s/alpha/updates');
    await check(page).waitFor();
    await page.route('**/api/**', () => {});  // (never answered)
    await check(page).click();
    await note(page).first().waitFor({ timeout: 20000 });
    assert.equal(await note(page).first().locator('span').last().innerText(),
      'Craft Conductor no respondió. Comprueba la conexión de este dispositivo y vuelve a intentarlo.');
    // The connection is back: the next press is answered, with no reload.
    await page.unroute('**/api/**');
    let asked = 0;
    await page.route(updates, (route) => { asked++; json(route, { ok: true }); });
    await check(page).click();
    await page.waitForTimeout(1500);
    assert.equal(asked, 1);
    assert.equal(await page.locator('#state-pill').innerText().then((x) => /reconect|reconnect/i.test(x)), false);
  };

  const slow = async () => {
    const page = await open('/#s/alpha/updates');
    await check(page).waitFor();
    let answered = 0;
    await page.route(updates, async (route) => {
      await new Promise((ok) => setTimeout(ok, 22000));  // (longer than the page waits before it asks if anyone's there)
      answered++;
      await json(route, { ok: true });
    });
    await check(page).click();
    await page.waitForTimeout(24000);
    assert.equal(answered, 1);
    assert.equal(await note(page).count(), 0, 'a slow answer was taken for none');
    assert.equal(await page.locator('#toasts .toast.bad').count(), 0);
  };

  const signInTime = async () => {
    const page = await context.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    let signin = null;
    await page.route('**/api/hub/cloud', async (route) => {
      const real = await (await route.fetch()).json();
      await json(route, { ...real, signin });
    });
    const card = async (state) => {
      signin = { service: 'drive', link: 'https://accounts.google.com/', minutes: 10, ...state };
      await page.goto(base + '/#servers');
      await page.goto(base + '/#craft-conductor');
      await page.reload();
      await page.getByRole('button', { name: 'Carpetas', exact: true }).click();
      await page.locator('.cloud-card').waitFor({ timeout: 20000 });
      return page.locator('.cloud-card');
    };
    let box = await card({ state: 'waiting', error: '' });
    assert.match(await box.innerText(), /Esperando el inicio de sesión… \(hasta 10 minutos\)/);
    box = await card({ state: 'cancelled', error: 'The sign-in took longer than 10 minutes: start it again. Did Google say '
      + '"rate_limit_exceeded"? Then try again later, or use your own Google client ID (Advanced).' });
    assert.equal(await box.getByRole('alert').innerText(), 'El inicio de sesión tardó más de 10 minutos: empiézalo de nuevo. '
      + '¿Google dijo "rate_limit_exceeded"? Entonces inténtalo más tarde, o usa tu propio ID de cliente de Google (Avanzado).');
    box = await card({ state: 'cancelled', error: '' });  // (Cancel was pressed: nothing to say)
    assert.equal(await box.getByRole('alert').count(), 0);
  };

  const menuLabel = async () => {  // (#566)
    const page = await open('/#servers');
    await page.locator('#cc-app-menu').waitFor();
    assert.equal(await page.locator('#cc-app-menu').getAttribute('aria-label'), 'Menú');
  };

  const parts = { unreachable, slow, signInTime, menuLabel };
  const only = process.env.CRAFT_UI_PART;  // (one part by itself, to look into it)
  await Promise.all(only ? [parts[only]()] : Object.values(parts).map((part) => part()));
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
