// An answer that comes late draws the setup form again while someone is in one of its fields (#845; see test_ui_setup_cursor.py):
// the cursor stays in that field, at the same place in its text.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const base = process.argv[2], errors = [];
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const r = await context.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: { 'X-CRAFT-CONDUCTOR': '1' } });
  assert.equal(r.status(), 200);
  await context.addInitScript(() => {
    localStorage.setItem('craft-conductor-sounds', 'off');
    sessionStorage.setItem('craft-conductor-password-prompt-dismissed', '1');  // (it takes the cursor when it opens)
  });

  // The setup page; `late()`: the newest Minecraft for its server type is known now, and `old` is drawn again.
  const visit = async () => {
    const page = await context.newPage();
    page.on('pageerror', (e) => errors.push(e.message));
    let answer;
    const known = new Promise((ok) => { answer = ok; });
    await page.route(/\/api\/hub\/setup\/newest/, async (route) => { await known; return route.fulfill({ json: { minecraft: '1.99.1' } }); });
    await page.goto(base + '/#s/main/setup');
    await page.getByRole('button', { name: 'Create my server', exact: true }).waitFor({ timeout: 60000 });
    const late = async (field) => {
      const old = await field.elementHandle();
      answer();
      await page.waitForFunction((e) => !e.isConnected, old, { timeout: 60000 });
      await page.waitForTimeout(500);  // (it's drawn a second time, once the mods are checked for that version)
    };
    return { page, late, on: (field) => field.evaluate((e) => e === document.activeElement) };
  };
  const parts = {
    async name() {
      const v = await visit(), name = v.page.getByLabel('Server name (shown in the server list)');
      await name.fill('My wrld');
      await name.press('End');
      for (let i = 0; i < 3; i++) await v.page.keyboard.press('ArrowLeft');
      await v.late(name);
      assert.equal(await v.on(name), true, 'the cursor left the name');
      await v.page.keyboard.type('o');
      assert.equal(await name.inputValue(), 'My world');
    },
    async players() {
      const v = await visit(), most = v.page.getByLabel('Max players', { exact: true });
      await most.fill('3');
      await v.late(most);
      assert.equal(await v.on(most), true, 'the cursor left Max players');
      await v.page.keyboard.type('5');
      assert.equal(await most.inputValue(), '35');
    },
    async difficulty() {
      const v = await visit(), field = v.page.locator('label', { hasText: /^Difficulty/ }).locator('select').first();
      await field.focus();
      await v.late(field);
      assert.equal(await v.on(field), true, 'the focus left Difficulty');
    },
    async eula() {
      const v = await visit(), box = v.page.getByLabel(/^I accept the/);
      await box.focus();
      const was = await box.isChecked();
      await v.late(box);
      await v.page.keyboard.press('Space');
      assert.equal(await box.isChecked(), !was, 'Space went elsewhere than to the EULA box');
    },
  };
  const failed = [];
  for (const [name, part] of Object.entries(parts)) await part().catch((e) => failed.push(`${name}: ${e.message}`));
  assert.deepEqual(failed, []);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
