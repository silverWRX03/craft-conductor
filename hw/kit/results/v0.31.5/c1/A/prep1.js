// Getting ready: three real worlds with their own seeds (made by real servers), and a modpack made with the app's Make a modpack….
// node prep1.js <name> <seed> <port> [mod ...]: a Fabric 26.1.2 server made on the setup page; its world is zipped to worlds/<name>.zip
const { run, slot, quiet, log, fs, A, sleep, py } = require('./lib.js');
const [name, seed, port, ...mods] = process.argv.slice(2);
run('prep-' + name, async (u) => {
  const { page } = u; let id = process.env.HAVE || '';
  if (id) { quiet(); slot.take('prep-' + name); } else {
  await u.newServer(); await u.type('Fabric'); await u.version('26.1.2');
  if (mods.length) await u.mods(mods);
  await u.fill({ name: 'Test A ' + name, port, seed });
  await u.whitelist(false);
  await u.shot('prep-' + name);
  quiet(); slot.take('prep-' + name);
  const c = await u.create(); log(c);
  if (c.asked) { await page.getByRole('button', { name: 'Make it with the whitelist off' }).click(); await page.getByText('Creating your server…', { exact: true }).waitFor(); }
  id = c.id || (await page.waitForURL(/#s\/.*\/setup/), /#s\/([^/]+)\//.exec(page.url())[1]);
  const r = await u.setupEnd(id); log(id, r);
  if (!r.ok) throw new Error(r.message); }
  await u.running(id);
  const seeds = fs.existsSync(A + '/worlds/seeds.json') ? JSON.parse(fs.readFileSync(A + '/worlds/seeds.json', 'utf8')) : {}; seeds[name] = await u.seed(id); fs.writeFileSync(A + '/worlds/seeds.json', JSON.stringify(seeds)); log('seed', seeds[name]);
  await u.say(id, 'forceload add 0 0', /[Mm]arked|already|loaded/); await sleep(3000); log(await u.say(id, `setblock 0 200 0 minecraft:diamond_block`, /Changed|Could not|not loaded/)); log(await u.say(id, 'execute if block 0 200 0 minecraft:diamond_block', /Test/)); await u.say(id, 'forceload remove 0 0', /[Uu]nmarked|loaded/); await u.say(id, 'save-all flush', /Saved/);
  await u.stop(id); slot.free('prep-' + name);
  if (mods.length) {
    const r2 = await page.ctx.request.get(`http://127.0.0.1:30110/api/servers/${id}/modpack/make/download?format=mrpack`, { headers: { 'X-CRAFT-CONDUCTOR': '1' } });
    fs.writeFileSync(A + '/packs/base.mrpack', await r2.body()); log('pack', r2.status(), fs.statSync(A + '/packs/base.mrpack').size);
  }
  py(['-c', `import shutil,sys; shutil.make_archive(sys.argv[1],'zip',sys.argv[2],'world')`, `${A}/worlds/${name}`, u.server(id)]);
  log('world', name, fs.statSync(`${A}/worlds/${name}.zip`).size, fs.readdirSync(u.server(id) + '/world'));
});
