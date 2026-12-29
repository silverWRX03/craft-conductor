// 1259 (#627): a mod from Players to Both stays in friends' download the whole time, also when the update is undone.
const { test, dl, mods, flat } = require('./lib.js');
test(1259, async (t) => {
  const mc = '26.1.2'; await t.slot(); const sid = await t.make('Test 1259', 'fabric', mc, { mods: ['fabric-api', 'lithium'], friends: true }), out = [];
  const inPack = async (re) => { const p = (await t.get('/api/client')).pack || {}; return (p.mods || []).filter((x) => re.test(x.name)); }, on = (re) => Object.keys(mods(sid)).filter((x) => re.test(x));
  const round = async (name, re, slug, bad) => {
    await t.download([name]); const s0 = await t.side(name, 'Players'); if ((await t.update()).state === 'running') await t.stop();
    let p = await inPack(re); t.check(`${name}: only friends have it`, p.length === 1 && !on(re).length, [s0.said, p.map((x) => x.version), on(re)]); const had = p[0] && p[0].version;
    if (bad) { const v = await t.version(name, (all) => all.find((x) => x.includes(bad)) || ''); t.check(`${name}: held at a wrong version with Change version`, v.picked.includes(bad), v.said); }
    const atHold = bad ? (await inPack(re)).map((x) => x.version) : []; const s = await t.side(name, 'Both'); await t.shot(`${slug}-both`); await t.manage(); const row = (await t.rows()).find((x) => x.name === name); t.check(`${name}: its tag says Both`, s.now === 'Both', [s.now, s.said]); t.check(`${name}: also after the page was loaded again`, row.side === 'Both', row.text);
    const page = await t.friends(); await t.shot(`${slug}-friends`); p = await inPack(re); t.check(`${name}: friends still get it, before the update`, p.length === 1, [flat(page).slice(0, 700), p.map((x) => x.version)]);
    const u = await t.update(); if (u.state === 'running') await t.stop(); p = await inPack(re);
    if (!bad) { t.check(`${name}: after the update it's on the server`, u.ok && on(re).length === 1, [u.message, on(re)]); t.check(`${name}: friends have it once`, p.length === 1, p.map((x) => x.version)); }
    else { t.check(`${name}: the update is undone`, u.applied && !u.ok && !on(re).length, u.message); t.check(`${name}: it's once in friends' download after the undo`, p.length === 1, p.map((x) => x.name));  // (main agent, 14:19: the mod is meant, not its version)
      t.fact(`${name}: friends' version when only they had it, right after it was held, and after the undo`, [had, atHold, p.map((x) => x.version)]); await t.shot(`${slug}-undone`); }
    const f = await t.friend(slug); t.check(`${name}: a friend who sets up gets it once`, f.code === 0 && Object.keys(f.mods).filter((x) => re.test(x)).length === 1, Object.keys(f.mods)); out.push(`${name}: ${flat(u.message)}`);
  };
  await round('AppleSkin', /appleskin/i, 'appleskin', null);
  const old = (await dl('jade', { mc: '1.21.1', release: true })).number; await round('Jade 🔍', /^jade/i, 'jade', old);
});
