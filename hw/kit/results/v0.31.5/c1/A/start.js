// First in every job on a computer where the panel runs without my stand-in (GitHub's): node start.js. Makes the certificate, starts the stand-in for Modrinth
// (tools/standin.py; it passes everything through that isn't mine) and the panel again behind it, and makes the pack that isn't kept in git (1429's: it has a real mod in it).
const { panel, py, log, sleep, net, A, TOOLS, fs, H } = require('./lib.js'); const http = require('node:http');
const answers = () => new Promise((r) => { const q = http.request({ host: '127.0.0.1', port: 30112, method: 'GET', path: '/', timeout: 2000 }, (x) => { x.resume(); r(true); }); q.on('error', (e) => r(e.code !== 'ECONNREFUSED')); q.on('timeout', () => { q.destroy(); r(true); }); q.end(); });
(async () => {
  net(); fs.mkdirSync(TOOLS + '/certs', { recursive: true }); if (!fs.existsSync(TOOLS + '/certs/ca.pem')) log(py([TOOLS + '/standin.py', 'cert']).trim());
  panel.proxyDown(); panel.proxyUp(); let up = false; for (let i = 0; i < 60 && !up; i++) { await sleep(500); up = await answers(); } if (!up) throw new Error('the stand-in doesn\'t answer: ' + fs.readFileSync(TOOLS + '/standin.out', 'utf8').slice(-500));
  if (!fs.existsSync(A + '/packs/cc-test-own-1.0.mrpack')) log(py([TOOLS + '/mkpacks3.py']).trim());
  try { panel.down(); } catch (e) { log('down:', String(e.stdout || e.message).slice(0, 200)); } await panel.up(); log('ready');
})().catch((e) => { log('FAILED start:', e.message.slice(0, 600)); process.exitCode = 1; });
