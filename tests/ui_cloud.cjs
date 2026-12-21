// Cloud backups (see test_ui_cloud.py). argv: the page's address, and the phase: connect, backups or paused.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const assert = require('node:assert/strict');
const path = require('node:path');
(async () => {
  const channel = process.env.CRAFT_UI_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
  const browser = await chromium.launch({ headless: true, ...(channel ? { channel } : {}) });
  const [base, phase] = process.argv.slice(2);
  const shots = process.env.CRAFT_UI_SHOTS || '';
  const shot = async (page, name, opts = {}) => { if (shots) await page.screenshot({ path: path.join(shots, `cloud-${name}.png`), ...opts }); };
  const shotOf = async (el, name) => { if (shots) await el.screenshot({ path: path.join(shots, `cloud-${name}.png`) }); };
  const H = { 'X-CRAFT-CONDUCTOR': '1' };
  const errors = [];
  const context = await browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: 'reduce', locale: 'en-US', colorScheme: 'dark' });
  await context.addInitScript(() => {
    localStorage.setItem('craft-conductor-sounds', 'off');
    localStorage.setItem('craft-conductor-phone-banner-plain', String(Date.now() + 1e9));
    localStorage.setItem('craft-conductor-style', 'modern');
  });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(e.message));
  const login = async (pw) => (await page.request.post(base + '/api/login', { data: { password: pw }, headers: H })).status();
  if (phase === 'connect') {
    assert.equal(await login('PASSWORD'), 200);
    assert.equal((await page.request.post(base + '/api/auth/change', { data: { mode: 'password', secret: 'Owner-Strong-Pass-1' }, headers: H })).status(), 200);
  }
  assert.equal(await login('Owner-Strong-Pass-1'), 200);
  const folders = async () => {
    await page.goto(base + '/#craft-conductor');
    await page.getByRole('button', { name: 'Folders', exact: true }).click();
    const card = page.locator('.cloud-card');
    await card.waitFor({ timeout: 20000 });
    return card;
  };

  if (phase === 'connect') {
    const card = await folders();
    assert.match(await card.innerText(), /Connect once, then turn on per server in Backup settings\./);
    assert.equal(await card.getByRole('button', { name: 'Google Drive' }).getAttribute('aria-pressed'), 'true');
    await card.scrollIntoViewIfNeeded();
    await shotOf(card, 'folders-not-connected');
    // S3-style storage: its form, and back.
    await card.getByRole('button', { name: 'S3-style storage' }).click();
    await card.getByRole('button', { name: 'Connect' }).click();
    await card.getByRole('combobox', { name: 'Storage type' }).waitFor();
    await card.getByRole('combobox', { name: 'Storage type' }).selectOption('Cloudflare');
    await shotOf(card, 'folders-s3');
    await card.getByRole('button', { name: 'Change service' }).click();
    // Google Drive: the link (the service's own page), then the address from "another device".
    await card.getByRole('button', { name: 'Google Drive' }).click();
    // Your own Google client (#473): checked before anything starts; left empty, rclone's own is used.
    await card.getByText('Advanced: use my own Google client ID').click();
    await card.getByRole('textbox', { name: 'Client ID' }).fill('nope');
    await card.getByLabel('Client secret').first().fill('test-client-secret');
    await card.getByRole('button', { name: 'Connect' }).click();
    await card.getByRole('alert').filter({ hasText: "isn't a Google client ID" }).waitFor({ timeout: 10000 });
    await card.getByRole('textbox', { name: 'Client ID' }).fill('');
    await card.getByRole('button', { name: 'Connect' }).click();
    const link = card.getByRole('link', { name: /Sign in to Google Drive/ });
    await link.waitFor({ timeout: 10000 });
    assert.match(await card.innerText(), /rate_limit_exceeded[\s\S]*use your own Google client ID/);
    assert.match(await link.getAttribute('href'), /^https:\/\/accounts\.google\.com\//);
    assert.equal(await link.getAttribute('target'), '_blank');
    // Pressed, the sign-in opens in a tab the page's script opens (no way back to the page), not by the link itself:
    // only such a tab may Craft Conductor's page at the end close in Chrome, after the service's pages (#561).
    await context.route('https://accounts.google.com/**', (route) => route.fulfill({ contentType: 'text/html', body: '<p>Google</p>' }));
    await page.evaluate(() => { window.__opened = []; window.open = (...a) => { window.__opened.push(a); return null; }; });
    const tabs = context.pages().length;
    await link.click();
    await page.waitForTimeout(1000);
    assert.deepEqual(await page.evaluate(() => window.__opened), [[await link.getAttribute('href'), '_blank', 'noopener,noreferrer']]);
    assert.equal(context.pages().length, tabs, 'the link opened a tab of its own too');
    await context.unroute('https://accounts.google.com/**');
    await shotOf(card, 'folders-signing-in');
    const pasted = card.getByRole('textbox', { name: 'The address the browser ended on' });
    await pasted.fill('http://127.0.0.1:53682/?state=other&code=x');
    await card.getByRole('button', { name: 'Finish' }).click();
    await card.getByRole('alert').filter({ hasText: 'another sign-in' }).waitFor();
    await pasted.fill('http://127.0.0.1:53682/?state=abcDEF123&code=test-code');
    await card.getByRole('button', { name: 'Finish' }).click();
    await card.getByText('Connected', { exact: true }).waitFor({ timeout: 10000 });
    assert.match(await card.innerText(), /Google Drive[\s\S]*0 servers[\s\S]*Craft Conductor backups[\s\S]*No server copies its backups here yet/);
    await shotOf(card, 'folders-connected-new');
  }

  if (phase === 'backups') {
    // Backup settings: turn it on for this server.
    await page.goto(base + '/#s/alpha/backups');
    const settings = page.locator('.cloud-setting');
    await settings.waitFor({ timeout: 20000 });
    await settings.getByRole('checkbox', { name: 'Also copy to Google Drive' }).check();
    await settings.getByRole('spinbutton').fill('12');
    await page.getByRole('button', { name: 'Save backup settings' }).click();
    await page.locator('#toasts .toast', { hasText: 'Saved' }).waitFor();
    // Each copy's state, and what's in the cloud.
    const table = page.locator('.backup-table').first();
    await table.getByText('Uploading 45%').waitFor({ timeout: 10000 });
    const text = await table.innerText();
    assert.match(text, /In Google Drive/);
    assert.match(text, /Waiting/);
    assert.match(text, /Not copied[\s\S]*Try again[\s\S]*Google Drive is full/);
    const inCloud = page.locator('.card', { has: page.getByRole('heading', { name: 'In Google Drive' }) });
    await inCloud.getByText('Cloud only').first().waitFor({ timeout: 10000 });
    assert.match(await inCloud.innerText(), /3 copies[\s\S]*Also on this computer[\s\S]*Cloud only/);
    assert.equal(await inCloud.getByRole('button', { name: 'Download' }).count(), 2);  // (not the one here already)
    await page.locator('#toasts .toast').first().waitFor({ state: 'detached', timeout: 15000 }).catch(() => {});
    await shotOf(page.locator('.card', { has: page.getByRole('heading', { name: 'Backups', exact: true }) }), 'backups-list');
    await shotOf(inCloud, 'backups-in-cloud');
    await shotOf(page.locator('.card', { has: page.getByRole('heading', { name: 'Backup settings' }) }), 'backups-settings');
    await inCloud.getByRole('button', { name: 'Download' }).first().click();
    await page.locator('#toasts .toast', { hasText: 'Downloading' }).first().waitFor();  // (then "Downloading a backup: …", when it's done)
    await page.waitForFunction(() => [...document.querySelectorAll('.backup-table')][0].innerText.includes('before-nether-hub'), null, { timeout: 20000 });
    // Craft Conductor settings → Folders: the space, the server copying there.
    const card = await folders();
    await card.getByText('Copying from:').waitFor();
    assert.match(await card.innerText(), /1 server[\s\S]*1\.4 GB used · 13\.6 GB free[\s\S]*Copying from: /);
    await card.scrollIntoViewIfNeeded();
    await shotOf(card, 'folders-connected');
    // A phone.
    await page.setViewportSize({ width: 390, height: 1800 });
    await page.goto(base + '/#s/alpha/backups');
    await page.locator('.backup-table').first().getByText('Uploading 45%').waitFor({ timeout: 10000 });
    await page.waitForTimeout(300);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), true);
    await shotOf(page.locator('.card', { has: page.getByRole('heading', { name: 'Backups', exact: true }) }), 'backups-phone');
  }

  if (phase === 'paused') {
    const card = await folders();
    await card.getByText('Paused', { exact: true }).waitFor();
    assert.match(await card.innerText(), /Google Drive sign-in expired[\s\S]*Sign in again to resume cloud copies/);
    await card.getByRole('button', { name: 'Sign in again' }).waitFor();
    await card.scrollIntoViewIfNeeded();
    await shotOf(card, 'folders-paused');
    // Signing in again, on a phone.
    await page.setViewportSize({ width: 390, height: 844 });
    await card.getByRole('button', { name: 'Sign in again' }).click();
    await card.getByRole('link', { name: /Sign in to Google Drive/ }).waitFor({ timeout: 10000 });
    await card.scrollIntoViewIfNeeded();
    await shotOf(card, 'folders-signing-in-phone');
    await card.getByRole('button', { name: 'Cancel' }).click();
    await card.getByText('Paused', { exact: true }).waitFor();
  }
  assert.deepEqual(errors, []);
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
