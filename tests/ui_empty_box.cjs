// A box left empty where a saved Discord bot, its role or a CurseForge key could be lost (see test_ui_empty_box.py): <base> <password>
// Prints what's said, what was sent, and where the keyboard is.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const [base, password] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch({ headless: true, channel: process.platform === 'win32' ? 'msedge' : undefined });
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  const signIn = await page.request.post(`${base}/api/login`, { data: { password }, headers: { 'X-CRAFT-CONDUCTOR': '1' } });
  if (signIn.status() !== 200) throw new Error(`can't sign in: ${signIn.status()}`);
  const sent = [], out = {};
  page.on('request', (r) => { if (r.method() === 'POST' && /\/api\/hub\/(discord|curseforge)/.test(r.url())) sent.push([new URL(r.url()).pathname, r.postDataJSON()]); });
  const said = async () => { const toast = page.locator('.toast.bad').last(); await toast.waitFor(); const text = (await toast.innerText()).replace(/^⚠\s*/, '').trim(); await toast.evaluate((x) => x.remove()); return text; };
  const asked = async (where) => { const p = where.locator('p.error'); await p.filter({ hasText: /./ }).waitFor(); return p.innerText(); };

  // Whitelist through Discord: a Discord server is picked, and its roles can't be read. (Turn on isn't let through: it would call Discord.)
  await page.route('**/api/hub/discord/whitelist', (r) => r.fulfill({ json: { ok: true } }));
  await page.goto(`${base}/#craft-conductor`);
  await page.getByRole('button', { name: 'Connections' }).click();
  await page.getByLabel('Discord server for the role').selectOption({ label: 'Our Club' });
  out.role = { said: await said(), picked: await page.getByLabel('Role', { exact: true }).evaluate((s) => s.selectedOptions[0].textContent) };
  await page.getByRole('button', { name: 'Turn on', exact: true }).click();
  await page.waitForFunction(() => [...document.querySelectorAll('.toast')].some((x) => x.innerText.includes('Whitelist through Discord is on')));
  out.role.sent = sent.splice(0);

  // Post to Discord, while Discord can't be reached: another token, with nothing (or only spaces) typed.
  await page.route('**/api/hub/discord/guilds', (r) => r.fulfill({ status: 502, json: { error: "couldn't reach Discord" } }));
  await page.evaluate(() => openDiscord({ local: 'https://example.com/y' }));
  const dialog = page.locator('#discord');
  await dialog.getByRole('button', { name: 'Use another bot token' }).click();
  await dialog.getByRole('button', { name: 'Connect' }).click();
  out.token = { said: await asked(dialog), focus: await page.evaluate(() => document.activeElement.getAttribute('aria-label')) };
  await dialog.getByLabel('Bot token').fill('   ');
  await dialog.getByRole('button', { name: 'Connect' }).click();
  out.token.spaces = await asked(dialog);
  out.token.sent = sent.splice(0);
  await dialog.getByRole('button', { name: 'Close' }).click();

  // The CurseForge key that the mod browser asks for.
  await page.route('**/api/hub/curseforge', (r) => r.request().method() === 'GET' ? r.fulfill({ json: { set: false } }) : r.continue());
  await page.evaluate(() => { location.hash = '#s/alpha/mods'; });
  await page.getByRole('button', { name: /Download mods/ }).click();
  await page.evaluate(() => { const s = [...document.querySelectorAll('select, button')].find((x) => x.tagName === 'SELECT' ? [...x.options].some((o) => o.value === 'curseforge') : x.textContent.trim() === 'CurseForge');
    if (s.tagName === 'SELECT') { s.value = 'curseforge'; s.dispatchEvent(new Event('change', { bubbles: true })); } else s.click(); });
  await page.locator('.key-panel').getByRole('button', { name: 'Save key' }).click();
  out.key = { said: await asked(page.locator('.key-panel')), sent: sent.splice(0) };
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
