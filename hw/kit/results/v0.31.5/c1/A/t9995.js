// The coordinator's question: Minecraft's own file (60.4 MB) is cut off in the middle, as Mojang's server does with a slow line: what does the program do, and what does the person read?
//   node t9995.js cut Vanilla Fabric NeoForge     the connection to Mojang's file server closed after 19.8 MB, at full speed
//   node t9995.js slow Fabric 80                  nothing cut off, but the line at 80 KB/s
const { run, slot, log, net, panel, open, sleep, short, ports, fs, A } = require('./lib.js'); fs.writeFileSync(A + '/practice/hosts.txt', '# no names: Fabric\'s launcher goes direct first and asks HTTPS_PROXY only when that fails\n'); const [, , how, ...rest] = process.argv, P = ports(4);
const JAVA = { JAVA_TOOL_OPTIONS: '-Dhttps.proxyHost=127.0.0.1 -Dhttps.proxyPort=30112 -Dhttp.proxyHost=127.0.0.1 -Dhttp.proxyPort=30112 -Djdk.net.hosts.file=' + A + '/practice/hosts.txt' }, seenBy = () => fs.readFileSync(A + '/tools/standin.out', 'utf8').split(/\r?\n/);
const biggest = (d) => { let best = ['', 0]; const go = (p) => { for (const e of fs.readdirSync(p, { withFileTypes: true })) { const q = p + '/' + e.name; if (e.isDirectory()) go(q); else { try { const n = fs.statSync(q).size; if (n > best[1]) best = [q.slice(d.length), n]; } catch (_) {} } } }; try { go(d); } catch (_) {} return best; };
run('9995', async (u) => {
  await u.browser.close(); panel.down(); panel.proxyDown(); net({}); await panel.up(true, JAVA); const v = await open(), types = how === 'cut' ? rest : [rest[0]];
  try { for (const [i, type] of types.entries()) {
    net({}); await v.newServer(); await v.type(type); await v.version('26.1.2'); await v.fill({ name: `Bug ${how} ${type}`, port: P[i] }); const n0 = seenBy().length; net(how === 'cut' ? { cut: { 'piston-data': 19800000 } } : { all: +rest[1] * 1024 });
    const c = await v.create(); if (!c.id) throw new Error(JSON.stringify(c)); const from = Date.now(), at = () => Math.round((Date.now() - from) / 1000) + ' s'; let s = {}, was = '', big = '', held = false;
    for (;;) { s = await v.status(c.id).catch(() => s); const p = (s.job && s.job.progress) || {}, now = `${s.state} ${p.step || ''} ${short(p.message || p.text || '', 80)}`; if (now !== was) { was = now; log(type, at(), now); } const b = biggest(v.dir(c.id)); if (how === 'slow' && b[1] > 1e6 && Math.floor(b[1] / 1e7) !== big) { big = Math.floor(b[1] / 1e7); log(type, at(), 'the biggest file:', b[0], b[1]); }
      if (b[1] > 6e7 && !held && how === 'slow') { held = true; slot.take('9995'); } if (!s.job && s.last_job) break; if (Date.now() - from > 45 * 60e3) throw new Error('not over in 45 minutes'); await sleep(1000); }
    await v.settle(); log(type, at(), 'the end:', s.last_job.ok, short(s.last_job.message, 900)); await v.shot(`t9995-${how}-${type}`); if (!s.last_job.ok) log(type, 'the page:', short(await v.failBox(), 1200)); log(type, 'the stand-in saw:', seenBy().slice(n0).filter((l) => /piston-data|cut off/.test(l)));
    net({}); if ((await v.status(c.id)).state !== 'stopped') await v.stop(c.id); if (held) slot.free('9995'); await v.remove(c.id);
  } } finally { net({}); await v.close().catch(() => {}); panel.down(); panel.proxyDown(); await panel.up(); }
});
