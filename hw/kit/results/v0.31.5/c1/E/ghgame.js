// For every tester's scripts, on GitHub's computers only: the real game out of a friend's Prism folder (ghgame.py), and an invite with this computer's own address.
const { execFile } = require('node:child_process'), fs = require('node:fs'), path = require('node:path'); const GH = process.env.GITHUB_ACTIONS === 'true';
// (the servers here listen on 127.0.0.1 only, as in visible.py's invite)
const here = (link) => link.replace(/craft-conductor-([A-Za-z0-9_-]{8,})/, (_, c) => 'craft-conductor-' + Buffer.from(['127.0.0.1', ...Buffer.from(c, 'base64url').toString('utf8').split('|').slice(1)].join('|'), 'utf8').toString('base64url'));
const java = (home, major) => { const d = `${home}/.craft-conductor/java/${major}`; const f = fs.readdirSync(d, { recursive: true }).find((x) => /[\\/]bin[\\/]java\.exe$/.test(x)); if (!f) throw new Error('no Java ' + major); return path.join(d, f); };
// {prism: its folder, part: of the instance's name, java, name, more: ['server=...', 'list', ...], shots: where its pictures go} -> what ghgame.py saw
const game = ({ prism, part, java: j, name, more = [], shots, log }) => new Promise((ok) => {
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(HTTPS?_PROXY|NO_PROXY|SSL_CERT_FILE|CC_PHASE)$/i.test(k)));
  execFile('python', [path.join(__dirname, 'ghgame.py'), prism, part, j, name, ...more], { env, cwd: __dirname, windowsHide: true, timeout: 1500000, maxBuffer: 1e8, encoding: 'utf8' }, (e, out, err) => {
    const lines = out.trim().split(/\r?\n/); for (const l of lines) log('  game |', l.slice(0, 1500)); if (e) log('  game: ended with', String(e.message).slice(0, 200), err.slice(-1500));
    for (const f of fs.existsSync(`${__dirname}/practice/shots`) ? fs.readdirSync(`${__dirname}/practice/shots`) : []) if (f.includes(name)) fs.copyFileSync(`${__dirname}/practice/shots/${f}`, `${shots}/${f}`);
    let r = {}; try { r = JSON.parse(lines[lines.length - 1]); } catch { /* (nothing was seen) */ } ok(r);
  });
});
module.exports = { GH, here, java, game };
