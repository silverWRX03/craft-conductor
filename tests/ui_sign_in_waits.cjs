// The sign-in page while signing everyone out isn't finished (see test_ui_sign_in_waits.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
const fs = require('node:fs');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const [base, free] = process.argv.slice(2), errors = [];
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  await context.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); localStorage.setItem('craft-conductor-lang', 'es'); });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto(base + '/');
  await page.locator('#login').waitFor({ state: 'visible', timeout: 6000 });
  await page.locator('#login-password').fill('PASSWORD');
  await page.locator('#login-password').press('Enter');
  const said = page.locator('#login-error');
  await said.filter({ hasText: 'El cierre de sesión aún no ha terminado' }).waitFor({ timeout: 15000 });
  assert.ok(await said.isVisible());
  assert.doesNotMatch(await said.innerText(), /json|Errno|WinError|\\|\//);
  // The file is free again: the same button, and the page opens.
  fs.writeFileSync(free, '');
  await page.locator('#login-password').press('Enter');
  await page.locator('#app').waitFor({ state: 'visible', timeout: 20000 });
  assert.deepEqual(errors, []);
  console.log('told, then signed in');
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
