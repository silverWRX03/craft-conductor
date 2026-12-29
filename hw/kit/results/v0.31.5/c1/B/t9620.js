// 9620 (found with 1253): a mod that crashes a running Fabric server: does What went wrong name it? Minecraft 26.1.2 and, to compare, 1.21.1. Not a hand test of its own.
const { test, madeMod, mods, sdir, modsDir, fs, path, sleep, flat } = require('./lib.js');
test(9620, async (t) => {
  await t.slot();
  for (const mc of (process.env.MC9620 || '26.1.2 1.21.1').split(' ')) {
    const sid = await t.make('Test 9620 ' + mc, 'fabric', mc, { mods: ['fabric-api'] }); await t.autoUpdate(false);
    fs.copyFileSync(await madeMod('fails-later.jar', { id: 'failslater', name: 'Fails Later', do: 'tick-throw', say: 'Fails Later fails on purpose', when: 'crash-now' }, '9620'), path.join(modsDir(sid), 'fails-later.jar'));
    let r = await t.start(); t.fact(`${mc}: it runs`, [r.state, r.message]); const [pid] = await t.javas(), from = (await t.events()).length; fs.writeFileSync(sdir(sid, 'server', 'crash-now'), 'x');
    await t.until('back by itself', async () => { const [n] = await t.javas(); return n && n !== pid && (await t.status()).state === 'running'; }, 300, 1500); await sleep(5000);
    const box = await t.problem(); await t.shot('1-' + mc); const logs = sdir(sid, '.craft-conductor', 'logs'), rep = fs.readdirSync(logs).filter((x) => /server-crash/.test(x)).sort().pop(), txt = rep ? fs.readFileSync(path.join(logs, rep), 'utf8') : '';
    const cr = sdir(sid, 'server', 'crash-reports'), c = fs.existsSync(cr) ? fs.readdirSync(cr).sort().pop() : '', ctxt = c ? fs.readFileSync(path.join(cr, c), 'utf8') : ''; const near = (s) => s.split('\n').filter((x) => /on purpose|failslater|fails-later|Fails Later|Suspected|Encountered an unexpected|ReportedException/i.test(x)).slice(0, 14);
    t.fact(`${mc}: the failure report`, [rep, near(txt)]); t.fact(`${mc}: Minecraft's crash report`, [c, near(ctxt)]); t.fact(`${mc}: the events`, (await t.events()).slice(from).map((y) => y.split('\n')[0].slice(0, 160)));
    t.check(`${mc}: What went wrong names the mod`, /Fails Later/.test(flat(box)), box); await t.stop();
  }
});
