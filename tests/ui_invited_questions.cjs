// What Delete and "Test a beta version" ask the owner, and then someone invited (see test_ui_rights.py): <base> <their password> <the owner's>
// The owner's two are cancelled; Robin takes the server off the list at the end.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const [base, password, ownersPassword] = process.argv.slice(2);

(async () => {
  const browser = await chromium.launch({ headless: true, channel: process.platform === 'win32' ? 'msedge' : undefined });
  const out = {};
  for (const who of ['owner', 'Robin']) {
    const context = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
    const page = await context.newPage();
    const owner = who === 'owner';
    const signIn = await page.request.post(`${base}/api/login`, { data: owner ? { password: ownersPassword } : { username: who, password },
      headers: { 'X-CRAFT-CONDUCTOR': '1', ...(owner ? {} : { 'X-Forwarded-For': '203.0.113.9' }) } });
    if (signIn.status() !== 200) throw new Error(`${who} can't sign in: ${signIn.status()}`);
    await page.goto(`${base}/#s/alpha/updates`);
    const make = page.getByRole('button', { name: 'Make a test copy' });
    await make.waitFor();
    const o = out[who] = { about: await page.locator('.card', { has: make }).last().locator('.info-bubble').first().textContent() };
    await make.click();
    const question = page.getByRole('alertdialog');
    o.beta = await question.innerText();
    await question.getByRole('button', { name: 'Cancel' }).click();
    await page.goto(`${base}/#servers`);
    await page.locator('.server-list [data-sid="alpha"]', { hasText: 'Delete' }).click();
    const keep = page.locator('#delete-server .choice').first();
    o.keep = await keep.locator('.muted').innerText();
    if (!owner) {
      await page.getByRole('button', { name: 'Remove from the list' }).click();
      const toast = page.locator('.toast', { hasText: 'removed from the list' });
      await toast.waitFor();
      o.said = (await toast.innerText()).trim();
    }
    await context.close();
  }
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
