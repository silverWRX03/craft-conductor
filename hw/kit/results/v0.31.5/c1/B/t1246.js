// 1246 (#610): with Auto-update off, a removed mod (with its library) and one moved to Players go at the next start; nothing else changes.
const { test, dl, mods, flat } = require('./lib.js');
test(1246, async (t) => {
  const mc = '26.1.2', old = await dl('lithium', { mc, nth: 1 }), key = 'modrinth:' + old.project;
  await t.slot(); const sid = await t.make('Test 1246', 'fabric', mc, { mods: ['fabric-api', 'lithium', 'ferrite-core', 'appleskin', 'double-doors'], friends: true, pins: { [key]: { version: old.id, minecraft: mc } } });
  await t.post('/api/mods/pin', { key, version: null }); await t.autoUpdate(false);
  const page = await t.look(); await t.shot('1-update-waiting'); t.check("Updates lists Lithium's update", /lithium/i.test(page) && /Ready/.test(page), page.slice(0, 400));
  const before = mods(sid), f = (re) => Object.keys(before).find((x) => re.test(x)), doors = f(/doubledoors|double-doors/i), coll = f(/^collective/i), apple = f(/^appleskin/i);
  t.check('Double Doors, Collective (its library), AppleSkin and the older Lithium are there', !!doors && !!coll && !!apple && !!before[old.filename], Object.keys(before));
  const at = t.stamp(), rm = await t.remove('Double Doors', true), sd = await t.side('AppleSkin', 'Players');
  const r = await t.start(), now = mods(sid); await t.stop(); await t.manage(); const rows = await t.rows(); await t.shot('2-manage');
  t.check('the server started', r.state === 'running', r.message); t.check('both mods and the library are gone from the mods folder', !now[doors] && !now[coll] && !now[apple], Object.keys(now));
  const left = rows.map((x) => x.name + ' ' + x.side).filter((x) => /double doors|collective|appleskin/i.test(x)).join(', '); t.check('they are gone from Manage Mods (AppleSkin only as Players)', left === 'AppleSkin Players' && rows.length > 1, [left, rows.map((x) => x.name + ' ' + x.side)]);
  const pack = (await t.get('/api/client')).pack; t.check("AppleSkin is in the friends' download", (pack.mods || []).some((x) => /appleskin/i.test(x.name)), (pack.mods || []).map((x) => x.name));
  for (const k of [doors, coll, apple]) delete before[k]; t.check('every other mod still has the version it had', JSON.stringify(before) === JSON.stringify(now), Object.keys(now));
  await t.go('backups'); const bp = await t.text(), b = (await t.backups()).map((x) => x.name); await t.shot('3-backups'); t.check('the backup from before the change is on the Backups page', b.some((x) => /before/i.test(x) && x > at && bp.includes(x)), ['taken off at ' + at, b]);
});
