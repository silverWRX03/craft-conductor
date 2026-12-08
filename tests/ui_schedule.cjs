// The Schedule page (see test_ui_schedule.py). Prints what Start sent outside the hours, as JSON, last.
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
  const context = await browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: 'reduce', locale: 'en-US' });
  await context.addInitScript(() => {
    localStorage.setItem('craft-conductor-sounds', 'off');
    localStorage.setItem('craft-conductor-phone-banner-plain', String(Date.now() + 1e9));
  });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'PASSWORD' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'password', secret: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  assert.equal((await page.request.post(base + '/api/login', { data: { password: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);

  // Start outside the hours: how long to keep it on (hours in three days' time, so never now).
  const day = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'][(new Date().getDay() + 3) % 7];
  assert.equal((await page.request.post(base + '/api/servers/alpha/settings', { data: { hours_on: true, hours: [`${day} 01:00-02:00`] }, headers: H })).status(), 200);
  // (Start Craft Conductor with Windows: offered, as on Windows, wherever the test runs)
  await page.route(/\/api\/hub\/autostart(\?|$)/, (route) => route.request().method() === 'GET'
    ? route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ supported: true, on: false }) }) : route.continue());
  let sent = null;
  await page.route(/\/api\/servers\/alpha\/server\/start(\?|$)/, (route) => {
    sent = route.request().postDataJSON();
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, job: 'start' }) });
  });
  await page.goto(base + '/#s/alpha/dashboard');
  await page.waitForFunction(() => typeof status === 'object' && status && status.hours && status.hours.active, null, { timeout: 20000 });
  await page.locator('#btn-start').click();
  const ask = page.getByRole('dialog', { name: 'Start outside scheduled hours' });
  await ask.waitFor();
  assert.match(await ask.innerText(), /For 1 hour[\s\S]*Stops at[\s\S]*For 2 hours[\s\S]*Until I stop it/);
  if (shots) await page.screenshot({ path: path.join(shots, 'schedule-start.png') });
  await ask.getByRole('button', { name: /Until I stop it/ }).click();
  for (let i = 0; i < 50 && !sent; i++) await page.waitForTimeout(100);
  assert.deepEqual(sent, { keep: 'stop' });
  await page.unroute(/\/api\/servers\/alpha\/server\/start(\?|$)/);

  // The page: Use a schedule, a preset, a day's sheet with its drums, the maintenance tasks, Save.
  assert.equal((await page.request.post(base + '/api/servers/alpha/settings', { data: { hours_on: false, hours: [] }, headers: H })).status(), 200);
  await page.goto(base + '/#s/alpha/schedule');
  await page.getByRole('heading', { name: 'Running hours' }).waitFor({ timeout: 20000 });
  await page.getByRole('link', { name: 'Schedule' }).first().waitFor();  // (in the sidebar, under Maintenance)
  assert.equal(await page.getByRole('radio', { name: 'No schedule' }).getAttribute('aria-checked'), 'true');
  await page.getByRole('radio', { name: 'Use a schedule' }).click();
  await page.getByRole('button', { name: 'Evenings & weekends' }).click();
  const rows = page.locator('.sched-row');
  assert.equal(await rows.count(), 7);
  assert.equal(await rows.nth(0).locator('.sched-bar').count(), 1);
  assert.match(await rows.nth(0).locator('.sched-bar').getAttribute('aria-label'), /Monday 6:00 PM – 11:00 PM/);
  for (const d of ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']) await page.getByRole('button', { name: d, exact: true }).click();
  await page.getByRole('combobox', { name: 'Scheduled backups' }).selectOption('0 */6 * * *');
  assert.ok(await rows.nth(0).locator('.pin-restart').count() === 1 && await rows.nth(0).locator('.pin-backup').count() === 4);
  await page.getByRole('button', { name: 'Edit Sunday' }).click();
  const sheet = page.getByRole('dialog', { name: 'Sunday' });
  await sheet.waitFor();
  const fromHour = sheet.getByRole('spinbutton', { name: /from: hour/ });
  assert.equal(await fromHour.getAttribute('aria-valuetext'), '10');
  await fromHour.focus();
  await page.keyboard.press('ArrowDown');
  await page.waitForFunction(() => document.querySelector('#day-sheet .drum').getAttribute('aria-valuetext') === '11');
  await page.waitForTimeout(400);
  await sheet.getByRole('button', { name: 'Done' }).click();
  await sheet.waitFor({ state: 'detached' });
  assert.match(await rows.nth(6).locator('.sched-bar').getAttribute('aria-label'), /Sunday 11:00 AM – 10:00 PM/);
  assert.match(await page.locator('.sched-next').innerText(), /^Next: (starts|stops) /);
  if (shots) await page.screenshot({ path: path.join(shots, 'schedule-desktop.png'), fullPage: true });
  await page.getByRole('button', { name: 'Save schedule' }).click();
  await page.locator('#toasts .toast', { hasText: 'Schedule saved' }).waitFor();

  // A phone: the days as a list, the presets as a menu.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(300);
  assert.equal(await page.locator('.sched-timeline').isVisible(), false);
  assert.equal(await page.locator('.sched-day-row').count(), 7);
  assert.match(await page.locator('.sched-day-row').first().innerText(), /Mon\s+6:00 PM – 11:00 PM/);
  // The note and the Start with Windows tick box: each readable, neither over the other (#399).
  const note = await page.locator('.sched-note > .grow').boundingBox();
  const tick = await page.locator('.sched-note > .check-row').boundingBox();
  assert.ok(note.width >= 200, `the note is ${note.width}px wide`);
  assert.ok(tick.y >= note.y + note.height - 1 || tick.x >= note.x + note.width - 1, 'the tick box covers the note');
  if (shots) await page.locator('.sched-note').screenshot({ path: path.join(shots, 'schedule-phone-note.png') });
  if (shots) await page.screenshot({ path: path.join(shots, 'schedule-phone.png'), fullPage: true });
  await page.locator('.sched-day-row').nth(6).click();
  await page.getByRole('dialog', { name: 'Sunday' }).waitFor();
  if (shots) await page.screenshot({ path: path.join(shots, 'schedule-phone-sheet.png') });
  await page.keyboard.press('Escape');
  assert.deepEqual(errors, []);
  await browser.close();
  console.log(JSON.stringify(sent));
})().catch((e) => { console.error(e); process.exit(1); });
