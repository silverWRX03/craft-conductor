// 1309 (#672): a mod's file cut in half: named as damaged, stays until Remove; an own file; the first half again on NeoForge.
const { test, dl, damage, mods, modsDir, sha1, fs, path } = require('./lib.js');
test(1309, async (t) => {
  const mc = '26.1.2'; await t.slot();
  for (const loader of ['fabric', 'neoforge']) {
    const sid = await t.make('Test 1309 ' + loader, loader, mc, { mods: ['lithium', 'ferrite-core'] }); await t.autoUpdate(false);
    let r = await t.start(); t.check(`${loader}: it has run once with its mods`, r.state === 'running', [r.message, Object.keys(mods(sid))]); await t.stop();
    const jar = Object.keys(mods(sid)).find((x) => /^ferrite/i.test(x)), file = path.join(modsDir(sid), jar), cut = damage(file, 'half');
    r = await t.start(); await t.shot(loader + '-1-damaged'); let b = await t.problemButtons();
    t.check(`${loader}: the start fails and the box says FerriteCore stopped the server`, r.state === 'stopped' && /FerriteCore stopped the server/.test(r.problem), r.problem);
    t.check(`${loader}: and that its file is damaged`, /damaged/.test(r.problem.split('What Minecraft said')[0]), r.problem.split('What Minecraft said')[0]); t.check(`${loader}: with the button Remove FerriteCore`, b.includes('Remove FerriteCore'), b);
    t.check(`${loader}: the file is still there`, mods(sid)[jar] === cut, Object.keys(mods(sid)));
    r = await t.start(); t.check(`${loader}: also after Start once more`, r.state === 'stopped' && mods(sid)[jar] === cut, Object.keys(mods(sid)));
    b = await t.problemButtons(); if (!b.includes('Remove FerriteCore')) { t.check(`${loader}: the button Remove FerriteCore is there to press`, b.includes('Remove FerriteCore'), b); continue; }  // (nothing to press: what comes after it can't be seen)
    const p = await t.ask(/^Remove FerriteCore/, 'Remove'); r = await t.start(); await t.shot(loader + '-2-runs');
    t.check(`${loader}: after Remove and Start the server runs`, r.state === 'running', [p.said, r.message]); const left = Object.keys(mods(sid)); t.check(`${loader}: FerriteCore's file isn't loaded any more`, left.length > 0 && left.every((x) => !/^ferritecore[\w.() -]*\.jar$/.test(x)), left);
    t.fact(`${loader}: files of FerriteCore left`, Object.keys(mods(sid)).filter((x) => /ferrite/i.test(x))); await t.manage(); const rows = (await t.rows()).map((x) => x.name + ' [' + x.tags + ']'); t.check(`${loader}: it's gone from the Mods page`, !rows.some((x) => /^FerriteCore/i.test(x)), rows); await t.stop();
    if (loader === 'neoforge') continue;
    const own = path.join(modsDir(sid), 'my-own-mod.jar'); fs.copyFileSync((await dl('appleskin', { mc })).path, own); const h = damage(own, 'half'); r = await t.start(); await t.shot('own-1'); b = await t.problemButtons();
    t.check('a file of my own, cut in half: the button says Switch ... off', r.state === 'stopped' && b.some((x) => /^Switch .+ off$/i.test(x)) && !b.some((x) => /^Remove/i.test(x)), [r.problem, b]);
    const q = await t.ask(/^Switch /, 'Switch off'); r = await t.start(); t.check('after pressing it the server starts, and the file is kept, off', r.state === 'running' && mods(sid)['my-own-mod.jar.disabled'] === h, [q.said, r.message, Object.keys(mods(sid))]); await t.stop();
  }
});
