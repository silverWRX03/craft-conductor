// Drives a server's pages as each invited person (see test_ui_rights.py): <base> <their password> <the owner's> page:person ...
// Prints, for each: what was refused (403), whether a card stayed on "Loading…", and what's offered there.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const [base, password, ownersPassword, ...parts] = process.argv.slice(2);
const SHOTS = process.env.CRAFT_UI_RIGHTS_SHOTS;
const text = (s) => s.replace(/\s+/g, ' ').trim();

(async () => {
  const browser = await chromium.launch({ headless: true, channel: process.platform === 'win32' ? 'msedge' : undefined });
  const out = {};
  for (const part of parts) {
    const [view, who] = part.split(':');
    const context = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
    const page = await context.newPage();
    const refused = [];
    page.on('response', (r) => { if (r.status() === 403) refused.push(`${r.request().method()} ${new URL(r.url()).pathname}`); });
    const owner = who === 'owner';
    const signIn = await page.request.post(`${base}/api/login`, { data: owner ? { password: ownersPassword } : { username: who, password },
      headers: { 'X-CRAFT-CONDUCTOR': '1', ...(owner ? {} : { 'X-Forwarded-For': '203.0.113.9' }) } });
    if (signIn.status() !== 200) throw new Error(`${who} can't sign in: ${signIn.status()}`);
    await page.goto(`${base}/#s/alpha/${view}`);
    await page.locator('#main h1').waitFor();
    await page.waitForLoadState('networkidle', { timeout: 4000 }).catch(() => {});
    await page.waitForTimeout(600);
    const main = page.locator('#main');
    const enabled = (sel) => main.locator(`${sel} >> visible=true`).evaluateAll((bs) => bs.filter((b) => !b.disabled && !b.closest('.info-wrap')).map((b) => b.textContent.replace(/\s+/g, ' ').trim()));
    const press = async (name, wait = 900) => { await page.getByRole('button', { name, exact: true }).first().click(); await page.waitForTimeout(wait); };
    const toasts = async () => (await page.locator('.toast').allInnerTexts()).join(' | ');
    const o = out[part] = {};
    o.menu = (await page.locator('#nav').innerText()).split('\n').map(text).filter(Boolean);
    o.loading = await main.getByText('Loading…').filter({ visible: true }).count();
    o.cards = (await main.locator('.card > h3 >> visible=true').evaluateAll((hs) => hs.map((x) => [...x.childNodes].filter((n) => n.nodeType === 3 || !n.matches('.info-wrap, .muted')).map((n) => n.textContent).join('').trim())));
    o.buttons = await enabled('button');
    const greys = await main.locator('.not-yours').evaluateAll((els) => els.map((el) => {
      const control = el.matches(':disabled') ? el : el.querySelector(':disabled');
      const words = el.cloneNode(true);
      for (const x of words.querySelectorAll('.info-wrap, option, a, .muted')) x.remove();
      return [words.textContent.replace(/\s+/g, ' ').trim(), control ? control.title : 'NOT DISABLED'];
    }));
    o.greyed = greys.map((g) => g[0]);
    o.why = [...new Set(greys.map((g) => g[1]))];
    if (SHOTS && !owner) await page.screenshot({ path: `${SHOTS}/${view}-${who}.png`, fullPage: true });

    if (view === 'dashboard') {
      const row = page.locator('.prow').first();
      await row.waitFor();
      const opens = row.locator('button.prow-open');
      if (await opens.count()) await opens.click();
      o.player = await row.locator('.btn:visible').allInnerTexts();
      o.problem = await page.locator('.problem button:visible').allInnerTexts();
      o.lag = await main.getByRole('button', { name: /Why am I lagging/ }).count();
      if (SHOTS && !owner) await page.screenshot({ path: `${SHOTS}/${view}-${who}.png`, fullPage: true });
      if (who === 'makesops') { await press('Make op', 300); await press('Make operator', 100); await page.locator('.toast').first().waitFor(); o.made_op = await toasts(); }
    } else if (view === 'settings' && who === 'manager') {
      await page.locator('summary', { hasText: 'Advanced server settings' }).click();
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/${view}-${who}.png`, fullPage: true });
      await page.getByLabel('Players can hurt each other (PvP)').click();
      await press('Save settings');
      o.saved = /Settings saved/.test(await toasts());
    } else if (view === 'schedule') {
      o.save = await page.getByRole('button', { name: 'Save schedule' }).isDisabled() ? 'greyed' : 'open';
      o.open = await main.locator(':is(button:not(.info-tip), input, select) >> visible=true').evaluateAll((els) => els.filter((x) => !x.matches(':disabled') && !x.closest('[inert]')).map((x) => x.textContent || x.outerHTML));
      if (o.save === 'open') {
        await page.getByLabel('Scheduled backups').selectOption({ label: 'Every 6 hours' });
        await page.getByRole('radio', { name: 'Use a schedule' }).click();
        await press('Save schedule');
        o.saved = /Schedule saved/.test(await toasts());
      }
    } else if (view === 'backups') {
      o.restore = await page.getByRole('button', { name: 'Restore…' }).evaluateAll((bs) => bs.map((b) => b.disabled ? b.title : 'open'));
      if (who === 'keeper') {
        await page.getByLabel('Backups to keep').fill('7');
        await press('Save backup settings');
        o.saved = /Saved/.test(await toasts());
      }
    } else if (view === 'mods' && who === 'looker') {
      await press('Manage Mods', 600);
      o.drawer = (await page.locator('.mod-manager-drawer, .mod-manager-backdrop').locator('button:visible').allInnerTexts()).map(text).concat('open');
      await page.keyboard.press('Escape');
      await page.locator('.mod-manager-backdrop').waitFor({ state: 'detached' });
      await main.getByRole('button', { name: /Test these mods/ }).click();
      await page.locator('#tester .notice').first().waitFor();
      o.test = (await page.locator('#tester button:visible').allInnerTexts()).map(text);
    } else if (view === 'mods') {
      await main.locator('button', { hasText: '⚙' }).first().click();
      const editor = page.locator('#config-editor textarea');
      await editor.waitFor();
      o.editor = { read_only: await editor.evaluate((x) => x.readOnly), buttons: await page.locator('#config-editor .btn:visible').allInnerTexts() };
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/config-editor-${who}.png` });
      if (who === 'writer') { await editor.fill('b = 2\n'); await press('Save'); }
    }
    o.refused = refused;
    await context.close();
  }
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
