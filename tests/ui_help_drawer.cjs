// The help drawer in a browser (see test_help_drawer_browser in test_help_drawer.py): Help or F1 opens
// the manual's section for the page on show beside it, the page stays as it was (what's typed too),
// Contents picks another section, it follows the page, › folds it, Escape closes it and gives the
// focus back; a picture opens full size; a laptop's page makes room for it too, a phone gets a full sheet.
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
  await post('/api/hub/guide', { action: 'stop' });

  // Backups, with a label typed: Help opens its section beside the page.
  await page.goto(base + '/#s/alpha/backups');
  const label = page.getByPlaceholder('label (optional)');
  await label.waitFor({ timeout: 20000 });
  await label.fill('before the castle');
  const helpBtn = page.locator('#help-btn');
  const mainWidth = async () => (await page.locator('#main').boundingBox()).width;
  const before = await mainWidth();
  await helpBtn.click();
  const drawer = page.locator('#help-drawer');
  const title = drawer.locator('#help-drawer-title');
  await drawer.waitFor();
  assert.equal(await title.innerText(), 'Backups');
  assert.equal(await helpBtn.getAttribute('aria-expanded'), 'true');
  assert.equal(await drawer.getAttribute('role'), 'complementary', 'beside the page, not a dialog');
  await drawer.locator('.help-drawer-body p').first().waitFor();
  assert.match(await drawer.locator('.help-drawer-body').innerText(), /backup/i);
  assert.ok(await drawer.locator('.help-drawer-body img').count() > 0, 'the section\'s pictures');
  await page.waitForFunction((w) => document.querySelector('#main').getBoundingClientRect().width < w - 300, before, { timeout: 5000 })
    .catch(() => assert.fail('the page makes room for it'));
  assert.equal(await page.evaluate(() => document.activeElement.id), 'help-drawer-title');
  assert.equal(await label.inputValue(), 'before the castle');
  await label.click();  // (the page stays usable beside it)
  if (shots) await page.screenshot({ path: path.join(shots, 'help-drawer-desktop.png') });

  // A picture: full size over everything; Escape closes it, not the drawer.
  await drawer.locator('.help-shot a').first().click();
  const viewer = page.locator('.picture-view');
  await viewer.waitFor();
  assert.ok((await viewer.locator('img').boundingBox()).width > 900, 'bigger than in the drawer');
  if (shots) await page.screenshot({ path: path.join(shots, 'help-picture.png') });
  await page.keyboard.press('Escape');
  await viewer.waitFor({ state: 'detached' });
  assert.equal(await drawer.isVisible(), true);

  // Contents: grouped, this page marked; another section.
  await drawer.getByRole('button', { name: 'Contents' }).click();
  const current = drawer.locator('.help-menu-item.current');
  await current.waitFor();
  assert.match(await current.innerText(), /Backups[\s\S]*This page/);
  await drawer.getByRole('group', { name: 'Server pages' }).waitFor();
  if (shots) await page.screenshot({ path: path.join(shots, 'help-drawer-contents.png') });
  await drawer.locator('.help-menu-item', { hasText: /^Mods$/ }).click();
  await page.waitForFunction(() => document.querySelector('#help-drawer-title').textContent === 'Mods');
  assert.equal(await drawer.locator('#help-drawer-menu').isHidden(), true);

  // Another page: the drawer follows it.
  await page.evaluate(() => { location.hash = '#s/alpha/players'; });
  await page.waitForFunction(() => document.querySelector('#help-drawer-title').textContent === 'Players');

  // Fold, then open again.
  await drawer.getByRole('button', { name: 'Fold help to the side' }).click();
  await drawer.waitFor({ state: 'hidden' });
  const rail = page.locator('.help-rail');
  await rail.waitFor();
  assert.match(await rail.innerText(), /Help · Players/);
  assert.equal(await helpBtn.getAttribute('aria-expanded'), 'false');
  if (shots) await page.screenshot({ path: path.join(shots, 'help-drawer-folded.png') });
  await rail.getByRole('button', { name: 'Open help again' }).click();
  await drawer.waitFor();
  assert.equal(await rail.isHidden(), true);

  // Escape closes it and the focus goes back where it was.
  await page.keyboard.press('Escape');
  await drawer.waitFor({ state: 'detached' });
  assert.equal(await helpBtn.getAttribute('aria-expanded'), 'false');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'help-btn');

  // F1: this page's section; F1 again closes it.
  await page.locator('#main').click({ position: { x: 5, y: 5 } });
  await page.keyboard.press('F1');
  await drawer.waitFor();
  assert.equal(await title.innerText(), 'Players');
  await page.keyboard.press('F1');
  await drawer.waitFor({ state: 'detached' });

  // Open the full manual: the whole manual at the same section.
  await helpBtn.click();
  await drawer.locator('.help-drawer-body p').first().waitFor();
  await drawer.getByRole('link', { name: 'Open the full manual' }).click();
  const overlay = page.locator('.help-overlay');
  await overlay.waitFor();
  await page.waitForFunction(() => {
    const head = [...document.querySelectorAll('.help-overlay h2')].find((el) => el.textContent.trim() === 'Players');
    if (!head) return false;
    const box = head.getBoundingClientRect();
    return box.top > -8 && box.top < innerHeight / 2;
  }, null, { timeout: 10000 }).catch(async (e) => {
    console.error(await page.evaluate(() => [...document.querySelectorAll('.help-overlay h2')].map((el) => `${el.textContent}@${Math.round(el.getBoundingClientRect().top)}`).join(', ')));
    throw e;
  });
  await page.keyboard.press('Escape');
  await overlay.waitFor({ state: 'detached' });
  await page.keyboard.press('Escape');
  await drawer.waitFor({ state: 'detached' });

  // A laptop: the page (top bar included) makes room for it too.
  await page.setViewportSize({ width: 1100, height: 800 });
  await page.goto(base + '/#s/alpha/backups');
  await label.waitFor({ timeout: 20000 });
  const laptop = await mainWidth();
  await helpBtn.click();
  await drawer.locator('.help-drawer-body p').first().waitFor();
  // (the page makes room within a moment of opening: wait for it, then say where things ended up if it didn't)
  const edges = () => [document.querySelector('#main').getBoundingClientRect().right, document.querySelector('#help-drawer').getBoundingClientRect().left];
  await page.waitForFunction(() => { const [right, left] = [document.querySelector('#main').getBoundingClientRect().right,
    document.querySelector('#help-drawer').getBoundingClientRect().left]; return right <= left + 1; }, null, { timeout: 5000 })
    .catch(async () => { const [right, left] = await page.evaluate(edges);
      assert.fail(`beside the page, not over it: the page ends at x=${Math.round(right)}, the help starts at x=${Math.round(left)}`); });
  assert.ok(await mainWidth() < laptop, 'the page got narrower');
  const drawerLeft = (await drawer.boundingBox()).x;
  for (const id of ['#btn-stop', '#bell', '#help-btn']) assert.ok((await page.locator(id).boundingBox()).x + 10 < drawerLeft, `${id} isn't under it`);
  if (shots) await page.screenshot({ path: path.join(shots, 'help-drawer-laptop.png') });
  await page.keyboard.press('Escape');
  await drawer.waitFor({ state: 'detached' });

  // A phone: a full sheet (a dialog), with Close.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(base + '/#s/alpha/backups');
  await label.waitFor({ timeout: 20000 });
  await helpBtn.click();
  await drawer.locator('.help-drawer-body p').first().waitFor();
  assert.equal(await drawer.getAttribute('role'), 'dialog');
  assert.equal(await drawer.getAttribute('aria-modal'), 'true');
  const box = await drawer.boundingBox();
  assert.ok(box.x <= 1 && box.width >= 389, 'the whole screen');
  assert.equal(await page.evaluate(() => document.querySelector('.content').inert), true, 'the page is out of reach under it');
  if (shots) await page.screenshot({ path: path.join(shots, 'help-drawer-phone.png') });
  await drawer.getByRole('button', { name: 'Close help' }).click();
  await drawer.waitFor({ state: 'detached' });
  assert.equal(await page.evaluate(() => document.querySelector('.content').inert), false);
  assert.equal(await page.evaluate(() => document.activeElement.id), 'help-btn');
  if (shots) await page.screenshot({ path: path.join(shots, 'help-drawer-phone-closed.png') });

  assert.deepEqual(errors, []);
  await browser.close();
  console.log('OK');
})().catch((e) => { console.error(e); process.exit(1); });
