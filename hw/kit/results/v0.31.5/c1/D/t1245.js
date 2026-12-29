// 1245: Craft Conductor ended by force while its Minecraft runs with a player on it: opened again it says still running, everything says to stop it first, and it's ended properly.
const d = require('./d.js'); const { Vec3 } = require(`${d.ROOT}/bots/node_modules/vec3`);
const NAME = 'Test 1262', FIRST = /still running from before|stop it first|Stop it first/;
d.main(async () => {
  const sid = await d.make(NAME, 1, { loader: 'fabric' }); await d.stop(sid); d.forBots(sid); d.setProps(sid, { 'white-list': 'false', gamemode: 'creative', 'spawn-protection': '0' });
  // an update that waits: Lithium, an older build (put on by the app itself), then left to follow the newest
  const old = await d.older(sid); d.ok('an update is waiting', old.now !== old.newest, `Lithium ${old.now} -> ${old.newest}`);
  d.take('D-1245'); await d.start(sid); const port = +d.props(sid)['server-port'], pid = d.javaPid(sid);
  await d.api.post('/api/backups/create', { label: 'before 1245' }, sid); await d.sleep(1500); await d.idle(sid);
  const b = await d.bot('builder', port); await d.sleep(2500); await d.cmd(sid, 'op builder'); d.log('joined', b.entity.position);
  // End task on craft-conductor.exe only
  d.log('panel ended:', d.killPanel()); await d.sleep(1500); d.ok('its Minecraft goes on, the player is still on it', d.alive(pid) && !b.gone);
  const p = b.entity.position.floored().offset(2, 1, 0), block = () => b.blockAt(p); b.chat(`/setblock ${p.x} ${p.y} ${p.z} minecraft:diamond_block`); b.chat(`/setblock ${p.x} ${p.y + 1} ${p.z} minecraft:gold_block`);
  await d.wait('the blocks', () => block() && block().name === 'diamond_block', 15, 300); d.log('built at', p);
  d.up(); await d.sleep(2500); const page = await d.open(); await page.waitForTimeout(2500);
  // Home
  await d.go(page, '#servers'); await page.waitForTimeout(2500); const card = await d.text(page, `.server-card:has-text("${NAME}")`); await d.shot(page, '1245-home');
  d.ok('the card says still running, and no number of players', /still running/i.test(card) && !/players/.test(card), card);
  // Dashboard
  await d.go(page, `#s/${sid}/dashboard`); await page.waitForTimeout(3000); let t = await d.text(page); await d.shot(page, '1245-dashboard', true);
  const pill = await d.pill(page), problem = await d.text(page, '#main .problem');
  d.ok('the server says still running, not stopped', /still running/i.test(pill), pill); d.ok('the Dashboard says that its Minecraft is still running from before', /Its Minecraft is still running from before/.test(problem), problem);
  b.chat(`/setblock ${p.x} ${p.y + 2} ${p.z} minecraft:emerald_block`); await d.wait('playing on', () => (b.blockAt(p.offset(0, 2, 0)) || {}).name === 'emerald_block', 10, 200); d.ok('the player can go on playing', !b.gone);
  // Start (greyed out on the page?), Restart
  const st = page.locator('#btn-start'); d.log('Start: disabled', await st.isDisabled(), '| title', await st.getAttribute('title')); d.log('Restart: disabled', await page.locator('#btn-restart').isDisabled());
  const startSays = await d.api.post('/api/server/start', {}, sid).then(async () => { await d.sleep(1500); return JSON.stringify((await d.idle(sid)).last_job); }, (e) => e.message); d.ok('a start says to stop it first', FIRST.test(startSays), startSays);
  // the console on the Dashboard
  await d.seen(page); await page.getByLabel('Server command').fill('list'); await d.press(page, 'Send'); await page.waitForTimeout(1500); let said = await d.seen(page); d.ok('a command in the console says to stop it first', said.some((x) => FIRST.test(x)), said);
  // Check my setup
  await d.press(page, /Check my setup/); await page.waitForTimeout(4000); const line = page.locator('#doctor .doctor-item', { hasText: `Port ${port}` }).first(), doc = (await line.innerText()).replace(/\s*\n\s*/g, ' / '); await d.shot(page, '1245-check');
  d.ok("Check my setup: the port is used by the server's own Minecraft, no other port offered", /own Minecraft uses port/.test(doc) && !(await line.getByRole('button').count()) && !(await page.locator('#doctor').getByRole('button', { name: /free port/ }).count()), doc); await page.locator('#doctor').getByRole('button', { name: 'Close' }).click();
  // an update
  await d.go(page, `#s/${sid}/updates`); await page.waitForTimeout(2500); t = await d.text(page); d.log('Updates:', t.slice(0, 500)); const apply = page.locator('#main').getByRole('button', { name: /^(Apply update|Update now)$/ }).first();
  await d.seen(page); const up = {}; for (const [n, x] of [['Check now', page.locator('#main').getByRole('button', { name: 'Check now' }).first()], ['Apply update', apply]]) { if (await x.count() && !(await x.isDisabled())) { await x.click(); await d.answer(page, 'Update', 1500); await page.waitForTimeout(5000); up[n] = await d.seen(page); } else up[n] = 'off'; }
  await d.shot(page, '1245-updates', true); const upApi = await d.api.post('/api/updates/apply', { target: '26.1.2' }, sid).then(async () => { await d.sleep(1500); return JSON.stringify((await d.idle(sid)).last_job); }, (e) => e.message);
  d.log('updates:', up, '| api:', upApi); d.ok('an update says to stop it first', FIRST.test(JSON.stringify(up['Apply update'])) && FIRST.test(upApi), up);
  // a backup
  await d.go(page, `#s/${sid}/backups`); await page.waitForTimeout(1500); await d.seen(page); await page.getByRole('button', { name: 'Back up now' }).click(); await page.waitForTimeout(3500); said = await d.seen(page); d.ok('a backup says to stop it first', said.some((x) => FIRST.test(x)), said); await d.shot(page, '1245-backups');
  // Settings, and World tools there
  await d.go(page, `#s/${sid}/settings`); await page.waitForTimeout(2500); t = await d.text(page); const tools = t.match(/World tools[^]{0,400}/); d.ok('World tools say to stop it first', !!tools && /Stop it and start the server again/.test(tools[0]), tools && tools[0].slice(0, 300));
  await page.locator('#main details.advanced > summary').click(); const v = page.getByLabel('View distance (chunks)'); await v.fill('7'); await d.seen(page); await page.getByRole('button', { name: 'Save settings' }).click(); await page.waitForTimeout(2500); said = await d.seen(page); await d.shot(page, '1245-settings');
  d.ok('a change in Settings says to stop it first', said.some((x) => FIRST.test(x)), said); await page.getByRole('button', { name: 'Cancel' }).first().click().catch(() => null);
  // Players
  await d.go(page, `#s/${sid}/players`); await page.waitForTimeout(3000); const leave = await d.answer(page, /Discard|Leave/, 1000); if (leave) { d.log('unsaved:', leave); await page.waitForTimeout(2500); } t = await d.text(page); await d.shot(page, '1245-players', true);
  d.ok("Players: still running from before, players may be on it but can't be seen here", /still running from before\. Players may still be on it, but they can't be seen here/.test(t)); d.ok('no number under Online now', /Online now \(—\)/.test(t) && !/Online now \(\d/.test(t));
  const offs = {}; for (const n of ['Op', 'Ban', 'Whitelist']) { const x = page.locator('#main').getByRole('button', { name: n, exact: true }); offs[n] = [await x.count(), await x.first().isDisabled()]; } d.ok('Op, Ban and Whitelist are off', Object.values(offs).every((x) => x[0] && x[1]), offs);
  // Stop and Quit, cancelled
  await page.click('#btn-stop'); const qs = await d.answer(page, 'Cancel', 3000); d.ok('Stop says that players may still be on it (cancelled)', /players may still be on it/.test(qs || ''), qs);
  await page.click('#quit'); const qq = await d.answer(page, 'Cancel', 3000); d.ok('Quit says so too (cancelled)', /players may still be on it/.test(qq || ''), qq);
  // Uninstall: only looked at
  await d.go(page, '#craft-conductor'); await d.press(page, 'About & updates'); await page.waitForTimeout(800); await page.locator('#main').getByRole('button', { name: /^Uninstall/ }).click(); await page.locator('#uninstall .notice.warn').waitFor({ timeout: 90000 }); const un = (await page.locator('#uninstall .notice.warn').first().innerText()).replace(/\s*\n\s*/g, ' / '); await d.shot(page, '1245-uninstall');
  await page.locator('#uninstall').getByRole('button', { name: 'Cancel' }).click(); d.ok("Uninstall lists it as still running from before, and says players are told except where they can't be", /still running from before/.test(un) && /except where it says they can't be told/.test(un), un);
  // the terminal
  const c1 = d.cli(['backup'], d.dir(sid)), c2 = d.cli(['restore', '-y'], d.dir(sid)); d.ok('craft-conductor backup says to stop it first', /still running/.test(c1.out) && /stop/.test(c1.out), c1); d.ok('craft-conductor restore says so too', /still running/.test(c2.out) && /stop/.test(c2.out), c2);
  d.ok('after all that, the player is still on it', !b.gone && d.alive(pid));
  // Save the world and stop it
  await d.go(page, `#s/${sid}/dashboard`); await page.waitForTimeout(2500); const w = d.winWatch('1245', 200); await w.ready(); await d.seen(page); await d.press(page, 'Save the world and stop it'); await d.wait('java ends', () => !d.alive(pid), 130, 700); await d.stateIs(sid, 'stopped', 60); await page.waitForTimeout(3000); const win = await w.stop(); said = await d.seen(page); await d.shot(page, '1245-stopped');
  const theirs = win.fresh.filter((x) => /craft-conductor|java|cmd|conhost|powershell|WindowsTerminal|OpenConsole/i.test(x)); d.ok('no window opened', !theirs.length, `${win.looked}; ${win.fresh.join(' ; ') || 'none'}`);
  d.ok('the game says that the server closed', /clos|disconnect/i.test(String(b.kickedFor || b.gone)), b.kickedFor || b.gone); d.ok('the server is stopped', /stopped/i.test(await d.pill(page)), said);
  await page.click('#btn-start'); await d.stateIs(sid, 'running', 300); const c = await d.bot('builder', port); await d.sleep(3000); const now = [0, 1, 2].map((i) => (c.blockAt(p.offset(0, i, 0)) || {}).name); d.ok('what was built is there', now.join() === 'diamond_block,gold_block,emerald_block', now); c.quit();
  await d.sleep(800); await d.stop(sid); d.free('D-1245');
  d.result(1245, `Fabric 26.1.2, a bot playing on it; craft-conductor.exe ended by force, java went on. Bot built 3 blocks (2 before Craft Conductor was opened again, 1 after). Card: "${card.slice(0, 90)}". Check my setup: "${doc.slice(0, 120)}". Start, update, backup, Settings, console and World tools all said to stop it first; Players, Stop, Quit, Uninstall (cancelled) and the terminal as described. "Save the world and stop it": java ended, the bot got "${String(b.kickedFor || b.gone).slice(0, 80)}", no window (watched every 25 ms). Started again: the 3 blocks were there.`,
    { not_seen: '', files: 't1245.js, shots/1245-*.png, windows-1245.txt' });
});
