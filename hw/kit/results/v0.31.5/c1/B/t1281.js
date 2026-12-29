// 1281 (#650): two mods that stop the server, taken off one after the other; then without the internet. NET=on also with Auto-update on.
const { test, dl, mods, modsDir, sha1, fs, path, flat, sleep, run, DIR, log } = require('./lib.js');
const { spawn } = require('node:child_process');
const PROXY = { HTTPS_PROXY: 'http://127.0.0.1:30125', HTTP_PROXY: 'http://127.0.0.1:30125', NO_PROXY: '127.0.0.1,localhost' };
test(1281, async (t) => {
  const mc = '26.1.2', slugs = ['lithium', 'ferrite-core', 'krypton', 'appleskin', 'fabric-api'];
  await t.slot();
  const out = [];
  for (const auto of [false, true]) {
    const tag = auto ? 'Auto-update on' : 'Auto-update off';
    const sid = await t.make('Test 1281' + (auto ? ' on' : ''), 'fabric', mc, { mods: slugs }, auto ? 1 : 0);
    let r = await t.start(); t.check(`${tag}: it starts with its mods`, r.state === 'running', Object.keys(mods(sid))); await t.stop(); await t.autoUpdate(auto);
    const jar = (re) => Object.keys(mods(sid)).find((x) => re.test(x));
    const broken = {}, oldSha = {}, onOnly = (o) => Object.keys(o).filter((x) => !x.endsWith('.disabled'));
    const stays = (slug) => { const m = mods(sid); return Object.keys(m).filter((x) => m[x] === oldSha[slug]); };
    for (const [slug, re] of [['lithium', /^lithium/i], ['ferrite-core', /^ferrite/i]]) {
      const old = await dl(slug, { mc: '1.18.2' }), f = jar(re); fs.copyFileSync(old.path, path.join(modsDir(sid), f)); broken[slug] = f; oldSha[slug] = sha1(old.path);
    }
    r = await t.start(); await t.shot(`${auto ? 'on' : 'off'}-1`);
    const named = (p) => [/lithium/i.test(p.split('What Minecraft said')[0]) && 'lithium', /ferrite/i.test(p.split('What Minecraft said')[0]) && 'ferrite-core'].filter(Boolean);
    t.check(`${tag}: the start fails and names a broken mod`, r.state === 'stopped' && named(r.problem).length > 0, r.problem);
    const from = t.since(), at = t.stamp(); let p = await t.pressProblem(/^Remove/, 'Remove'); const first = /lithium/i.test(p.label) ? 'lithium' : /ferrite/i.test(p.label) ? 'ferrite-core' : '?', second = first === 'lithium' ? 'ferrite-core' : 'lithium';
    r = await t.start(); await t.shot(`${auto ? 'on' : 'off'}-2`);
    t.check(`${tag}: after Remove on ${first} it still doesn't start, and names the other one`, r.state === 'stopped' && named(r.problem).includes(second), r.problem);
    const gone = (slug, r2) => {  // (main agent, 12:45: no active .jar of it, the file that I put there kept as .disabled, unchanged; the first start that works names it, #804)
      const k = stays(slug), all = Object.keys(mods(sid)); t.check(`${tag}: no active .jar of ${slug} is left`, !all.includes(broken[slug]) && !k.some((x) => /\.jar$/i.test(x)), all);
      t.check(`${tag}: the file that I put there for ${slug} is kept as .disabled, with the same contents`, k.length === 1 && /\.disabled$/.test(k[0]), k); const says = k.length === 1 && r2.message.includes(k[0].replace('.disabled', '')); if (r2.state === 'running') t.check(`${tag}: the message of the start that works names the kept file of ${slug}`, says, r2.message); else t.fact(`${tag}: the message of the failed Start names the kept file of ${slug}`, says ? 'yes' : 'no');
    }; gone(first, r); t.check(`${tag}: the other one's is still there`, !!mods(sid)[broken[second]], Object.keys(mods(sid)));
    if (stays(first).length) { t.fact(`${tag}: what is left of the first one (the 1.18.2 build that I copied over the app's file by hand, as the test says)`, stays(first)); t.fact(`${tag}: the message at Start`, r.message.split('\n')[0]); t.fact(`${tag}: where the kept file is named`, await t.traces(/\(2\)|kept but switched off/, from)); }
    await t.kit('down'); await t.panelBack();
    r = await t.start(); t.check(`${tag}: Craft Conductor closed and opened again: Start still names the second`, r.state === 'stopped' && named(r.problem).includes(second), r.problem);
    const at2 = t.stamp(); p = await t.pressProblem(/^Remove/, 'Remove'); r = await t.start();
    gone(second, r); { const k1 = stays(first); t.fact(`${tag}: that message also names the first one's file, kept before Craft Conductor was closed and opened again`, k1.length === 1 && r.message.includes(k1[0].replace('.disabled', '')) ? 'yes' : 'no: ' + r.message); } const left = mods(sid); t.check(`${tag}: the server runs with only the mods that are left`, r.state === 'running' && !left[broken[first]] && !left[broken[second]] && onOnly(left).length === slugs.length - 2, Object.keys(left)); await t.stop();
    await t.go('backups'); await t.shot(`${auto ? 'on' : 'off'}-3-backups`); const page = await t.text(), b = (await t.backups()).map((x) => x.name);
    t.check(`${tag}: a backup from before each removal is on the Backups page`, b.some((x) => /before/i.test(x) && x > at && x < at2 && page.includes(x)) && b.some((x) => /before/i.test(x) && x > at2 && page.includes(x)), [`Remove was pressed at ${at} and ${at2}`, b]);
    // "off the internet": only for the program, through a proxy of my own on this PC that refuses everything
    const proxy = spawn('node', [path.join(DIR, 'noproxy.js'), '30125'], { windowsHide: true, stdio: ['ignore', fs.openSync(path.join(DIR, 'practice', 'noproxy.out'), 'a'), 'ignore'] });
    try {
      const out = path.join(DIR, 'practice', 'noproxy.out'), refused = () => (fs.existsSync(out) ? fs.readFileSync(out, 'utf8').split('\n').filter((x) => /^refused/.test(x)).length : 0), r0 = refused();
      await sleep(1000); await t.kit('down'); await t.panelBack(PROXY);
      const before = mods(sid), gone = await t.remove('Krypton'); r = await t.start(); const after = mods(sid), kr = Object.keys(before).find((x) => /^krypton/i.test(x));
      t.check(`${tag}, no internet: the server runs without the mod removed`, r.state === 'running' && !!kr && !after[kr], [flat(gone.said), r.message]);
      const n = refused() - r0; t.check(`${tag}, no internet: the program's requests to the mod sites were refused`, n > 0, n);
      delete before[kr]; t.check(`${tag}, no internet: the other mods' files are the same as before`, JSON.stringify(before) === JSON.stringify(after), Object.keys(after)); await t.shot(`${auto ? 'on' : 'off'}-4-offline`); await t.stop();
    } finally { proxy.kill(); await t.kit('down'); await t.panelBack(); }
    out.push(`${tag}: named ${first}, then ${second}; ran with ${onOnly(left).length} mods; ${b.length} backups; offline without Krypton: ${r.state}`);
  }
});
