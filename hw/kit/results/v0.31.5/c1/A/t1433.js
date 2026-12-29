// 1433: what's under Custom setup stays while Quick start is looked at. No Minecraft is started.
const { run, log, check, verdict, has, same } = require('./lib.js');
run('1433', async (u) => {
  const { page } = u, tab = (n) => page.getByRole('tab', { name: n });
  const cards = () => page.evaluate(() => [...document.querySelectorAll('#main .choice')].map((b) => ({ name: b.querySelector('strong') ? b.querySelector('strong').innerText : b.innerText.split('\n')[0], picked: b.classList.contains('selected') || b.getAttribute('aria-pressed') === 'true' })));
  const quick = async () => ({ tab: (await tab('Quick start').getAttribute('aria-selected')), cards: (await cards()).map((c) => c.name + (c.picked ? ' [picked]' : '')) });
  const NONE = [(x) => x.tab === 'true' && x.cards.some((c) => has(c, 'Smooth survival')) && x.cards.some((c) => has(c, 'Vanilla Minecraft with friends')) && !x.cards.some((c) => has(c, '[picked]')), { tab: 'true', cards: ['Vanilla Minecraft with friends', 'Smooth survival [picked]'] }];
  const custom = async () => ({ type: (await cards()).filter((c) => c.picked).map((c) => c.name)[0] || 'none', name: await u.field('Server name (shown in the server list)').inputValue(), mods: await u.managed() });
  await u.newServer(); await u.type('NeoForge'); await u.version('26.1.2'); await u.fill({ name: 'My own name 1433' }); await u.mods([['ferritecore', 'FerriteCore']]); const was = await custom(); await u.shot('t1433-custom');
  check('Custom setup: what I picked', was, (x) => has(x.type, 'NeoForge') && x.name === 'My own name 1433' && x.mods.some((m) => has(m, 'FerriteCore')), { type: 'NeoForge', name: 'My own name 1433', mods: [] });
  await tab('Quick start').click(); await u.settle(800); check('Quick start pressed', await quick(), ...NONE); await u.shot('t1433-quick');
  await page.getByRole('link', { name: 'Servers', exact: true }).first().click(); await u.settle(1500); const away = page.url().split('#')[1] || ''; await page.evaluate(() => { location.hash = '#new'; }); await page.locator('.setup').waitFor(); await u.settle(1500);
  check('another page and back', { 'the other page': away, ...(await quick()) }, (x) => !!x['the other page'] && x['the other page'] !== 'new' && NONE[0](x), { 'the other page': 'servers', ...NONE[1] }); await u.shot('t1433-back');
  await tab('Custom setup').click(); await u.settle(800); const now = await custom(); check('Custom setup pressed', now, (x) => same(x, was), { ...was, type: 'Fabric' }); await u.shot('t1433-custom2');
  await tab('Quick start').click(); await u.settle(800); await page.locator('#main .choice', { hasText: 'Smooth survival' }).first().click(); for (let i = 0; i < 120 && !(await u.toasts()).some((t) => has(t, 'Starting point')); i++) await u.settle(500);
  if ((await tab('Quick start').getAttribute('aria-selected')) !== 'true') await tab('Quick start').click(); await u.settle(800); check('Quick start and the card Smooth survival', await quick(), (x) => x.cards.filter((c) => has(c, '[picked]')).length === 1 && x.cards.some((c) => has(c, 'Smooth survival [picked]')), { tab: 'true', cards: ['Vanilla Minecraft with friends', 'Smooth survival'] }); await u.shot('t1433-picked');
  verdict(1433, 'the real page; NeoForge 26.1.2 with FerriteCore from Modrinth', '', 't1433.js, t1433-*.png');
});
