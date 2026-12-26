// The settings that newer Minecraft has as game rules, on the owner's Settings page (see test_ui_game_settings.py):
// <base> <password> look|flip [picture]. Prints each switch: on, off or unknown, whether it's greyed out, and its words.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const [base, password, what, picture] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch({ headless: true, channel: process.platform === 'win32' ? 'msedge' : undefined });
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 1000 } })).newPage();
  const signIn = await page.request.post(`${base}/api/login`, { data: { password }, headers: { 'X-CRAFT-CONDUCTOR': '1' } });
  if (signIn.status() !== 200) throw new Error(`can't sign in: ${signIn.status()}`);
  await page.goto(`${base}/#s/alpha/settings`);
  await page.locator('summary', { hasText: 'Advanced server settings' }).click();
  if (what === 'flip') {
    await page.getByLabel('Players can hurt each other (PvP)').click();
    await page.getByRole('button', { name: 'Save settings' }).click();
    await page.locator('.toast', { hasText: /saved/ }).first().waitFor();
    await page.waitForTimeout(500);
    if (!(await page.locator('details.advanced').evaluate((d) => d.open))) await page.locator('summary', { hasText: 'Advanced server settings' }).click();
  }
  const out = await page.locator('.prop-bool').evaluateAll((els) => Object.fromEntries(els.map((el) => {
    const box = el.querySelector('input'), [name, why] = el.querySelector('span').innerText.split('\n');
    return [name, [box.indeterminate ? 'unknown' : box.checked ? 'on' : 'off', box.disabled ? 'greyed' : 'open', why || '']];
  })));
  out.toasts = (await page.locator('.toast').allInnerTexts()).join(' | ');
  if (picture) { await page.getByLabel('Spawn monsters').scrollIntoViewIfNeeded(); await page.screenshot({ path: picture }); }
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
