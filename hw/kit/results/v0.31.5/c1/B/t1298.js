// 1298 (#672): a damaged mod file, a damaged world .zip and a damaged server export: said in words, never "Error -3 while decompressing data".
const { test, damage, mods, modsDir, sdir, sha1, fs, path, py, FILES, HOME, folder, sleep, flat } = require('./lib.js');
test(1298, async (t) => {
  const BAD = /Error -3|decompressing data/, mc = '26.1.2'; await t.slot(); const sid = await t.make('Test 1298', 'fabric', mc, { mods: ['fabric-api', 'lithium', 'ferrite-core'] });
  let r = await t.start(); t.check('the server ran with its mods', r.state === 'running', r.message); await t.stop();
  const jar = Object.keys(mods(sid)).find((x) => /^ferrite/i.test(x)), file = path.join(modsDir(sid), jar), good = path.join(FILES, 'keep', jar); fs.mkdirSync(path.dirname(good), { recursive: true }); fs.copyFileSync(file, good);
  damage(file, 'bytes'); const d = await t.doctor(); await t.shot('1-check'); t.check('Check my setup shows its list', d.split(' / ').length >= 5, d); t.check("without the decompressing error", !BAD.test(d), d); await t.page.keyboard.press('Escape');
  const add = await t.download(['AppleSkin']), u = await t.update(), all = u.message + '\n' + u.said + '\n' + (await t.problem()); await t.shot('2-third'); const inn = Object.keys(mods(sid)).some((x) => /^appleskin/i.test(x));
  t.check("adding a third mod: it's in, or the message has Minecraft's words and everything is back", (u.ok && inn) || (!u.ok && !inn && /rolled back|put back|undone/.test(all) && /ferrite|zip|did not finish starting/.test(all)), [inn, u.message]); t.check("the bare error doesn't come up by itself", !/^\W*(?:[^\n:]*: )?Error -3 while decompressing data[^\n]*$/m.test(all), all.slice(0, 700)); if ((await t.status()).state === 'running') await t.stop();
  fs.copyFileSync(good, file);
  // ---- the world
  const made = path.join(FILES, 'damaged'); fs.mkdirSync(made, { recursive: true }); const wz = path.join(made, 'my-world.zip'), world = sdir(sid, 'server', 'world');
  let z = await py('-c', "import sys,os,zipfile\nz=zipfile.ZipFile(sys.argv[1],'w',zipfile.ZIP_DEFLATED)\nfor d,_,fs in os.walk(sys.argv[2]):\n  for f in fs:\n    if f!='session.lock': p=os.path.join(d,f); z.write(p,os.path.join('My world',os.path.relpath(p,sys.argv[2])))\nz.close()", wz, world); if (z.code) throw new Error(z.out);
  damage(wz, 'bytes'); const lvl = sha1(path.join(world, 'level.dat')), maps = () => { const o = {}; for (const d of ['region', 'dimensions/minecraft/overworld/region']) for (const [k, v] of Object.entries(folder(path.join(world, d)))) o[d + '/' + k] = v; return o; }, had = maps(); if (!Object.keys(had).length) throw new Error('no region files in the world'); await t.go('settings'); let from = t.since(); const wi = t.page.locator('input[type=file][accept=".zip"]').first();
  await t.world(wz); await sleep(4000); await t.idle(300); await t.shot('3-world'); let said = t.said(from) + '\n' + (await t.dialog().innerText().catch(() => '')) + '\n' + flat((await t.status()).last_job?.message || '');
  t.check("the damaged world: it says that the file isn't a .zip, or it's damaged", /(isn't|not) a \.?zip.*damaged/.test(said), said); t.check('the world I had is still there', sha1(path.join(world, 'level.dat')) === lvl && JSON.stringify(maps()) === JSON.stringify(had), [Object.keys(had).length, Object.keys(maps()).length]);
  // ---- the server export
  await t.page.keyboard.press('Escape'); const ex = await t.exported(), xz = path.join(made, 'my-export.zip'); fs.copyFileSync(ex, xz); damage(xz, 'bytes');
  const dirs = () => fs.readdirSync(HOME + '/servers').sort().join(), before = dirs(), n = (await t.get('/api/hub', null)).servers.length; from = t.since(); await t.importServer(xz); await sleep(5000); await t.shot('4-import');
  said = t.said(from) + '\n' + (await t.text()); t.check("the damaged export: it says the same", /(isn't|not) a \.?zip.*damaged/.test(said), said.slice(0, 900)); t.check('no new server and no new folder', dirs() === before && (await t.get('/api/hub', null)).servers.length === n, [before, dirs()]);
});
