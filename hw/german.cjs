// node german.cjs <port> <password>: Uninstall Craft Conductor on the German page, as a person does it (test 1241).
const { chromium } = require('playwright');
(async () => {
  const [port, password] = process.argv.slice(2), base = `http://localhost:${port}`, bad = [];
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
  await ctx.addInitScript(() => localStorage.setItem('craft-conductor-lang', 'de'));
  await ctx.request.post(base + '/api/login', { data: { password }, headers: { 'X-CRAFT-CONDUCTOR': '1' } });
  const page = await ctx.newPage();
  const german = (what, text) => {
    const left = text.split('\n').map((x) => x.trim()).filter((x) => /\b(the|deleted|folder|and|your|is|with|nothing|removed)\b/i.test(x.replace(/[A-Z]:\\\S*/g, '').replace(/Craft Conductor/g, '')));
    console.log(`${left.length ? 'BAD ' : 'OK  '} ${what} (${text.length} letters)`, left.slice(0, 12)); if (left.length) bad.push(what);
  };
  await page.goto(base + '/#craft-conductor'); await page.waitForTimeout(3000);
  const first = page.locator('#locations');  // (the question of a first start: where the files go)
  if (await first.count()) { german('the first question', await first.innerText()); await first.locator('button').last().click(); await first.waitFor({ state: 'detached', timeout: 30000 }); }
  await page.getByRole('button', { name: 'Info & Updates' }).click(); await page.waitForTimeout(2500);
  const all = await page.locator('button').allInnerTexts(); console.log('buttons:', all.filter(Boolean).slice(0, 60));
  await page.locator('button').filter({ hasText: /deinstallieren/i }).first().click();
  const dialog = page.getByRole('dialog').last(); await dialog.getByRole('checkbox').first().waitFor({ timeout: 30000 }); await page.waitForTimeout(1500);
  german('the list', await dialog.innerText()); console.log(await dialog.innerText());
  await dialog.locator('input[type=password]').fill(password);
  await dialog.locator('button').filter({ hasText: /^Deinstallieren$/ }).click();
  const seen = new Set();
  for (let i = 0; i < 240; i++) {
    const t = await page.getByRole('dialog').last().innerText().catch(() => ''); if (t) seen.add(t);
    if (/entfernt|wurde/.test(t) && i > 8 && seen.size > 1 && i > 40) break;
    await page.waitForTimeout(500);
  }
  const last = [...seen].pop(); console.log('--- the last page:\n' + last); german('steps and report', [...seen].join('\n'));
  await browser.close(); process.exit(bad.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
