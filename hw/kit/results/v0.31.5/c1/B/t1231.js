// 1231 (#594): two mods whose update is undone aren't handed to friends either.
const { test, mods, flat, sleep, run, py, HELP, log, sdir, HOME, OUT } = require('./lib.js'); const G = require('E:/craft-conductor/results/v0.31.5/c1/E/ghgame.js');
test(1231, async (t) => {
  await t.slot(); const sid = await t.make('Test 1231', 'fabric', '26.1.2', { mods: ['fabric-api', 'lithium'], friends: true }), start = mods(sid), on = (re) => Object.keys(mods(sid)).filter((x) => re.test(x));
  await py('-c', `import sys;sys.path.insert(0,r'${HELP}');import kit0315 as k;k.for_bots('B','${sid}')`);
  const counts = (p) => { const m = /(\d+) mods: (\d+) Both, (\d+) Players/.exec(flat(p)); return m ? m.slice(1).map(Number) : null; }, UNDONE = /Friends don't get these for now, because the update they came with was undone: ([^.]*)\. They get them once the server runs them/;
  const c0 = counts(await t.friends()); await t.download(['AppleSkin', 'Jade 🔍']); let p = await t.friends(); await t.shot('1-before'); const c1 = counts(p);
  t.check('before the update the Friends page counts both under Both', !!c0 && !!c1 && c1[1] === c0[1] + 2, [c0, c1]);
  await t.update({ wait: false }); const pid = await t.until("the update's own start", async () => (await t.javas())[0], 240, 400); await sleep(2500); log('ended its Java:', await t.killJava(pid));
  const s = await t.idle(600); t.check('the update fails and is undone', !s.last_job.ok && JSON.stringify(mods(sid)) === JSON.stringify(start), [s.last_job.message, Object.keys(mods(sid))]); if (s.state === 'running') await t.stop();
  const named = async (shot) => { p = await t.friends(); await t.shot(shot); return (UNDONE.exec(flat(p)) || [])[1] || ''; };
  let n = await named('2-undone'); t.check("the Friends page says friends don't get these for now, with both names", /AppleSkin/.test(n) && /Jade/.test(n), n || flat(p).slice(0, 900));
  let f = await t.friend('1'); t.check('a friend who sets up gets neither', f.code === 0 && !Object.keys(f.mods).some((x) => /appleskin|jade/i.test(x)), Object.keys(f.mods));
  let r = await t.start(); const bot = async (name) => { const { spawn } = require('node:child_process'); const b = spawn('node', ['E:/craft-conductor/bots/bots.js', '1', name, '2000', String(t.port)], { cwd: 'E:/craft-conductor/bots', env: { ...process.env, MCV: '26.1' }, windowsHide: true, stdio: 'ignore' }); try { return await t.until('the player is on', async () => (await t.status()).players.length > 0, 60, 1500).catch(() => false); } finally { b.kill(); } };
  t.check('a player joins the server (a bot, not the real game)', r.state === 'running' && !!(await bot('friendbot')), r.message); 
  if (G.GH) { const P = await t.prismFriend('3', { here: G.here }), g = await G.game({ prism: P.prism, part: 'test-1231', java: G.java(HOME, 25), name: 't1231', more: ['server=' + sdir(sid, 'server', 'logs', 'latest.log')], shots: OUT + '/shots', log }); t.check('a friend set up in Prism gets neither, and the real game (its demo) joins', /ready/i.test(P.said) && !Object.keys(P.mods).some((x) => /appleskin|jade/i.test(x)) && (g.joined || []).length > 0, [P.said, Object.keys(P.mods), g.loading, g.joined, g.said]); }
  else t.not("the friend's real Minecraft joining with that setup: a bot joined instead"); await t.stop();
  await t.kit('down'); await t.panelBack(); n = await named('3-restarted'); t.check('Craft Conductor restarted: the same', /AppleSkin/.test(n) && /Jade/.test(n), n);
  await t.remove('AppleSkin', true); await t.download(['AppleSkin']); n = await named('4-added-again'); const c2 = counts(p);
  t.check('AppleSkin removed and added again: counted under Both, and Jade is still named', !/AppleSkin/.test(n) && /Jade/.test(n) && !!c2 && c2[1] === c0[1] + 1, [n, c2]);
  const u = await t.update(); if (u.state === 'running') await t.stop(); t.check('the update finishes and both are on the server', u.ok && on(/^appleskin/i).length === 1 && on(/^jade/i).length === 1, [u.message, Object.keys(mods(sid))]);
  n = await named('5-done'); f = await t.friend('2'); t.check('friends get both', !n && f.code === 0 && ['appleskin', 'jade'].every((x) => Object.keys(f.mods).some((y) => y.toLowerCase().startsWith(x))), Object.keys(f.mods));
});
