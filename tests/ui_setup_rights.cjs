// A server's setup that the owner began, on its setup page (see test_ui_rights.py): <base> <server> <their password> <the owner's>
// Prints what the owner and Robin are offered to pick from, and what the server said to Robin's Create my server.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const [base, server, password, ownersPassword] = process.argv.slice(2);
const SHOTS = process.env.CRAFT_UI_RIGHTS_SHOTS;

(async () => {
  const browser = await chromium.launch({ headless: true, channel: process.platform === 'win32' ? 'msedge' : undefined });
  const out = {};
  for (const who of ['owner', 'Robin']) {
    const context = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
    const page = await context.newPage();
    const refused = [];
    page.on('response', (r) => { if (r.status() === 403) refused.push(new URL(r.url()).pathname); });
    const owner = who === 'owner';
    const signIn = await page.request.post(`${base}/api/login`, { data: owner ? { password: ownersPassword } : { username: who, password },
      headers: { 'X-CRAFT-CONDUCTOR': '1', ...(owner ? {} : { 'X-Forwarded-For': '203.0.113.9' }) } });
    if (signIn.status() !== 200) throw new Error(`${who} can't sign in: ${signIn.status()}`);
    await page.goto(`${base}/#s/${server}/setup`);
    await page.getByRole('button', { name: /Import a world/ }).waitFor();
    const state = async (name) => page.getByRole('button', { name }).evaluateAll((bs) => bs.map((b) => b.disabled ? b.title : 'open'));
    await page.waitForTimeout(2500);   // (what the page asks for by itself: the mods' check waits a moment)
    const o = out[who] = { world: await state(/Import a world/), files: await state(/Local files/), other: await state(/^Choose another/), fresh: await state(/^New world/),
      looks: [...await state(/Download mods/), ...await state(/Modpacks/), ...await state(/map preview/)], others: [...await state(/Test these mods/), ...await state(/Remote access/)],
      port: await page.getByText(/Port \d+ is free|is using port \d+|Already used by|itself uses this port/).count(), wrong: await page.getByText(/Couldn't (check|read)/).count(),
      folder: await page.getByRole('button', { name: 'Open the folder' }).count(),   // (it opens on the owner's computer)
      chosen: await page.locator('.notice strong', { hasText: 'Castle' }).count() };
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/setup-${who}.png`, fullPage: true });
    if (!owner) {
      await page.getByLabel(/I accept the/).check();
      const answer = page.waitForResponse((r) => r.request().method() === 'POST' && /\/setup(\?|$)/.test(r.url()));
      await page.getByRole('button', { name: 'Create my server' }).click();
      o.status = (await answer).status();
    }
    o.refused = [...new Set(refused)];
    await context.close();
  }
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
