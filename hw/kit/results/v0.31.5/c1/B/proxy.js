// A proxy on this PC only (127.0.0.1) for the panel: passes everything on, and refuses all of it while the file practice\offline is there
// ("the internet is off", for the program only). A host named in practice\blocked (one a line) gets a 503. node proxy.js <port>
const http = require('node:http'), net = require('node:net'), fs = require('node:fs'), path = require('node:path'), off = () => fs.existsSync(path.join(__dirname, 'practice', 'offline'));
const blocked = (h) => { try { return fs.readFileSync(path.join(__dirname, 'practice', 'blocked'), 'utf8').split(/\s+/).includes(h); } catch { return false; } };
const slow = () => { try { return Number(fs.readFileSync(path.join(__dirname, 'practice', 'slow'), 'utf8')) || 0; } catch { return 0; } };  // (a slow line: what comes in is passed on that many ms later)
const live = new Set(); setInterval(() => { if (off()) for (const s of live) s.destroy(); }, 250);
http.createServer((q, s) => { if (off()) { console.log('refused', q.method, q.url.slice(0, 80)); q.destroy(); return; }
  const u = new URL(q.url), r = http.request({ host: u.hostname, port: u.port || 80, path: u.pathname + u.search, method: q.method, headers: q.headers }, (a) => { s.writeHead(a.statusCode, a.headers); a.pipe(s); }); r.on('error', () => s.destroy()); q.pipe(r); })
  .on('connect', (q, s, head) => { s.on('error', () => 0); if (off()) { console.log('refused', q.url); s.destroy(); return; } const [h, p] = q.url.split(':'); if (blocked(h)) { console.log('answered 503', h); s.end('HTTP/1.1 503 Service Unavailable\r\n\r\n'); return; }
    // (each piece is passed on at once, or as late as the slow line says; nothing more is read while the other side is behind, and an end is passed on
    //  after all that came before it: a side torn down with pieces still waiting would cut off a big, fast download)
    const c = net.connect(Number(p) || 443, h, () => { s.write('HTTP/1.1 200 OK\r\n\r\n'); if (head.length) c.write(head); });
    const pass = (from, to, wait) => { const line = []; const go = () => { while (line.length && line[0].at <= Date.now()) line.shift().f(); if (line.length) setTimeout(go, line[0].at - Date.now()); };
      const later = (f) => { line.push({ f, at: Math.max(line.length ? line[line.length - 1].at : 0, Date.now() + wait()) }); if (line.length === 1) go(); };
      from.on('data', (d) => later(() => { if (!to.destroyed && to.write(d) === false) { from.pause(); to.once('drain', () => from.resume()); } })); from.on('end', () => later(() => to.end())); };
    pass(c, s, slow); pass(s, c, () => 0);
    live.add(s); live.add(c); for (const [x, y] of [[s, c], [c, s]]) { x.on('error', () => y.destroy()); x.on('close', (bad) => { live.delete(x); if (bad || x === s) y.destroy(); }); } }).listen(Number(process.argv[2] || 30125), '127.0.0.1');
setTimeout(() => process.exit(0), 150 * 60000);  // (1337 alone waits 65 minutes)
