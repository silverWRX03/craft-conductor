// node folder.cjs <port> <password> <server> <button>: presses a folder button on the server's Mods or Plugins page (test 1432).
const { chromium } = require('playwright');
(async () => {
  const [port, password, sid, name] = process.argv.slice(2), base = `http://localhost:${port}`;
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
  await ctx.request.post(base + '/api/login', { data: { password }, headers: { 'X-CRAFT-CONDUCTOR': '1' } });
  const page = await ctx.newPage(); await page.goto(`${base}/#s/${sid}/mods`); await page.waitForTimeout(4000);
  const first = page.locator('#locations');  // (the question of a first start: where the files go)
  if (await first.count()) { await first.locator('button').last().click(); await first.waitFor({ state: 'detached', timeout: 30000 }); }
  const b = page.getByRole('button', { name }); console.log('buttons called that:', await b.count());
  if (!(await b.count())) console.log((await page.locator('button').allInnerTexts()).filter(Boolean).slice(0, 50));
  await b.first().click(); await page.waitForTimeout(3000); console.log('said:', (await page.locator('#toasts').innerText()).slice(0, 200)); await browser.close();
})().catch((e) => { console.error(e.message); process.exit(1); });
