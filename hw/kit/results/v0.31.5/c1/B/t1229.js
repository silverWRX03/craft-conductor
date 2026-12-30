// 1229 (#591): one copy of each mod for friends when one comes from CurseForge. Needs the real build (its CurseForge key).
const { test, mods, flat, sleep, log, sdir, HOME, OUT, py, HELP } = require('./lib.js'); const G = require('E:/craft-conductor/results/v0.31.5/c1/E/ghgame.js');
test(1229, async (t) => {
  await t.needsCurseForge();
  await t.slot(); const sid = await t.make('Test 1229', 'fabric', '26.1.2', { mods: ['fabric-api'], friends: true }), like = (o, re) => Object.entries(o).filter(([f]) => re.test(f));
  const CF = process.env.CF_CLOTH || 'Cloth Config API'; await t.download([CF], { source: 'curseforge' }); await t.download(['Roughly Enough Items (REI)']); const u = await t.update(); if (u.state === 'running') await t.stop();
  const s = like(mods(sid), /cloth-?config/i); t.check("the server's mods folder has the library once", u.ok && s.length === 1, [u.message, Object.keys(mods(sid))]); await t.shot('1-server');
  let f = await t.friend('1'), c = like(f.mods, /cloth-?config/i); t.check("a friend's new setup has it once too, the same file as the server's", f.code === 0 && c.length === 1 && s.length === 1 && c[0][1] === s[0][1], [s, c]);
  await t.download(['Iris Shaders'], { source: 'curseforge' }); await t.side(/^Iris/, 'Players').catch((e) => log('already Players?', e.message.split('\n')[0])); await t.shot('2-iris');
  // (some days the newest Iris and the newest Sodium don't work together: Manage Mods says so then and offers a version that does. Pressed, as a person would)
  await t.manage(); await sleep(6000); const use = t.page.locator('.mod-manager-row').getByRole('button', { name: /^Use .*(sodium|iris)/i }).first(); if (await use.count()) { const from = t.since(), what = flat(await use.innerText()); await use.click(); await sleep(6000); t.fact('Manage Mods offered a version, pressed', [what, t.said(from)]); }
  f = await t.friend('2'); const i = like(f.mods, /^iris/i), so = like(f.mods, /^sodium/i); t.check('one Iris and one Sodium', f.code === 0 && i.length === 1 && so.length === 1, Object.keys(f.mods));
  if (G.GH) {
    // a new Prism instance, set up on the friend's page with a shader picked there; the real game joins
    await py('-c', `import sys;sys.path.insert(0,r'${HELP}');import kit0315 as k;k.for_bots('B','${sid}')`); const P = await t.prismFriend('3', { shader: process.env.SHADER || 'MakeUp - Ultra Fast', here: G.here });
    const one = (re) => Object.keys(P.mods).filter((x) => re.test(x)); t.check('a new Prism instance with a shader from the friend\'s page: ready', /ready/i.test(P.said) && P.shaders.length === 1, [P.said, P.shaders]);
    t.check('it has the library, Iris and Sodium once each, the same files as before', [/cloth-?config/i, /^iris/i, /^sodium/i].every((re) => one(re).length === 1 && P.mods[one(re)[0]] === like(f.mods, re)[0][1]), Object.keys(P.mods));
    const r = await t.start(); const g = await G.game({ prism: P.prism, part: 'test-1229', java: G.java(HOME, 25), name: 't1229', more: ['server=' + sdir(sid, 'server', 'logs', 'latest.log'), 'wait=300'], shots: OUT + '/shots', log }); await t.stop();
    t.check('the real game (its demo) from the real Prism starts and joins', r.state === 'running' && (g.joined || []).length > 0, [g.loading, g.joined, g.said]); t.check('the shader works: the game\'s log', (g.shader || []).some((x) => /Using shaderpack/.test(x)) && !(g.shader || []).some((x) => /Failed/.test(x)), g.shader);
  } else t.not('a new Prism instance, Minecraft starting and joining, and the shader ticked on the friend\'s page: they need Prism and the game (main agent or tester E)');
});
