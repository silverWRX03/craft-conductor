// 1342: own packs whose index asks for a build of the loader that doesn't exist: Fabric 0.15.99, NeoForge 21.1.999, Quilt 0.27.99 (Minecraft 1.21.1). Then without the pack.
const { run, slot, quiet, log, check, verdict, has, short } = require('./lib.js'); const used = [];
const P = require('./lib.js').ports(3);
run('1342', async (u) => {
  const ids = [];
  for (const [type, search, title, build, port] of [['Fabric', 'cc-test no fabric', 'CC-Test No Fabric Build Pack', '0.15.99', P[0]], ['NeoForge', 'cc-test no neoforge', 'CC-Test No NeoForge Build Pack', '21.1.999', P[1]], ['Quilt', 'cc-test no quilt', 'CC-Test No Quilt Build Pack', '0.27.99', P[2]]]) {
    await u.newServer(); await u.type(type); used.push(await u.pack(search, title, '1.0')); await u.fill({ name: 'Test 1342 ' + type, port });
    await u.ready(); quiet(); slot.take('1342'); const { id, ...r } = await u.make(); slot.free('1342'); ids.push(id); await u.settle(); await u.shot(`t1342-${type}-failed`); const box = await u.failBox();
    const want = `${type} ${build} isn't available any more: choose another version of the modpack, or change loader_version in craft-conductor.toml`;
    check(`${type}: setup, and what the page says`, { ok: r.ok, page: short(box, 400) }, (x) => x.ok === false && has(x.page, want), { ok: false, page: `Setup didn't finish: 404 for https://example.invalid/${build}` });
    await u.noPack(); await u.version('1.21.1').catch((e) => log(e.message.split('\n')[0])); await u.ready(); quiet(); slot.take('1342'); const c = await u.create(), e = c.id ? await u.setupEnd(id) : { ok: null, message: JSON.stringify(c) };
    await u.settle(); await u.shot(`t1342-${type}-made`); if ((await u.status(id)).state !== 'stopped') await u.stop(id); slot.free('1342'); check(`${type}: Create my server without the pack`, { ok: e.ok, message: short(e.message, 200) }, (x) => x.ok === true && has(x.message, 'your server is ready'), { ok: false, message: want });
  }
  verdict(1342, `own packs ${used.map((x) => `"${x}"`).join(', ')} through the stand-in for Modrinth; the loaders' own sites are the real ones`, '', 't1342.js, t1342-*.png'); for (const id of ids) await u.remove(id);
});
