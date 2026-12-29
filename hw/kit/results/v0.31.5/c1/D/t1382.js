// 1382: a new server on the newest Minecraft made on the page with PvP and Spawn monsters off: the game has them off from the start.
const d = require('./d.js'); const L = ['Players can hurt each other (PvP)', 'Spawn monsters'], NAME = 'Test 1382';
const box = (page, l) => page.locator('#main label.prop-bool').filter({ hasText: l }).locator('input');
const settings = async (page, sid) => { await d.go(page, `#s/${sid}/settings`, true); await page.waitForTimeout(3000); await page.locator('#main details.advanced > summary').click(); await page.waitForTimeout(300); };
const rule = (sid, r) => d.cmd(sid, `gamerule ${r}`, new RegExp(`${r}\\b.*(true|false)`, 'i'));
d.main(async () => {
  const old = await d.find(NAME); if (old) { await d.stop(old); await d.api.post('/api/hub/delete', { id: old, delete_files: true }); }
  const page = await d.open(); await d.go(page, '#new'); await page.waitForTimeout(2500); const all = page.getByRole('button', { name: 'Show all options' }); if (await all.count()) { await all.click(); await page.waitForTimeout(800); }
  await page.locator('.setup-tab[data-tab=custom]').click(); await page.locator('#main .choice', { hasText: 'Vanilla' }).first().click(); await page.waitForTimeout(1500);
  await page.getByLabel('Server name', { exact: false }).fill(NAME); await d.portField(page, d.MC + 3);
  const adv = page.locator('#main details.advanced'); if (!(await adv.evaluate((e) => e.open))) await adv.locator('summary').first().click();
  for (const l of L) await box(page, l).uncheck(); await box(page, L[0]).scrollIntoViewIfNeeded(); await d.shot(page, '1382-new');
  await page.locator('#main label', { hasText: 'I accept the' }).locator('input').check(); d.quiet(); d.take('D-1382');
  await page.getByRole('button', { name: /Create my server/ }).click(); await page.waitForTimeout(2500); const q = await d.answer(page, /anyway|Yes|off/i, 2500); d.log('asked:', q);
  const sid = await d.wait('the new server', () => d.find(NAME), 60); await d.idle(sid, 900); let s = await d.status(sid); d.log(s.minecraft, s.state, s.last_job && s.last_job.message);
  if (s.state !== 'running') await d.start(sid);
  const r = [await rule(sid, 'pvp'), await rule(sid, 'spawn_monsters')]; await settings(page, sid); const on = [await box(page, L[0]).isChecked(), await box(page, L[1]).isChecked()]; await box(page, L[0]).scrollIntoViewIfNeeded(); await d.shot(page, '1382-settings');
  d.ok('Settings shows both off', !on[0] && !on[1], on); d.ok('the console says both are off', r.every((x) => /false/.test(x)), r);
  await box(page, L[0]).check(); await d.seen(page); await page.getByRole('button', { name: 'Save settings' }).click(); await page.waitForTimeout(3000); d.log(await d.seen(page), await rule(sid, 'pvp'));
  await page.click('#btn-stop'); await d.answer(page, 'Stop', 1500); await d.stateIs(sid, 'stopped'); await page.waitForTimeout(2500); await page.click('#btn-start'); await d.stateIs(sid, 'running', 300);
  const r2 = [await rule(sid, 'pvp'), await rule(sid, 'spawn_monsters')]; await settings(page, sid); d.ok('PvP turned on stays on after Stop and Start (monsters still off)', /true/.test(r2[0]) && /false/.test(r2[1]) && await box(page, L[0]).isChecked(), r2);
  await d.stop(sid); d.free('D-1382');
  d.result(1382, `New vanilla server made on the page with "Newest release" (Minecraft ${s.minecraft}), PvP and Spawn monsters unticked. Once up: Settings shows both off, console "${r.join('", "')}". PvP turned on in Settings, stop, start: "${r2[0]}".`, { files: 't1382.js, shots/1382-*.png' });
});
