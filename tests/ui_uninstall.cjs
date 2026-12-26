// Uninstall Craft Conductor… in Craft Conductor settings → About & updates (see test_ui_uninstall.py).
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const base = process.argv[2];
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'pin', secret: '2468' }, headers: H })).status(), 200);
  await page.addInitScript(() => { localStorage.setItem('craft-conductor-sounds', 'off'); });

  await page.goto(base + '/#craft-conductor');
  await page.getByRole('button', { name: 'About & updates' }).click();
  await page.getByRole('button', { name: 'Uninstall Craft Conductor…' }).click();
  const dialog = page.getByRole('dialog', { name: 'Uninstall Craft Conductor' });
  await dialog.getByText('Settings and state').first().waitFor({ timeout: 20000 });

  // The plan, with every box off.
  const boxes = dialog.getByRole('checkbox');
  assert.ok(await boxes.count() >= 5);
  for (let i = 0; i < await boxes.count(); i++) assert.equal(await boxes.nth(i).isChecked(), false);
  assert.match(await dialog.innerText(), /Servers and worlds/);

  // Closed while a list was on its way: nothing is asked any more.
  const list = /\/api\/hub\/uninstall\?/;
  let held = [];
  const asked = async (n) => { for (let i = 0; held.length < n; i++) { assert.ok(i < 500, 'the page asked for no list'); await page.waitForTimeout(20); } };
  await page.route(list, (route) => { held.push(route); });
  await dialog.getByRole('checkbox', { name: 'Delete my servers and worlds' }).click();
  await asked(1);
  await dialog.getByRole('button', { name: 'Cancel' }).click();
  const unwanted = page.waitForResponse((r) => list.test(r.url()));
  await held[0].continue();
  await (await unwanted).finished();
  await page.waitForTimeout(200);
  assert.equal(await page.getByRole('alertdialog').count(), 0, 'asked about the servers after the window was closed');
  await page.unroute(list);
  await page.getByRole('button', { name: 'Uninstall Craft Conductor…' }).click();
  await dialog.getByText('Settings and state').first().waitFor({ timeout: 20000 });

  // A refresh of the plan changes it in place: the Uninstall button and the password field stay the same
  // nodes (a click on a replaced button was lost, #477).
  const startButton = dialog.getByRole('button', { name: 'Uninstall', exact: true });
  const passwordField = dialog.getByLabel('Type your PIN again');
  await startButton.evaluate((b) => { b.dataset.same = '1'; });
  await passwordField.evaluate((b) => { b.dataset.same = '1'; });
  await passwordField.fill('9');
  // Deleting the servers asks again, naming how many.
  const servers = dialog.getByRole('checkbox', { name: 'Delete my servers and worlds' });
  await servers.click();
  let question = page.getByRole('alertdialog').filter({ hasText: 'for good' });
  await question.waitFor();
  assert.match(await question.innerText(), /2 servers and 1 world\b/);
  await question.getByRole('button', { name: 'Keep them' }).click();
  assert.equal(await servers.isChecked(), false);
  await servers.click();
  question = page.getByRole('alertdialog').filter({ hasText: 'for good' });
  await question.getByRole('button', { name: 'Delete them' }).click();
  // (it moves to Removed, the first list, with what's deleted behind its ⓘ)
  await page.waitForFunction(() => /Servers and worlds[\s\S]*deleted: 2 servers/.test(document.querySelector('#uninstall .uninstall-plan').textContent));
  assert.equal(await servers.isChecked(), true);

  // What stays behind a link is said before anything is pressed, where the person looks for what's theirs to do (#643).
  // Until the new list is there Uninstall is off, as the old one is still on the screen; and an answer that comes late
  // doesn't take the place of a newer one.
  assert.doesNotMatch(await dialog.innerText(), /is a link or junction/);
  assert.equal(await startButton.isDisabled(), false);
  held = [];
  await page.route(list, (route) => { held.push(route); });
  const exportsBox = dialog.getByRole('checkbox', { name: 'Delete my exports' });
  await exportsBox.click();
  await asked(1);
  assert.equal(await startButton.isDisabled(), true, 'Uninstall can be pressed with the old list on the screen');
  await dialog.getByRole('checkbox', { name: 'Delete my backups' }).click();
  await asked(2);
  const linked = dialog.getByRole('heading', { name: 'For you to do' }).locator('+ ul').getByText(/^Backups: .*backups is a link or junction, so nothing was deleted through it/);
  await held[1].continue();
  await linked.waitFor();
  assert.equal(await startButton.isDisabled(), false);
  const late = page.waitForResponse((r) => list.test(r.url()) && !r.url().includes('backups'));
  await held[0].continue();
  await (await late).finished();
  await page.waitForTimeout(200);
  assert.ok(await linked.isVisible(), 'an older list took the place of the new one');
  await page.unroute(list);
  await exportsBox.click();
  await page.waitForFunction(() => !document.querySelector('#uninstall .btn.danger').disabled);

  assert.equal(await startButton.evaluate((b) => b.dataset.same), '1', 'the Uninstall button was replaced by the refresh');
  assert.equal(await passwordField.evaluate((b) => b.dataset.same + b.value), '19', 'the password field was replaced by the refresh');
  // The password again, then Uninstall: progress, then the report.
  await dialog.getByLabel('Type your PIN again').fill('1111');
  await dialog.getByRole('button', { name: 'Uninstall', exact: true }).click();
  await dialog.getByText('wrong PIN').waitFor();
  await dialog.getByLabel('Type your PIN again').fill('2468');
  await dialog.getByRole('button', { name: 'Uninstall', exact: true }).click();
  const report = page.getByRole('dialog', { name: /Craft Conductor has been removed/ });
  await report.waitFor({ timeout: 60000 });
  const text = await report.innerText();
  assert.match(text, /Removed/);
  assert.match(text, /Settings and state/);
  assert.match(text, /Stopping the servers/);
  assert.match(text, /Left for you to do/);
  // What was left for the person on purpose isn't marked as a failure (#477).
  assert.ok(await report.locator('.uninstall-steps li.left').count() > 0, 'no step was left for the person');
  assert.equal(await report.locator('.uninstall-steps li.left').first().innerText().then((s) => /^\u2717/.test(s)), false);
  assert.ok(!/\u2717/.test(await report.locator('.uninstall-steps').innerText()), 'a red cross is shown');

  // Craft Conductor closes; the report stays.
  const url = page.url();
  const deadline = Date.now() + 40000;
  let gone = false;
  while (!gone && Date.now() < deadline) {
    try { await page.request.get(base + '/api/auth', { timeout: 2000 }); await page.waitForTimeout(300); } catch (_) { gone = true; }
  }
  assert.ok(gone, 'Craft Conductor kept running');
  await page.waitForTimeout(4000);
  assert.equal(page.url(), url);
  assert.ok(await report.isVisible());
  assert.equal(await report.innerText(), text);
  assert.equal(await page.locator('#login:not(.hidden)').count(), 0);
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
