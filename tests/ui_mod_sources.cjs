// The mod browser with one of its sites picked, as each person (see test_ui_mod_sources.py): <base> <their password> <the owner's> site:person ...
// Prints, for each: the mods found, what's said instead, the boxes for a key, and what was refused.
const { chromium } = require(process.env.CRAFT_UI_PLAYWRIGHT);
const [base, password, ownersPassword, ...parts] = process.argv.slice(2);
const text = (s) => s.replace(/\s+/g, ' ').trim();

(async () => {
  const browser = await chromium.launch({ headless: true, channel: process.platform === 'win32' ? 'msedge' : undefined });
  const out = {};
  for (const part of parts) {
    const [site, who] = part.split(':');
    const context = await browser.newContext({ viewport: { width: 1280, height: 1000 } });
    const page = await context.newPage();
    const refused = [];
    page.on('response', (r) => { if (r.status() === 403) refused.push(`${r.request().method()} ${new URL(r.url()).pathname}`); });
    const owner = who === 'owner';
    const signIn = await page.request.post(`${base}/api/login`, { data: owner ? { password: ownersPassword } : { username: who, password },
      headers: { 'X-CRAFT-CONDUCTOR': '1', ...(owner ? {} : { 'X-Forwarded-For': '203.0.113.9' }) } });
    if (signIn.status() !== 200) throw new Error(`${who} can't sign in: ${signIn.status()}`);
    await page.goto(`${base}/#browse?type=mod&target=alpha&loader=fabric&version=1.21.1`);
    await page.locator('.browse-filters input[type=search]').fill('cool');
    await page.getByLabel('Source').selectOption(site);
    const list = page.locator('.browse-results');
    await list.locator('.result, .notice').first().waitFor();
    out[part] = { results: await list.locator('.result .name').allInnerTexts().then((all) => all.map((x) => text(x).replace(/ (Both|Server|Players).*$/, ''))),
      notice: text((await list.locator('.notice').allInnerTexts()).join(' ')), boxes: await list.locator('input[type=password]').count(), refused };
    await context.close();
  }
  console.log(JSON.stringify(out));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
