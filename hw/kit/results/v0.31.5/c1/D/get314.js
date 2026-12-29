// On GitHub's computers: the published 0.31.4 where t1417.js and t1417old.js look for it, checked by its hash. (On this PC both files are there already.)
const d = require('./d.js'), crypto = require('crypto'), fs = d.fs, SHA = 'fa7e7a7b2c3f110e82d0da858df707e3dd1dd3f9bd8876cc482eb0040fff3d72';
const at = [`${d.ROOT}/release-0.31.4-c10/craft-conductor-windows-x64-0.31.4.exe`, `${d.ROOT}/release-0.31.4/craft-conductor-windows-x64.exe`], good = (b) => crypto.createHash('sha256').update(b).digest('hex') === SHA;
(async () => {
  if (at.every((p) => fs.existsSync(p) && good(fs.readFileSync(p)))) { console.log('both are there'); process.exit(0); }
  if (!process.env.GITHUB_ACTIONS) { console.log("only on GitHub's computers"); process.exit(1); }
  const r = await fetch('https://github.com/silverWRX03/craft-conductor/releases/download/v0.31.4/craft-conductor-windows-x64.exe'), b = Buffer.from(await r.arrayBuffer()); if (!r.ok || !good(b)) throw new Error(`that's not the published 0.31.4 (${r.status}, ${b.length} bytes)`);
  for (const p of at) { fs.mkdirSync(d.path.dirname(p), { recursive: true }); fs.writeFileSync(p, b); } console.log('0.31.4 fetched,', b.length, 'bytes'); process.exit(0);
})().catch((e) => { console.log(e.message); process.exit(1); });
