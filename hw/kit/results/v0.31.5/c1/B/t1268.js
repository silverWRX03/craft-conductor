// 1268 (#638): mods written by hand in craft-conductor.toml, with a comment behind [[mods]], then on one line.
const { test, sdir, fs, flat } = require('./lib.js');
test(1268, async (t) => {
  await t.slot(); const sid = await t.make('Test 1268', 'fabric', '26.1.2', { mods: ['sodium', 'lithium'].slice(1).concat('ferrite-core') }); await t.unslot();
  const file = sdir(sid, 'craft-conductor.toml'), read = () => fs.readFileSync(file, 'utf8'), names = async () => { await t.manage(); return (await t.rows()).map((x) => x.name); };
  // (Fabric API comes by itself, so the file lists it too: the comment goes behind the [[mods]] of Lithium)
  await t.kit('down'); let s = read(); const nl = s.includes('\r\n') ? '\r\n' : '\n', listed = (x) => (x.match(/^\s*\[\[\s*mods\s*\]\]/gm) || []).length, n0 = listed(s);
  s = s.replace(/^\[\[mods\]\](?=\s*\r?\n(?:(?!\[)[^\n]*\n)*?id = "(?:lithium|gvQqBUqZ)")/m, '[[mods]]  # for the farm'); if (!/for the farm/.test(s)) throw new Error('no [[mods]] of Lithium in the file:\n' + s); fs.writeFileSync(file, s); await t.panelBack();
  const mine = (x) => (x.match(/^\s*\[\[\s*mods\s*\]\][^\n]*\n(?:(?!\s*\[)[^\n]*(?:\n|$))*/gm) || []).join('');
  const once = (all, want) => want.every((x) => all.filter((y) => y === x).length === 1), all3 = ['Fabric API', 'FerriteCore', 'Lithium'];
  const first = await names(); t.check('all mods of the file are listed, each once', first.length === n0 && once(first, all3), [n0, first]);
  const sv = await t.saveList('Both mods'), rm = await t.remove('Lithium'); let now = await names(); await t.shot('1-removed');
  t.check("Remove on Lithium (the one with the comment): it's gone from the server's file, the others aren't", listed(read()) === n0 - 1 && !/gvQqBUqZ|"lithium"/.test(mine(read())) && !/for the farm/.test(read()), [rm.said, listed(read())]);
  // (main agent, 14:36: right after Remove its row stays, without Remove and the required switch; it's gone after the next update)
  const farm = ((await t.rows()).find((x) => x.name === 'Lithium') || {}).text || 'no such row', others = (await t.rows()).filter((x) => x.name !== 'Lithium').map((x) => x.text);
  t.check('Remove on Lithium: its row has no Remove and no required any more, the others have both', !/\/ (Remove|required)( \/|$)/i.test(farm) && others.length === 2 && others.every((x) => /\/ Remove( \/|$)/i.test(x) && /\/ required( \/|$)/i.test(x)), [farm, others]); t.check("the message says that it's uninstalled at the next update", /uninstalled at the next update/i.test(rm.said), rm.said);
  await t.slot(); const u = await t.update(); if (u.state === 'running') await t.stop(); await t.unslot(); now = await names(); await t.shot('1-updated'); t.check('after that update its row is gone, the others are there, each once', u.ok && !now.includes('Lithium') && once(now, ['Fabric API', 'FerriteCore']), [u.message, now]);
  const back = await t.switchList('Both mods', false); now = await names(); t.check('the saved list put back: all are there, each once', now.length === n0 && once(now, all3), [back, now]);
  t.check('each once in the file too', listed(read()) === n0, [n0, listed(read())]);
  await t.kit('down'); s = read(); const settings = await strip(s); let body = s.replace(/^\s*\[\[\s*mods\s*\]\][^\n]*\n(?:(?!\s*\[)[^\n]*(?:\n|$))*/gm, '');
  const line = 'mods = [{ id = "sodium" }, { id = "lithium", required = false }]  # mine', at = body.search(/^\[/m); body = body.slice(0, at) + line + nl + nl + body.slice(at); fs.writeFileSync(file, body); await t.panelBack();
  const dl2 = await t.download(['Krypton']); await t.manage(); const rows = await t.rows(); await t.shot('2-one-line');
  t.check('all three are listed', ['Sodium', 'Lithium', 'Krypton'].every((x) => rows.some((r) => r.name === x)), [dl2.said, rows.map((x) => x.name + ' [' + x.tags + ']')]);
  t.check('lithium is still optional', (rows.find((x) => x.name === 'Lithium') || { tags: [] }).tags.includes('optional')); t.check('only lithium is', rows.filter((x) => x.tags.includes('optional')).length === 1);
  const end = await strip(read()), leaves = (o, p = '') => (o && typeof o === 'object' && !Array.isArray(o) ? Object.entries(o).flatMap(([k, v]) => leaves(v, p + '.' + k)) : [[p.slice(1), JSON.stringify(o)]]), was = Object.fromEntries(leaves(settings)), is = Object.fromEntries(leaves(end));
  const other = [...new Set([...Object.keys(was), ...Object.keys(is)])].filter((k) => was[k] !== is[k]).map((k) => `${k}: ${was[k]} -> ${is[k]}`);  // (the page said that Krypton goes to friends' mods too: that one line may change)
  t.fact('settings that changed', other); t.check("the server's other settings are as they were (but for Krypton in friends' mods, as the page said)", Object.keys(was).length > 20 && other.every((x) => /^client\.mods: \[\] -> \["[^",]+"\]$/.test(x) && /added to your friends' mods too/.test(dl2.said)), [Object.keys(was).length, other]);
  async function strip(text) { const { py } = require('./lib.js'); const r = await py('-c', "import sys,tomllib,json\nd=tomllib.loads(sys.argv[1]);d.pop('mods',None);print(json.dumps(d,sort_keys=True,default=str))", text); if (r.code) throw new Error(r.out); return JSON.parse(r.out); }
});
