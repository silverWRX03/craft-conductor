// 1294 (#655): a copy of a mod's file whose fabric.mod.json doesn't unpack.
const { test, mods, modsDir, sdir, fs, path, py, flat } = require('./lib.js');
test(1294, async (t) => {
  await t.slot(); const sid = await t.make('Test 1294', 'fabric', '26.1.2', { mods: ['fabric-api', 'ferrite-core', 'lithium'] }); let r = await t.start(); t.check('it runs with its mods', r.state === 'running', Object.keys(mods(sid))); await t.stop();
  const cfg = fs.readdirSync(sdir(sid, 'server', 'config')), jar = Object.keys(mods(sid)).find((x) => /^ferrite/i.test(x)), copy = path.join(modsDir(sid), 'a-copy-of-it.jar'); fs.copyFileSync(path.join(modsDir(sid), jar), copy);
  const w = await py('-c', "import sys,zipfile,struct\np=sys.argv[1];z=zipfile.ZipFile(p);i=z.getinfo('fabric.mod.json');z.close()\nb=bytearray(open(p,'rb').read());o=i.header_offset;n,e=struct.unpack('<HH',b[o+26:o+30]);s=o+30+n+e;m=s+i.compress_size//2;b[m-2:m+2]=b'\\xff\\xff\\xff\\xff';open(p,'wb').write(b)\ntry: zipfile.ZipFile(p).read('fabric.mod.json'); print('unpacks')\nexcept Exception as x: print(len(zipfile.ZipFile(p).namelist()),'files listed; that one:',x)", copy);
  t.check('the copy opens as a .zip, but that one file in it does not unpack', !w.code && /files listed; that one:/.test(w.out), w.out.trim());
  r = await t.start(); await t.shot('1-start'); const all = r.message + '\n' + r.said; t.check("Craft Conductor doesn't stop with \"Error -3 while decompressing data\"", !/^\W*(?:[^\n:]*: )?Error -3 while decompressing data/m.test(all), all.slice(0, 700));
  t.check('the server starts, or the Dashboard shows what Minecraft said', r.state === 'running' || (r.state === 'stopped' && /What Minecraft said/.test(r.problem)), [r.state, r.problem]); t.fact('what the box says', r.problem || 'no box: the server runs'); if (r.state === 'running') await t.stop();
  fs.unlinkSync(copy); r = await t.start(); t.check('without the copy the server starts', r.state === 'running', r.message); await t.stop();
  const s = await t.configs(); await t.shot('2-settings'); t.check("the mod's settings are still named after it", /FerriteCore/i.test(s), [cfg, s.slice(0, 600)]);
});
