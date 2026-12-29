// 1383: Spawn animals and Spawn villagers do nothing since 1.21.2: greyed out on Settings and on New server, usable for 1.21.1.
const d = require('./d.js'); const A = ['Spawn animals', 'Spawn villagers'], GONE = /Does nothing any more in this Minecraft version/;
const look = async (page) => { const o = []; for (const l of A) { const x = page.locator('#main label.prop-bool').filter({ hasText: l }); o.push({ off: await x.locator('input').isDisabled(), words: (await x.innerText()).replace(/\s*\n\s*/g, ' / ') }); } return o; };
d.main(async () => {
  const sid = await d.make('Test 1220', 0), page = await d.open(); await d.go(page, `#s/${sid}/settings`); await page.waitForTimeout(2500); await page.locator('#main details.advanced > summary').click();
  let s = await look(page); await page.locator('#main label.prop-bool').filter({ hasText: A[0] }).scrollIntoViewIfNeeded(); await d.shot(page, '1383-settings');
  d.ok('Settings (26.1.2): both greyed out, saying that they do nothing any more', s.every((x) => x.off && GONE.test(x.words)), s);
  await d.go(page, '#new'); await page.waitForTimeout(2500); const all = page.getByRole('button', { name: 'Show all options' }); if (await all.count()) { await all.click(); await page.waitForTimeout(800); }
  await page.locator('.setup-tab[data-tab=custom]').click(); await page.locator('#main .choice', { hasText: 'Vanilla' }).first().click(); await page.waitForTimeout(1500);
  const seen = {};
  for (const v of ['latest', '1.21.11', '1.21.2', '1.21.1', '26.1.2']) {
    await page.locator('#setup-version').selectOption(v); await page.waitForTimeout(700); const adv = page.locator('#main details.advanced'); if (!(await adv.evaluate((e) => e.open))) await adv.locator('summary').first().click(); await page.waitForTimeout(300);
    s = await look(page); seen[v] = s.map((x) => x.off); await page.locator('#main label.prop-bool').filter({ hasText: A[0] }).scrollIntoViewIfNeeded(); await d.shot(page, `1383-new-${v}`);
    if (v === '1.21.1') { const box = page.locator('#main label.prop-bool').filter({ hasText: A[0] }).locator('input'), was = await box.isChecked(); await box.click(); d.ok('1.21.1: both can be used', s.every((x) => !x.off && !GONE.test(x.words)) && (await box.isChecked()) !== was, s); await box.click(); }
    else d.ok(`New server with ${v}: both greyed out, saying so`, s.every((x) => x.off && GONE.test(x.words)), s);
  }
  d.result(1383, `Settings of a 26.1.2 server and New server with the newest release, 1.21.11, 1.21.2 and 26.1.2 picked: Spawn animals and Spawn villagers greyed out, "Does nothing any more in this Minecraft version." With 1.21.1 picked both are usable (switched one off and on).`, { files: 't1383.js, shots/1383-*.png' });
});
